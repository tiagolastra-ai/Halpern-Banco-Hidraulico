"""
Controlador de Rampa Temporal para Presión del Colector
========================================================

Controlador simple basado en rampa de tiempo para alcanzar presión objetivo.

Características:
- Rampa lineal: 4→20mA en 60 segundos (presurización suave)
- Detección automática al alcanzar setpoint
- Ajuste fino si se pasa de rosca
- Más predecible y fácil de debugear que PI

Autor: Sistema de Control Banco Halpern
Versión: 2.0
Fecha: Octubre 2024
"""

import time
import logging
from typing import Optional, Dict, Any, Tuple, Callable
from dataclasses import dataclass
from enum import Enum

# Importar configuración
try:
    from src.config import (
        VALVE_PROP_MIN_MA,
        VALVE_PROP_MAX_MA,
        COLECTOR_PRESSURE_TIMEOUT_S
    )
except ImportError:
    VALVE_PROP_MIN_MA = 4.0
    VALVE_PROP_MAX_MA = 20.0
    COLECTOR_PRESSURE_TIMEOUT_S = 120


logger = logging.getLogger(__name__)


class RampState(Enum):
    """Estados del controlador de rampa."""
    IDLE = "idle"
    RAMP_UP = "ramp_up"           # Cerrando válvula gradualmente
    FINE_TUNE = "fine_tune"       # Ajuste fino cerca del setpoint
    HOLDING = "holding"           # Manteniendo presión estable
    COMPLETE = "complete"         # Completado exitosamente
    TIMEOUT = "timeout"           # Timeout alcanzado
    ERROR = "error"               # Error detectado


