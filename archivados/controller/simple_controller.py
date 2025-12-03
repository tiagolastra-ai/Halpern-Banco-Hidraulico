"""
Controlador Simple de Presión para Colector
============================================

Este módulo implementa un controlador simple basado en lookup table para
controlar la presión del colector mediante la válvula proporcional 4-20 mA.

Características:
- Interpolación lineal de tabla presión → comando válvula
- Histéresis para evitar oscilaciones
- Pre-compensación para apertura de válvulas ON/OFF
- Verificación de estabilización
- Simple, robusto y fácil de mantener

Ventajas vs PI:
✅ Sin necesidad de sintonización de ganancias
✅ Código simple (~100 líneas vs ~500 del PI)
✅ Suficiente para el objetivo (alcanzar presión, no tracking continuo)
✅ Fácil de debugear y mantener
✅ Comportamiento predecible

Autor: Sistema de Control Banco Halpern
Versión: 1.0
Fecha: Octubre 2024
"""

import time
import logging
from typing import Optional, Dict, Any, Tuple
from dataclasses import dataclass

# Importar configuración
try:
    from src.config import (
        VALVE_PRESSURE_MAP,
        SIMPLE_CONTROL_TOLERANCE_BAR,
        PRECHARGE_COMPENSATION_BAR,
        COLECTOR_PRESSURE_TIMEOUT_S,
        COLECTOR_CHECK_INTERVAL_S,
        COLECTOR_STABILIZATION_TIME_S,
        VALVE_PROP_MIN_MA,
        VALVE_PROP_MAX_MA,
        REPRESS_TARGET_OVERSHOOT_PERCENT
    )
except ImportError:
    # Valores por defecto si no se puede importar config
    VALVE_PRESSURE_MAP = {
        0: 20.0, 5: 18.0, 10: 16.0, 20: 14.0, 30: 12.0,
        40: 10.0, 50: 7.0, 60: 5.0, 100: 4.0
    }
    SIMPLE_CONTROL_TOLERANCE_BAR = 0.5
    PRECHARGE_COMPENSATION_BAR = 0.5
    COLECTOR_PRESSURE_TIMEOUT_S = 120
    COLECTOR_CHECK_INTERVAL_S = 2
    COLECTOR_STABILIZATION_TIME_S = 3
    VALVE_PROP_MIN_MA = 4.0
    VALVE_PROP_MAX_MA = 20.0
    REPRESS_TARGET_OVERSHOOT_PERCENT = 1.5


logger = logging.getLogger(__name__)


