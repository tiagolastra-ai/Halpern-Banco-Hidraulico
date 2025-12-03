"""
Controlador PI (Proporcional-Integral) para Control de Presión
================================================================

Este módulo implementa un controlador PI robusto para el control de presión
en el banco de pruebas hidráulico mediante la válvula proporcional 4-20 mA.

Características:
- Anti-windup para evitar saturación del término integral
- Zona muerta configurable para reducir desgaste
- Límite de tasa de cambio para prevenir golpe de ariete
- Reset automático en cambios de estado/setpoint
- Modo freeze durante arranque de motor
- Logging completo para análisis y sintonización

Autor: Sistema de Control Banco Halpern
Versión: 1.0
Fecha: Octubre 2024
"""

import time
from typing import Optional, Dict, Any
from dataclasses import dataclass
import logging

# Importar configuración
try:
    from src.config import (
        PI_CONTROL_ENABLED,
        PI_GAINS,
        PI_INTEGRAL_MAX,
        PI_INTEGRAL_MIN,
        PI_DEADBAND_PERCENT,
        PI_MAX_RATE_OF_CHANGE_MA,
        PI_RESET_ON_STATE_CHANGE,
        PI_RESET_ON_SETPOINT_CHANGE,
        PI_MOTOR_STARTUP_FREEZE_S,
        PI_OUTPUT_MODE,
        VALVE_PROP_MIN_MA,
        VALVE_PROP_MAX_MA,
        CONTROL_FREQUENCY_HZ,
        BAND_PERCENT_DEFAULT
    )
except ImportError:
    # Valores por defecto si no se puede importar config
    PI_CONTROL_ENABLED = True
    PI_GAINS = {
        'colector': {'kp': 0.8, 'ki': 0.1},
        'repress': {'kp': 0.4, 'ki': 0.05},
        'maintenance': {'kp': 0.2, 'ki': 0.02},
        'recovery': {'kp': 0.5, 'ki': 0.08}
    }
    PI_INTEGRAL_MAX = 10.0
    PI_INTEGRAL_MIN = -10.0
    PI_DEADBAND_PERCENT = 50.0
    PI_MAX_RATE_OF_CHANGE_MA = 2.0
    PI_RESET_ON_STATE_CHANGE = True
    PI_RESET_ON_SETPOINT_CHANGE = True
    PI_MOTOR_STARTUP_FREEZE_S = 3
    PI_OUTPUT_MODE = 'direct'
    VALVE_PROP_MIN_MA = 4.0
    VALVE_PROP_MAX_MA = 20.0
    from config import CONTROL_FREQUENCY_HZ
    BAND_PERCENT_DEFAULT = 2.0


logger = logging.getLogger(__name__)


@dataclass
class PIState:
    """Estado interno del controlador PI."""
    error: float = 0.0
    error_prev: float = 0.0
    integral: float = 0.0
    output: float = 0.0
    output_prev: float = 0.0
    setpoint: float = 0.0
    process_value: float = 0.0
    timestamp: float = 0.0
    
    def to_dict(self) -> Dict[str, float]:
        """Convierte el estado a diccionario para logging."""
        return {
            'error': self.error,
            'error_prev': self.error_prev,
            'integral': self.integral,
            'output': self.output,
            'output_prev': self.output_prev,
            'setpoint': self.setpoint,
            'process_value': self.process_value,
            'timestamp': self.timestamp
        }