@dataclass
class RampControlState:
    """Estado del controlador de rampa."""
    state: RampState = RampState.IDLE
    target_pressure: float = 0.0
    current_pressure: float = 0.0
    valve_command: float = VALVE_PROP_MIN_MA  # Empieza abierta (4mA, seguro)
    ramp_start_time: float = 0.0
    elapsed_time: float = 0.0
    time_in_band: float = 0.0
    iterations: int = 0
    timestamp: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convierte el estado a diccionario para logging."""
        return {
            'state': self.state.value,
            'target_pressure': self.target_pressure,
            'current_pressure': self.current_pressure,
            'valve_command': self.valve_command,
            'elapsed_time': self.elapsed_time,
            'time_in_band': self.time_in_band,
            'iterations': self.iterations,
            'timestamp': self.timestamp
        }


class RampController:
    """
    Controlador de rampa temporal para presión del colector.
    
    Ventajas:
    ✅ Simple y predecible
    ✅ No requiere sintonización de ganancias
    ✅ Fácil de debugear
    ✅ Rampa suave evita golpes de ariete
    ✅ Auto-corrección si se pasa del setpoint
    
    Uso:
        controller = RampController(ramp_duration=60.0)
        
        success, msg = controller.pressurize(
            target_pressure=47.0,
            read_pressure_func=hardware.read_pressure,
            write_valve_func=hardware.set_valve,
            motor_on_func=hardware.set_motor
        )
    """
    
    def __init__(
        self,
        ramp_duration: float = 90.0,        # Duración de rampa en segundos (cambiado a 90s)
        check_interval: float = 0.5,        # Intervalo de chequeo de presión durante rampa
        tolerance: float = 0.3,             # Tolerancia ±bar para considerar "en banda"
        stabilization_time: float = 3.0,    # Tiempo mínimo estable antes de completar
        fine_tune_step: Optional[float] = None,  # Paso de ajuste fino en mA (None=auto-calcular)
        fine_tune_check_interval: float = 1.5,   # Intervalo de chequeo durante fine-tune
        max_fine_tune_iterations: int = 25  # Máximo intentos de ajuste fino
    ):
        """
        Inicializa el controlador de rampa.
        
        Args:
            ramp_duration: Tiempo total de rampa 4→20mA en segundos (default: 90s)
            check_interval: Cada cuántos segundos chequear presión durante rampa
            tolerance: Tolerancia en bar para considerar alcanzado setpoint
            stabilization_time: Tiempo mínimo estable en banda
            fine_tune_step: Paso de ajuste fino en mA (si None, usa 1s de rampa)
            fine_tune_check_interval: Cada cuántos segundos chequear en fine-tune
            max_fine_tune_iterations: Máximo de ajustes finos
        """
        self.ramp_duration = ramp_duration
        self.check_interval = check_interval
        self.tolerance = tolerance
        self.stabilization_time = stabilization_time
        self.fine_tune_check_interval = fine_tune_check_interval
        self.max_fine_tune_iterations = max_fine_tune_iterations
        
        # Calcular velocidad de rampa (mA/s)
        self.ramp_rate = (VALVE_PROP_MAX_MA - VALVE_PROP_MIN_MA) / ramp_duration
        
        # Si fine_tune_step es None, usar paso base para cálculo adaptativo
        if fine_tune_step is None:
            self.fine_tune_step_base = self.ramp_rate * 0.5  # Paso base: 0.5s de rampa
            logger.info(f"Fine-tune step base auto-calculado: {self.fine_tune_step_base:.4f} mA (0.5s de rampa)")
        else:
            self.fine_tune_step_base = fine_tune_step
        
        # Estado
        self.state = RampControlState()
        
        # Estadísticas
        self.total_pressurizations = 0
        self.successful_pressurizations = 0
        self.avg_time_to_pressure = 0.0
        
        logger.info(
            f"RampController inicializado: "
            f"rampa={ramp_duration:.1f}s, "
            f"rate={self.ramp_rate:.4f}mA/s, "
            f"fine_step_base={self.fine_tune_step_base:.4f}mA, "
            f"fine_check={self.fine_tune_check_interval:.1f}s, "
            f"tolerancia=±{tolerance:.2f}bar"
        )
    
    def calculate_adaptive_step(self, error_bar: float) -> float:
        """
        Calcula paso de ajuste adaptativo según magnitud del error.
        
        Args:
            error_bar: Error de presión en bar (puede ser negativo)
        
        Returns:
            Paso de ajuste en mA
        """
        abs_error = abs(error_bar)
        
        if abs_error > 1.0:
            # Error grande: paso grande (2.0s de rampa)
            return self.fine_tune_step_base * 4.0
        elif abs_error > 0.5:
            # Error medio: paso normal (1.0s de rampa)
            return self.fine_tune_step_base * 2.0
        else:
            # Error pequeño: paso fino (0.5s de rampa)
            return self.fine_tune_step_base
    
    def pressurize(
        self,
        target_pressure: float,
        read_pressure_func: Callable[[], float],
        write_valve_func: Callable[[float], None],
        motor_on_func: Callable[[], None],
        timeout: float = COLECTOR_PRESSURE_TIMEOUT_S
    ) -> Tuple[bool, str]:
        """
        Presuriza el colector a la presión objetivo usando rampa temporal.
        
        Args:
            target_pressure: Presión objetivo en bar
            read_pressure_func: Función para leer presión (sin args)
            write_valve_func: Función para escribir válvula (arg: mA)
            motor_on_func: Función para encender motor (sin args)
            timeout: Timeout máximo en segundos
        
        Returns:
            Tupla (success: bool, message: str)
        """
        self.total_pressurizations += 1
        overall_start_time = time.time()
        
        logger.info(f"Iniciando presurización rampa a {target_pressure:.2f}bar")
        
        # Inicializar estado
        self.state = RampControlState(
            state=RampState.IDLE,
            target_pressure=target_pressure,
            ramp_start_time=overall_start_time
        )
        
        try:
            # Paso 1: Encender motor
            motor_on_func()
            logger.info("Motor encendido")
            time.sleep(3)  # Esperar startup del motor
            
            # Paso 2: Empezar con válvula ABIERTA (4mA, seguro)
            self.state.valve_command = VALVE_PROP_MIN_MA
            write_valve_func(VALVE_PROP_MIN_MA)
            logger.info(f"Válvula inicial: {VALVE_PROP_MIN_MA:.1f}mA (abierta, segura)")
            
            # Paso 3: Iniciar rampa
            self.state.state = RampState.RAMP_UP
            ramp_start = time.time()
            last_check_time = ramp_start
            last_fine_tune_time = None  # Para controlar intervalo en fine-tune
            fine_tune_iterations = 0
            time_in_band_start = None
            
            while True:
                current_time = time.time()
                overall_elapsed = current_time - overall_start_time
                
                # Verificar timeout global
                if overall_elapsed > timeout:
                    self.state.state = RampState.TIMEOUT
                    msg = f"Timeout: No alcanzó {target_pressure:.2f}bar en {timeout:.0f}s"
                    logger.error(msg)
                    return False, msg
                
                # Chequear presión a intervalos
                if (current_time - last_check_time) >= self.check_interval:
                    current_pressure = read_pressure_func()
                    self.state.current_pressure = current_pressure
                    self.state.iterations += 1
                    self.state.elapsed_time = overall_elapsed
                    self.state.timestamp = current_time
                    
                    error = target_pressure - current_pressure
                    
                    # ===== FASE 1: RAMP_UP =====
                    if self.state.state == RampState.RAMP_UP:
                        # Calcular comando de válvula según tiempo transcurrido
                        ramp_elapsed = current_time - ramp_start
                        
                        # Rampa lineal: 4mA → 20mA en ramp_duration segundos
                        valve_cmd = VALVE_PROP_MIN_MA + (self.ramp_rate * ramp_elapsed)
                        valve_cmd = min(valve_cmd, VALVE_PROP_MAX_MA)  # Clamp a 20mA
                        
                        self.state.valve_command = valve_cmd
                        write_valve_func(valve_cmd)
                        
                        # Log cada 5 iteraciones
                        if self.state.iterations % 5 == 0:
                            logger.info(
                                f"[RAMP] t={ramp_elapsed:.1f}s, "
                                f"P={current_pressure:.2f}bar (target={target_pressure:.2f}), "
                                f"valve={valve_cmd:.1f}mA, "
                                f"err={error:+.2f}bar"
                            )
                        
                        # Verificar si alcanzó setpoint
                        if current_pressure >= target_pressure - self.tolerance:
                            self.state.state = RampState.FINE_TUNE
                            logger.info(
                                f"✓ Alcanzó setpoint: P={current_pressure:.2f}bar, "
                                f"valve={valve_cmd:.1f}mA → FINE_TUNE"
                            )
                            fine_tune_iterations = 0
                        
                        # Verificar si completó rampa sin alcanzar (presión baja)
                        elif ramp_elapsed >= self.ramp_duration:
                            # Rampa completa pero no alcanzó presión
                            if error > 2.0:  # Error significativo (>2 bar)
                                msg = (
                                    f"Rampa completa pero P={current_pressure:.2f}bar "
                                    f"< target={target_pressure:.2f}bar (error={error:.2f}bar). "
                                    f"Posible fuga o bomba insuficiente."
                                )
                                logger.warning(msg)
                                return False, msg
                            else:
                                # Cerca pero no exacto, pasar a ajuste fino
                                self.state.state = RampState.FINE_TUNE
                                logger.info(f"Rampa completa, pasando a ajuste fino")
                    
                    # ===== FASE 2: FINE_TUNE =====
                    elif self.state.state == RampState.FINE_TUNE:
                        # Inicializar last_fine_tune_time si es la primera vez
                        if last_fine_tune_time is None:
                            last_fine_tune_time = current_time
                        
                        # Solo chequear cada fine_tune_check_interval segundos
                        time_since_last_fine_tune = current_time - last_fine_tune_time
                        
                        if time_since_last_fine_tune >= self.fine_tune_check_interval:
                            fine_tune_iterations += 1
                            last_fine_tune_time = current_time
                            
                            if abs(error) <= self.tolerance:
                                # Dentro de banda, pasar a holding
                                self.state.state = RampState.HOLDING
                                time_in_band_start = current_time
                                logger.info(
                                    f"✓ En banda: P={current_pressure:.2f}bar "
                                    f"(±{self.tolerance:.2f}bar) → HOLDING"
                                )
                            elif fine_tune_iterations > self.max_fine_tune_iterations:
                                # Demasiados intentos de ajuste
                                msg = (
                                    f"Fine-tune: Máximo intentos ({self.max_fine_tune_iterations}) "
                                    f"alcanzado. P={current_pressure:.2f}bar, "
                                    f"target={target_pressure:.2f}bar"
                                )
                                logger.warning(msg)
                                # Considerar éxito parcial si error < 1 bar
                                if abs(error) < 1.0:
                                    self.state.state = RampState.HOLDING
                                    time_in_band_start = current_time
                                    logger.info("Aceptando presión actual (error < 1 bar)")
                                else:
                                    return False, msg
                            else:
                                # Ajustar válvula con paso adaptativo según magnitud del error
                                adaptive_step = self.calculate_adaptive_step(error)
                                
                                if error > self.tolerance:
                                    # Presión baja, cerrar válvula (más mA)
                                    adjustment = +adaptive_step
                                    action = "cerrar"
                                else:
                                    # Presión alta (se pasó), abrir válvula (menos mA)
                                    adjustment = -adaptive_step
                                    action = "abrir"
                                
                                new_valve_cmd = self.state.valve_command + adjustment
                                new_valve_cmd = max(VALVE_PROP_MIN_MA, min(new_valve_cmd, VALVE_PROP_MAX_MA))
                                
                                self.state.valve_command = new_valve_cmd
                                write_valve_func(new_valve_cmd)
                                
                                logger.info(
                                    f"[FINE] Iter {fine_tune_iterations}: P={current_pressure:.2f}bar, "
                                    f"err={error:+.2f}bar → {action} {adaptive_step:.4f}mA "
                                    f"(valve: {self.state.valve_command - adjustment:.2f} → {new_valve_cmd:.2f}mA)"
                                )
                    
                    # ===== FASE 3: HOLDING =====
                    elif self.state.state == RampState.HOLDING:
                        # Verificar que se mantiene en banda
                        if abs(error) <= self.tolerance:
                            time_in_band = current_time - time_in_band_start
                            self.state.time_in_band = time_in_band
                            
                            logger.debug(
                                f"[HOLD] P={current_pressure:.2f}bar estable, "
                                f"t={time_in_band:.1f}s/{self.stabilization_time:.1f}s"
                            )
                            
                            # Verificar estabilización completa
                            if time_in_band >= self.stabilization_time:
                                elapsed_total = current_time - overall_start_time
                                self.state.state = RampState.COMPLETE
                                self.successful_pressurizations += 1
                                
                                # Actualizar estadísticas
                                self.avg_time_to_pressure = (
                                    (self.avg_time_to_pressure * (self.successful_pressurizations - 1) +
                                     elapsed_total) / self.successful_pressurizations
                                )
                                
                                msg = (
                                    f"✅ Presurización completada: "
                                    f"P={current_pressure:.2f}bar "
                                    f"(target={target_pressure:.2f}bar), "
                                    f"valve={self.state.valve_command:.1f}mA, "
                                    f"tiempo={elapsed_total:.1f}s"
                                )
                                logger.info(msg)
                                return True, msg
                        else:
                            # Salió de banda, volver a fine-tune
                            self.state.state = RampState.FINE_TUNE
                            logger.warning(
                                f"Salió de banda: P={current_pressure:.2f}bar, "
                                f"err={error:+.2f}bar → volviendo a FINE_TUNE"
                            )
                            fine_tune_iterations = 0
                    
                    last_check_time = current_time
                
                # Sleep corto
                time.sleep(0.1)
        
        except Exception as e:
            self.state.state = RampState.ERROR
            msg = f"Error durante presurización: {e}"
            logger.error(msg, exc_info=True)
            return False, msg
    
    def get_state(self) -> RampControlState:
        """Retorna el estado actual del controlador."""
        return self.state
    
    def get_stats(self) -> Dict[str, Any]:
        """Retorna estadísticas del controlador."""
        return {
            'total_pressurizations': self.total_pressurizations,
            'successful_pressurizations': self.successful_pressurizations,
            'success_rate': (
                self.successful_pressurizations / self.total_pressurizations * 100
                if self.total_pressurizations > 0 else 0.0
            ),
            'avg_time_to_pressure': self.avg_time_to_pressure,
            'ramp_duration': self.ramp_duration,
            'ramp_rate': self.ramp_rate,
            'current_state': self.state.to_dict()
        }
    
    def __repr__(self) -> str:
        """Representación en string del controlador."""
        return (
            f"RampController("
            f"rampa={self.ramp_duration:.1f}s, "
            f"rate={self.ramp_rate:.3f}mA/s, "
            f"state={self.state.state.value}, "
            f"valve={self.state.valve_command:.1f}mA)"
        )


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

def create_ramp_controller(ramp_duration: float = 90.0) -> RampController:
    """
    Factory function para crear un controlador de rampa preconfigurado.
    
    Args:
        ramp_duration: Duración de la rampa en segundos
    
    Returns:
        Instancia de RampController
    """
    return RampController(ramp_duration=ramp_duration)


# ============================================================================
# EJEMPLO DE USO
# ============================================================================

if __name__ == '__main__':
    # Configurar logging
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    print("=" * 70)
    print("CONTROLADOR DE RAMPA - BANCO DE PRUEBAS HIDRÁULICO")
    print("=" * 70)
    
    # Crear controlador
    controller = create_ramp_controller(ramp_duration=90.0)
    print(f"\n✓ {controller}")
    
    # Simular funciones de hardware
    class MockHardware:
        def __init__(self):
            self.motor_on = False
            self.valve_cmd = 4.0
            self.pressure = 0.0
            self.sim_time = 0.0
        
        def turn_motor_on(self):
            self.motor_on = True
            print("  [MOCK] Motor ON")
        
        def write_valve(self, cmd_ma: float):
            self.valve_cmd = cmd_ma
            # Simular respuesta de presión (válvula NO: más mA → cerrar → más presión)
            # 4mA=0bar, 20mA=60bar (aproximado)
            self.pressure = ((cmd_ma - 4.0) / 16.0) * 60.0
            self.sim_time += 0.5
        
        def read_pressure(self) -> float:
            # Agregar ruido simulado y latencia
            import random
            noise = random.uniform(-0.2, 0.2)
            return max(0, self.pressure + noise)
    
    hw = MockHardware()
    
    # Probar presurización
    print("\n📊 Prueba: Presurizar colector a 47 bar con rampa de 90s")
    print("-" * 70)
    
    success, message = controller.pressurize(
        target_pressure=47.0,
        read_pressure_func=hw.read_pressure,
        write_valve_func=hw.write_valve,
        motor_on_func=hw.turn_motor_on,
        timeout=90
    )
    
    print("-" * 70)
    print(f"\n{'✅ ÉXITO' if success else '❌ FALLO'}: {message}")
    
    # Estadísticas
    print("\n📈 Estadísticas:")
    stats = controller.get_stats()
    for key, value in stats.items():
        if key != 'current_state':
            print(f"  {key}: {value}")
    
    print("\n" + "=" * 70)