@dataclass
class ControlState:
    """Estado del controlador simple."""
    target_pressure: float = 0.0
    current_pressure: float = 0.0
    valve_command: float = VALVE_PROP_MIN_MA
    is_stable: bool = False
    time_in_band: float = 0.0
    iterations: int = 0
    timestamp: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convierte el estado a diccionario para logging."""
        return {
            'target_pressure': self.target_pressure,
            'current_pressure': self.current_pressure,
            'valve_command': self.valve_command,
            'is_stable': self.is_stable,
            'time_in_band': self.time_in_band,
            'iterations': self.iterations,
            'timestamp': self.timestamp
        }


class SimpleColectorController:
    """
    Controlador simple para presión del colector.
    
    El controlador usa una tabla de calibración (presión → comando válvula)
    e interpolación lineal para determinar el comando óptimo.
    
    Uso típico:
        # Crear controlador
        controller = SimpleColectorController()
        
        # Presurizar colector para represurización
        success = controller.pressurize_colector(
            target_pressure=50.0,  # Pe_set
            read_pressure_func=read_sensor_colector,
            write_valve_func=write_valve_proportional,
            motor_on_func=turn_motor_on
        )
        
        if success:
            print("Colector listo para llenar rama")
    """
    
    def __init__(
        self,
        pressure_map: Optional[Dict[float, float]] = None,
        tolerance: float = SIMPLE_CONTROL_TOLERANCE_BAR,
        precharge_compensation: float = PRECHARGE_COMPENSATION_BAR
    ):
        """
        Inicializa el controlador simple.
        
        Args:
            pressure_map: Diccionario {presión_bar: comando_mA} (si None, usa default)
            tolerance: Tolerancia en bar para considerar alcanzado el setpoint
            precharge_compensation: Compensación en bar para pre-carga
        """
        self.pressure_map = pressure_map or VALVE_PRESSURE_MAP
        self.tolerance = tolerance
        self.precharge_compensation = precharge_compensation
        
        # Ordenar tabla por presión
        self.pressure_points = sorted(self.pressure_map.keys())
        
        # Estado
        self.state = ControlState()
        
        # Estadísticas
        self.total_pressurizations = 0
        self.successful_pressurizations = 0
        self.failed_pressurizations = 0
        self.avg_time_to_pressure = 0.0
        
        logger.info(
            f"SimpleColectorController inicializado: "
            f"puntos_calibración={len(self.pressure_points)}, "
            f"tolerancia={tolerance:.2f}bar"
        )
    
    def pressure_to_valve_command(self, target_pressure: float) -> float:
        """
        Convierte presión objetivo a comando de válvula mediante interpolación.
        
        Args:
            target_pressure: Presión objetivo en bar
        
        Returns:
            Comando de válvula en mA (4-20 mA)
        """
        # Clamp a rango de tabla
        if target_pressure <= self.pressure_points[0]:
            return self.pressure_map[self.pressure_points[0]]
        if target_pressure >= self.pressure_points[-1]:
            return self.pressure_map[self.pressure_points[-1]]
        
        # Interpolación lineal
        for i in range(len(self.pressure_points) - 1):
            p1 = self.pressure_points[i]
            p2 = self.pressure_points[i + 1]
            
            if p1 <= target_pressure <= p2:
                # Interpolación lineal entre p1 y p2
                cmd1 = self.pressure_map[p1]
                cmd2 = self.pressure_map[p2]
                
                # y = y1 + (x - x1) * (y2 - y1) / (x2 - x1)
                valve_cmd = cmd1 + (target_pressure - p1) * (cmd2 - cmd1) / (p2 - p1)
                
                logger.debug(
                    f"Interpolación: P={target_pressure:.1f}bar entre "
                    f"[{p1:.1f}, {p2:.1f}]bar → cmd={valve_cmd:.2f}mA"
                )
                
                return valve_cmd
        
        # Fallback (no debería llegar aquí)
        return VALVE_PROP_MIN_MA
    
    def check_in_band(
        self,
        current_pressure: float,
        target_pressure: float
    ) -> bool:
        """
        Verifica si la presión actual está dentro de la banda objetivo.
        
        Args:
            current_pressure: Presión actual en bar
            target_pressure: Presión objetivo en bar
        
        Returns:
            True si está dentro de la banda
        """
        error = abs(target_pressure - current_pressure)
        return error <= self.tolerance
    
    def pressurize_colector(
        self,
        target_pressure: float,
        read_pressure_func,
        write_valve_func,
        motor_on_func,
        use_precharge: bool = True,
        timeout: float = COLECTOR_PRESSURE_TIMEOUT_S,
        stabilization_time: float = COLECTOR_STABILIZATION_TIME_S
    ) -> Tuple[bool, str]:
        """
        Presuriza el colector a la presión objetivo.
        
        Esta es la función principal del controlador. Maneja todo el proceso:
        1. Encender motor (si no está encendido)
        2. Calcular presión objetivo (con o sin pre-carga)
        3. Ajustar válvula proporcional
        4. Esperar alcanzar presión
        5. Verificar estabilización
        
        Args:
            target_pressure: Presión objetivo en bar (Pe_set * 1.015)
            read_pressure_func: Función para leer presión colector (sin args)
            write_valve_func: Función para escribir comando válvula (arg: mA)
            motor_on_func: Función para encender motor (sin args)
            use_precharge: Si True, agrega compensación por apertura ON/OFF
            timeout: Timeout máximo en segundos
            stabilization_time: Tiempo mínimo estable en banda
        
        Returns:
            Tupla (success: bool, message: str)
        """
        self.total_pressurizations += 1
        start_time = time.time()
        
        # Calcular presión objetivo con pre-carga si aplica
        if use_precharge:
            effective_target = target_pressure + self.precharge_compensation
            logger.info(
                f"Presurizando colector: target={target_pressure:.2f}bar + "
                f"precharge={self.precharge_compensation:.2f}bar = "
                f"{effective_target:.2f}bar"
            )
        else:
            effective_target = target_pressure
            logger.info(f"Presurizando colector: target={effective_target:.2f}bar")
        
        self.state.target_pressure = effective_target
        
        # Paso 1: Encender motor
        try:
            motor_on_func()
            logger.debug("Motor encendido")
            time.sleep(3)  # Esperar startup del motor
        except Exception as e:
            msg = f"Error al encender motor: {e}"
            logger.error(msg)
            self.failed_pressurizations += 1
            return False, msg
        
        # Paso 2: Calcular comando de válvula inicial
        valve_cmd = self.pressure_to_valve_command(effective_target)
        
        try:
            write_valve_func(valve_cmd)
            self.state.valve_command = valve_cmd
            logger.debug(f"Válvula ajustada a {valve_cmd:.2f}mA")
        except Exception as e:
            msg = f"Error al escribir válvula: {e}"
            logger.error(msg)
            self.failed_pressurizations += 1
            return False, msg
        
        # Paso 3: Loop de control hasta alcanzar presión
        time_in_band = 0.0
        iterations = 0
        last_check_time = time.time()
        
        while True:
            current_time = time.time()
            elapsed = current_time - start_time
            
            # Verificar timeout
            if elapsed > timeout:
                msg = f"Timeout: No alcanzó {effective_target:.2f}bar en {timeout}s"
                logger.error(msg)
                self.failed_pressurizations += 1
                return False, msg
            
            # Leer presión cada COLECTOR_CHECK_INTERVAL_S
            if (current_time - last_check_time) >= COLECTOR_CHECK_INTERVAL_S:
                try:
                    current_pressure = read_pressure_func()
                    self.state.current_pressure = current_pressure
                    self.state.timestamp = current_time
                    iterations += 1
                    self.state.iterations = iterations
                    
                    logger.debug(
                        f"Colector: P_actual={current_pressure:.2f}bar, "
                        f"P_target={effective_target:.2f}bar, "
                        f"valve={valve_cmd:.2f}mA, t={elapsed:.1f}s"
                    )
                    
                    # Verificar si está en banda
                    in_band = self.check_in_band(current_pressure, effective_target)
                    
                    if in_band:
                        # Acumular tiempo en banda
                        time_in_band += (current_time - last_check_time)
                        self.state.time_in_band = time_in_band
                        
                        logger.debug(
                            f"En banda: {time_in_band:.1f}s / {stabilization_time}s"
                        )
                        
                        # Verificar estabilización
                        if time_in_band >= stabilization_time:
                            elapsed_total = time.time() - start_time
                            self.state.is_stable = True
                            self.successful_pressurizations += 1
                            
                            # Actualizar estadísticas
                            self.avg_time_to_pressure = (
                                (self.avg_time_to_pressure * (self.successful_pressurizations - 1) +
                                 elapsed_total) / self.successful_pressurizations
                            )
                            
                            msg = (
                                f"✓ Colector listo: {current_pressure:.2f}bar "
                                f"(target={effective_target:.2f}bar) en {elapsed_total:.1f}s"
                            )
                            logger.info(msg)
                            return True, msg
                    else:
                        # Fuera de banda, resetear contador
                        time_in_band = 0.0
                        self.state.time_in_band = 0.0
                        self.state.is_stable = False
                        
                        # Ajustar válvula si es necesario (opcional)
                        # Por ahora mantenemos el comando inicial
                        # En futuro se podría implementar ajuste fino aquí
                    
                    last_check_time = current_time
                    
                except Exception as e:
                    msg = f"Error al leer presión: {e}"
                    logger.error(msg)
                    self.failed_pressurizations += 1
                    return False, msg
            
            # Sleep corto para no saturar CPU
            time.sleep(0.1)
    
    def get_state(self) -> ControlState:
        """Retorna el estado actual del controlador."""
        return self.state
    
    def get_stats(self) -> Dict[str, Any]:
        """Retorna estadísticas del controlador."""
        return {
            'total_pressurizations': self.total_pressurizations,
            'successful_pressurizations': self.successful_pressurizations,
            'failed_pressurizations': self.failed_pressurizations,
            'success_rate': (
                self.successful_pressurizations / self.total_pressurizations * 100
                if self.total_pressurizations > 0 else 0.0
            ),
            'avg_time_to_pressure': self.avg_time_to_pressure,
            'current_state': self.state.to_dict()
        }
    
    def calibrate_point(self, pressure: float, valve_command: float) -> None:
        """
        Agrega o actualiza un punto de calibración.
        
        Args:
            pressure: Presión en bar
            valve_command: Comando de válvula en mA
        """
        self.pressure_map[pressure] = valve_command
        self.pressure_points = sorted(self.pressure_map.keys())
        logger.info(f"Calibración actualizada: {pressure:.1f}bar → {valve_command:.2f}mA")
    
    def export_calibration(self) -> Dict[float, float]:
        """Exporta la tabla de calibración actual."""
        return self.pressure_map.copy()
    
    def __repr__(self) -> str:
        """Representación en string del controlador."""
        return (
            f"SimpleColectorController("
            f"puntos={len(self.pressure_points)}, "
            f"target={self.state.target_pressure:.2f}bar, "
            f"valve={self.state.valve_command:.2f}mA, "
            f"stable={self.state.is_stable})"
        )


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

def create_simple_controller() -> SimpleColectorController:
    """
    Factory function para crear un controlador simple preconfigurado.
    
    Returns:
        Instancia de SimpleColectorController
    """
    return SimpleColectorController()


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
    print("CONTROLADOR SIMPLE - BANCO DE PRUEBAS HIDRÁULICO")
    print("=" * 70)
    
    # Crear controlador
    controller = create_simple_controller()
    print(f"\n✓ {controller}")
    
    # Simular funciones de hardware
    class MockHardware:
        def __init__(self):
            self.motor_on = False
            self.valve_cmd = 4.0
            self.pressure = 0.0
        
        def turn_motor_on(self):
            self.motor_on = True
            print("  [MOCK] Motor ON")
        
        def write_valve(self, cmd_ma: float):
            self.valve_cmd = cmd_ma
            # Simular respuesta de presión (inversa: menos mA → más presión)
            # Aproximación: 4mA=60bar, 20mA=0bar
            self.pressure = 60.0 * (20.0 - cmd_ma) / 16.0
            print(f"  [MOCK] Válvula → {cmd_ma:.2f}mA, P_col → {self.pressure:.2f}bar")
        
        def read_pressure(self) -> float:
            # Agregar ruido simulado
            import random
            noise = random.uniform(-0.2, 0.2)
            return self.pressure + noise
    
    hw = MockHardware()
    
    # Probar presurización
    print("\n📊 Prueba: Presurizar colector a 50 bar")
    print("-" * 70)
    
    success, message = controller.pressurize_colector(
        target_pressure=50.0,
        read_pressure_func=hw.read_pressure,
        write_valve_func=hw.write_valve,
        motor_on_func=hw.turn_motor_on,
        use_precharge=True,
        timeout=30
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