class PIController:
    """
    Controlador PI para control de presión mediante válvula proporcional.
    
    El controlador implementa la ecuación:
        output = Kp * error + Ki * integral(error * dt)
    
    Con las siguientes características de seguridad:
    - Anti-windup: Limita la acumulación del término integral
    - Deadband: No corrige si el error está dentro de un umbral
    - Rate limiting: Limita la velocidad de cambio de la salida
    - Saturación: Limita la salida entre min/max
    
    Uso:
        # Crear controlador para colector
        pi = PIController(mode='colector')
        
        # Configurar setpoint
        pi.set_setpoint(50.0)  # 50 bar
        
        # Cada ciclo de control (frecuencia dinámica)
        pressure_actual = read_pressure_sensor()
        valve_cmd = pi.update(pressure_actual, dt=1.0 / CONTROL_FREQUENCY_HZ)
        write_valve_command(valve_cmd)
    """
    
    def __init__(
        self,
        mode: str = 'colector',
        kp: Optional[float] = None,
        ki: Optional[float] = None,
        output_limits: tuple = (VALVE_PROP_MIN_MA, VALVE_PROP_MAX_MA),
        integral_limits: tuple = (PI_INTEGRAL_MIN, PI_INTEGRAL_MAX),
        sample_time: float = 1.0 / CONTROL_FREQUENCY_HZ
    ):
        """
        Inicializa el controlador PI.
        
        Args:
            mode: Modo de operación ('colector', 'repress', 'maintenance', 'recovery')
            kp: Ganancia proporcional (si None, usa valor de config según mode)
            ki: Ganancia integral (si None, usa valor de config según mode)
            output_limits: Tupla (min, max) para la salida en mA
            integral_limits: Tupla (min, max) para el término integral
            sample_time: Tiempo de muestreo en segundos (default: 1.0s)
        """
        self.mode = mode
        self.sample_time = sample_time
        
        # Cargar ganancias según modo
        if kp is None or ki is None:
            gains = PI_GAINS.get(mode, PI_GAINS['colector'])
            self.kp = gains['kp'] if kp is None else kp
            self.ki = gains['ki'] if ki is None else ki
        else:
            self.kp = kp
            self.ki = ki
        
        # Límites
        self.output_min, self.output_max = output_limits
        self.integral_min, self.integral_max = integral_limits
        
        # Estado interno
        self.state = PIState()
        
        # Control de tiempo
        self.last_update_time: Optional[float] = None
        self.motor_start_time: Optional[float] = None
        self.is_motor_frozen = False
        
        # Configuración
        self.enabled = PI_CONTROL_ENABLED
        self.deadband_percent = PI_DEADBAND_PERCENT
        self.max_rate_of_change = PI_MAX_RATE_OF_CHANGE_MA
        self.reset_on_state_change = PI_RESET_ON_STATE_CHANGE
        self.reset_on_setpoint_change = PI_RESET_ON_SETPOINT_CHANGE
        self.motor_startup_freeze = PI_MOTOR_STARTUP_FREEZE_S
        self.output_mode = PI_OUTPUT_MODE
        
        # Estadísticas
        self.iterations = 0
        self.reset_count = 0
        self.saturation_count = 0
        self.deadband_count = 0
        
        logger.info(
            f"PIController inicializado: mode={mode}, Kp={self.kp:.3f}, "
            f"Ki={self.ki:.3f}, limits={output_limits}"
        )
    
    def set_setpoint(self, setpoint: float) -> None:
        """
        Establece un nuevo setpoint.
        
        Args:
            setpoint: Nuevo valor de setpoint en bar
        """
        old_setpoint = self.state.setpoint
        self.state.setpoint = setpoint
        
        # Reset integral si cambió el setpoint y está habilitado
        if self.reset_on_setpoint_change and abs(setpoint - old_setpoint) > 0.01:
            self.reset_integral()
            logger.info(f"Setpoint cambiado: {old_setpoint:.2f} → {setpoint:.2f} bar (integral reset)")
    
    def update(
        self,
        process_value: float,
        dt: Optional[float] = None,
        band_abs: Optional[float] = None
    ) -> float:
        """
        Actualiza el controlador PI y retorna la salida.
        
        Args:
            process_value: Valor actual de presión en bar
            dt: Delta de tiempo en segundos (si None, usa sample_time)
            band_abs: Banda absoluta en bar para zona muerta (si None, calcula del setpoint)
        
        Returns:
            Comando para válvula proporcional en mA (4-20 mA)
        """
        if not self.enabled:
            logger.warning("PI Controller está deshabilitado")
            return self.state.output
        
        # Control de tiempo
        current_time = time.time()
        if dt is None:
            if self.last_update_time is not None:
                dt = current_time - self.last_update_time
            else:
                dt = self.sample_time
        self.last_update_time = current_time
        
        # Verificar freeze por motor startup
        if self.is_motor_frozen:
            if self.motor_start_time is not None:
                elapsed = current_time - self.motor_start_time
                if elapsed < self.motor_startup_freeze:
                    logger.debug(f"PI frozen (motor startup): {elapsed:.1f}s / {self.motor_startup_freeze}s")
                    return VALVE_PROP_MIN_MA  # Válvula ABIERTA (4mA, segura/despresuriza durante startup)
                else:
                    self.unfreeze_motor()
        
        # Actualizar estado
        self.state.process_value = process_value
        self.state.error_prev = self.state.error
        self.state.output_prev = self.state.output
        self.state.timestamp = current_time
        self.iterations += 1
        
        # Calcular error
        error = self.state.setpoint - process_value
        
        # Invertir error si modo reverse
        if self.output_mode == 'reverse':
            error = -error
        
        self.state.error = error
        
        # Calcular banda absoluta si no se proporciona
        if band_abs is None:
            band_abs = self.state.setpoint * (BAND_PERCENT_DEFAULT / 100.0)
        
        # Zona muerta (deadband): No corregir si dentro del X% de la banda
        deadband_threshold = band_abs * (self.deadband_percent / 100.0)
        if abs(error) < deadband_threshold:
            self.deadband_count += 1
            logger.debug(
                f"PI dentro de deadband: error={error:.3f}bar < {deadband_threshold:.3f}bar, "
                f"manteniendo output={self.state.output:.2f}mA"
            )
            return self.state.output
        
        # Término Proporcional
        p_term = self.kp * error
        
        # Término Integral (acumulación con anti-windup)
        self.state.integral += error * dt
        
        # Clamping anti-windup
        if self.state.integral > self.integral_max:
            self.state.integral = self.integral_max
            self.saturation_count += 1
        elif self.state.integral < self.integral_min:
            self.state.integral = self.integral_min
            self.saturation_count += 1
        
        i_term = self.ki * self.state.integral
        
        # Salida sin saturar
        output_raw = p_term + i_term
        
        # Aplicar límites de saturación
        output_saturated = self._clamp(output_raw, self.output_min, self.output_max)
        
        # Back-calculation anti-windup: Si la salida está saturada, deshacer integración
        if output_saturated != output_raw:
            # Calcular cuánto se saturó
            saturation_error = output_saturated - output_raw
            # Deshacer parte de la integración (back-calculation)
            self.state.integral -= (saturation_error / self.ki) if self.ki != 0 else 0
            self.saturation_count += 1
            logger.debug(f"PI saturado: raw={output_raw:.2f}, sat={output_saturated:.2f}")
        
        # Aplicar límite de tasa de cambio (rate limiting)
        max_change = self.max_rate_of_change * dt
        output_limited = self._clamp(
            output_saturated,
            self.state.output_prev - max_change,
            self.state.output_prev + max_change
        )
        
        if output_limited != output_saturated:
            logger.debug(
                f"PI rate limited: {output_saturated:.2f} → {output_limited:.2f} "
                f"(max Δ={max_change:.2f}mA)"
            )
        
        # Transformar salida PI a comando de válvula (4-20 mA)
        # El PI calcula un valor que necesitamos convertir a mA
        # Para válvulas proporcionales: menos mA = más presión
        valve_cmd = self._pi_output_to_valve_command(output_limited)
        
        # Actualizar salida
        self.state.output = valve_cmd
        
        # Logging detallado cada 5 iteraciones para debugging
        if self.iterations % 5 == 0:
            logger.info(
                f"PI[{self.mode}] #{self.iterations}: "
                f"SP={self.state.setpoint:.2f}bar, "
                f"PV={process_value:.2f}bar, "
                f"E={error:.3f}bar, "
                f"P={p_term:.2f}, I={i_term:.2f}, "
                f"PI_OUT={output_limited:.2f}, VALVE={valve_cmd:.2f}mA"
            )
        
        return valve_cmd
    
    def reset(self) -> None:
        """
        Reset completo del controlador (integral, output, errores).
        """
        self.state.integral = 0.0
        self.state.error = 0.0
        self.state.error_prev = 0.0
        self.state.output = VALVE_PROP_MIN_MA  # Válvula ABIERTA (4mA, seguro/despresuriza)
        self.state.output_prev = VALVE_PROP_MIN_MA
        self.reset_count += 1
        logger.info(f"PI Controller reseteado completamente (reset #{self.reset_count})")
    
    def reset_integral(self) -> None:
        """
        Reset solo del término integral (mantiene output actual).
        """
        self.state.integral = 0.0
        self.reset_count += 1
        logger.debug("PI integral term reset")
    
    def freeze_motor_startup(self) -> None:
        """
        Congela el PI durante el arranque del motor.
        Durante este tiempo, la salida será VALVE_PROP_MIN_MA (válvula ABIERTA, 4mA, segura).
        Esto despresuriza el sistema temporalmente mientras el motor arranca.
        """
        self.is_motor_frozen = True
        self.motor_start_time = time.time()
        self.reset_integral()  # Reset integral durante freeze
        logger.info(f"PI frozen por motor startup ({self.motor_startup_freeze}s)")
    
    def unfreeze_motor(self) -> None:
        """
        Descongela el PI tras el arranque del motor.
        """
        self.is_motor_frozen = False
        self.motor_start_time = None
        logger.info("PI unfreezed - motor listo")
    
    def set_gains(self, kp: float, ki: float) -> None:
        """
        Cambia las ganancias del controlador en tiempo real.
        
        Args:
            kp: Nueva ganancia proporcional
            ki: Nueva ganancia integral
        """
        old_kp, old_ki = self.kp, self.ki
        self.kp = kp
        self.ki = ki
        logger.info(f"Ganancias PI cambiadas: Kp {old_kp:.3f}→{kp:.3f}, Ki {old_ki:.3f}→{ki:.3f}")
    
    def set_mode(self, mode: str) -> None:
        """
        Cambia el modo del controlador y carga las ganancias correspondientes.
        
        Args:
            mode: Nuevo modo ('colector', 'repress', 'maintenance', 'recovery')
        """
        if mode not in PI_GAINS:
            logger.error(f"Modo PI inválido: {mode}")
            return
        
        old_mode = self.mode
        self.mode = mode
        gains = PI_GAINS[mode]
        self.set_gains(gains['kp'], gains['ki'])
        
        if self.reset_on_state_change:
            self.reset_integral()
        
        logger.info(f"Modo PI cambiado: {old_mode} → {mode}")
    
    def get_state(self) -> PIState:
        """
        Retorna el estado actual del controlador.
        
        Returns:
            Copia del estado interno
        """
        return self.state
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Retorna estadísticas del controlador para análisis.
        
        Returns:
            Diccionario con estadísticas
        """
        return {
            'mode': self.mode,
            'iterations': self.iterations,
            'reset_count': self.reset_count,
            'saturation_count': self.saturation_count,
            'deadband_count': self.deadband_count,
            'kp': self.kp,
            'ki': self.ki,
            'enabled': self.enabled,
            'frozen': self.is_motor_frozen,
            'current_state': self.state.to_dict()
        }
    
    def _pi_output_to_valve_command(self, pi_output: float) -> float:
        """
        Convierte la salida del PI a comando de válvula en mA.
        
        Args:
            pi_output: Salida del controlador PI
            
        Returns:
            Comando de válvula en mA (4-20 mA)
        """
        # MAPEO DIRECTO para VÁLVULA NORMALMENTE ABIERTA (NO) - FAIL-SAFE
        # 
        # Comportamiento de la válvula:
        # - 4 mA = 100% abierta = DESPRESURIZA (seguro ante blackout) ✓
        # - 20 mA = 0% abierta (cerrada) = PRESURIZA
        # 
        # En modo 'direct': error = SP - PV (sin invertir)
        # 
        # Lógica de control:
        # - Si P < SP → error positivo → pi_output positivo → MÁS mA → CERRAR → MÁS presión ✓
        # - Si P > SP → error negativo → pi_output negativo → MENOS mA → ABRIR → MENOS presión ✓
        
        # Rango esperado del PI con ganancias actuales: -100 a +100
        # Rango de válvula: 4-20 mA
        
        # Mapeo lineal DIRECTO (pi_output y mA en la misma dirección):
        # pi_output = +100 (P muy bajo) → 20mA (cerrar totalmente → aumentar presión)
        # pi_output = 0 (en setpoint) → 12mA (posición neutral)
        # pi_output = -100 (P muy alto) → 4mA (abrir totalmente → reducir presión/despresurizar)
        
        valve_cmd = 12.0 + (pi_output / 100.0) * 8.0  # ⬅️ SUMA para válvula NO
        
        # Asegurar límites
        valve_cmd = self._clamp(valve_cmd, self.output_min, self.output_max)
        
        return valve_cmd
    
    def _clamp(self, value: float, min_val: float, max_val: float) -> float:
        """
        Limita un valor entre min y max.
        
        Args:
            value: Valor a limitar
            min_val: Valor mínimo
            max_val: Valor máximo
        
        Returns:
            Valor limitado
        """
        return max(min_val, min(value, max_val))
    
    def __repr__(self) -> str:
        """Representación en string del controlador."""
        return (
            f"PIController(mode={self.mode}, Kp={self.kp:.3f}, Ki={self.ki:.3f}, "
            f"SP={self.state.setpoint:.2f}bar, OUT={self.state.output:.2f}mA, "
            f"enabled={self.enabled})"
        )


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

def create_pi_controller(mode: str, setpoint: float = 0.0) -> PIController:
    """
    Factory function para crear un controlador PI preconfigurado.
    
    Args:
        mode: Modo de operación ('colector', 'repress', 'maintenance', 'recovery')
        setpoint: Setpoint inicial en bar
    
    Returns:
        Instancia de PIController configurada
    """
    pi = PIController(mode=mode)
    if setpoint > 0:
        pi.set_setpoint(setpoint)
    return pi


def tune_pi_gains(
    test_data: Dict[str, list],
    method: str = 'ziegler-nichols'
) -> Dict[str, float]:
    """
    Auto-tuning de ganancias PI basado en datos de prueba.
    
    Args:
        test_data: Diccionario con listas de 'time', 'setpoint', 'pressure'
        method: Método de sintonización ('ziegler-nichols', 'manual')
    
    Returns:
        Diccionario con 'kp' y 'ki' calculados
    
    Note:
        Implementación futura para auto-tuning avanzado.
    """
    raise NotImplementedError("Auto-tuning no implementado aún")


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
    print("CONTROLADOR PI - BANCO DE PRUEBAS HIDRÁULICO")
    print("=" * 70)
    
    # Crear controlador para colector
    pi_colector = create_pi_controller(mode='colector', setpoint=50.0)
    print(f"\n✓ {pi_colector}")
    
    # Simular ciclo de control
    print("\n📊 Simulación de control (10 ciclos):")
    print("Setpoint: 50.0 bar")
    print("-" * 70)
    print(f"{'Ciclo':<6} {'P_actual':<10} {'Error':<10} {'Output':<10} {'Integral':<10}")
    print("-" * 70)
    
    # Simular presión creciendo de 0 a setpoint
    pressures = [0, 10, 20, 30, 38, 44, 48, 49.5, 50.2, 50.0]
    
    for i, p_actual in enumerate(pressures, 1):
        output = pi_colector.update(p_actual, dt=1.0 / CONTROL_FREQUENCY_HZ)
        state = pi_colector.get_state()
        print(
            f"{i:<6} {p_actual:<10.2f} {state.error:<10.3f} "
            f"{output:<10.2f} {state.integral:<10.3f}"
        )
    
    # Estadísticas
    print("\n📈 Estadísticas finales:")
    stats = pi_colector.get_stats()
    for key, value in stats.items():
        if key != 'current_state':
            print(f"  {key}: {value}")
    
    print("\n" + "=" * 70)

