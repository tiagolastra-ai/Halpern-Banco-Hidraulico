"""
Gestor de datos con lógica deadband inteligente
"""

import time
from datetime import datetime
from typing import Dict, Any, Optional
from src.config import (
    DEADBAND_ABS, DEADBAND_PERCENT, WATCHDOG_TIME,
    BLACKOUT_RECOVERY_CONTINUE_PERCENT, BLACKOUT_RECOVERY_ABORT_PERCENT,
    PRESSURE_SENSOR_DECIMALS, TEMPERATURE_SENSOR_DECIMALS
)
from src.models.sensor_data_model import SensorData


class DataManager:
    """
    Gestiona la lógica de deadband y decisión de guardado de datos
    """
    
    def __init__(self):
        self.last_pressures: Dict[str, float] = {}  # test_id -> last_pressure
        self.last_save_times: Dict[str, float] = {}  # test_id -> last_save_time
    
    def should_save_data(self, test_id: str, test_type: str, current_pressure: float,
                        current_time: float, test_start_time: Optional[float] = None,
                        test_state: Optional[str] = None,
                        test_context: Optional[str] = None) -> bool:
        """
        Determina si debe guardar datos según estrategia deadband
        
        Args:
            test_id: ID del test
            test_type: Tipo de test ('6min', '1h', '1000h', 'custom')
            current_pressure: Presión actual en bar
            current_time: Timestamp actual
            test_start_time: Timestamp del inicio del cronómetro (None si no iniciado)
            test_state: Estado actual del test
            test_context: Contexto activo del test (solo para distinguir finalización vs represurización)
            
        Returns:
            True si debe guardar, False si no
        """
        # ✅ VERIFICAR ESTADO PRIMERO (antes del cronómetro y deadband)
        # Estados que indican test completado o abortado - NO guardar datos
        finalization_states = [
            'completing_phase1', 'completed_cleanup',
            'aborting_phase1', 'aborted_cleanup'
        ]

        if test_state == 'equilibrating':
            # Solo considerar finalización si el contexto corresponde a completion/abort.
            if test_context in (None, 'completing', 'aborting'):
                print(f"  ❌ NO GUARDAR: Test en proceso de finalización (estado: {test_state}) para {test_id}")
                return False
        elif test_state in finalization_states:
            print(f"  ❌ NO GUARDAR: Test en proceso de finalización (estado: {test_state}) para {test_id}")
            return False
        
        # ✅ PERMITIR GUARDAR DESDE STARTING (incluso si cronómetro no iniciado)
        # Ya no verificamos test_start_time - guardamos desde el inicio del test
        
        # ✅ PRIMERA VEZ: Guardar inmediatamente (desde starting)
        if test_id not in self.last_pressures:
            print(f"  ✅ TRIGGER: Primera vez para {test_id} - guardar inmediatamente (estado: {test_state})")
            self._update_state(test_id, current_pressure, current_time)
            return True
        
        # Obtener configuración para el tipo de test
        deadband_abs = DEADBAND_ABS.get(test_type, DEADBAND_ABS['1h'])
        deadband_percent = DEADBAND_PERCENT.get(test_type, DEADBAND_PERCENT['1h'])
        watchdog_time = WATCHDOG_TIME.get(test_type, WATCHDOG_TIME['1h'])
        
        # Obtener valores anteriores (ahora seguros porque sabemos que existen)
        last_pressure = self.last_pressures[test_id]
        last_save_time = self.last_save_times[test_id]
        
        # # 🔍 DEBUG: Log detallado de evaluación de deadband
        # print(f"[DEBUG] data_manager.should_save_data evaluation:")
        # print(f"  - test_id: {test_id}")
        # print(f"  - test_type: '{test_type}'")
        # print(f"  - deadband_abs: {deadband_abs} bar")
        # print(f"  - deadband_percent: {deadband_percent}%")
        # print(f"  - watchdog_time: {watchdog_time} s")
        # print(f"  - current_pressure: {current_pressure:.3f} bar")
        # print(f"  - last_pressure: {last_pressure:.3f} bar")
        # print(f"  - current_time: {current_time:.1f}")
        # print(f"  - last_save_time: {last_save_time:.1f}")
        
        # 1. Verificar cambio absoluto (deadband absoluto)
        pressure_change_abs = abs(current_pressure - last_pressure)
        # print(f"  - pressure_change_abs: {pressure_change_abs:.3f} bar (threshold: {deadband_abs} bar)")
        if pressure_change_abs >= deadband_abs:
            # print(f"  ✅ TRIGGER: Cambio absoluto >= {deadband_abs} bar")
            self._update_state(test_id, current_pressure, current_time)
            return True
        
        # 2. Verificar cambio porcentual (deadband relativo)
        if last_pressure > 0:
            pressure_change_percent = abs((current_pressure - last_pressure) / last_pressure) * 100
            # print(f"  - pressure_change_percent: {pressure_change_percent:.2f}% (threshold: {deadband_percent}%)")
            if pressure_change_percent >= deadband_percent:
                # print(f"  ✅ TRIGGER: Cambio porcentual >= {deadband_percent}%")
                self._update_state(test_id, current_pressure, current_time)
                return True
        else:
            # print(f"  - pressure_change_percent: SKIPPED (last_pressure = 0)")
            pass
        
        # 3. Verificar watchdog temporal
        time_since_last_save = current_time - last_save_time
        # print(f"  - time_since_last_save: {time_since_last_save:.1f} s (threshold: {watchdog_time} s)")
        if time_since_last_save >= watchdog_time:
            # print(f"  ✅ TRIGGER: Watchdog temporal >= {watchdog_time} s")
            self._update_state(test_id, current_pressure, current_time)
            return True
        
        # print(f"  ❌ NO TRIGGER: Ninguna condición cumplida")
        return False
    
    def _update_state(self, test_id: str, current_pressure: float, current_time: float):
        """Actualiza el estado interno del gestor"""
        self.last_pressures[test_id] = current_pressure
        self.last_save_times[test_id] = current_time
    
    def create_sensor_data(self, test_id: str, pressure_bar: float, temperature_c: float,
                          test_state: Optional[str] = None,
                          test_start_time: Optional[float] = None) -> SensorData:
        """
        Crea un objeto SensorData con timestamp absoluto (hora real del sistema)
        y valores redondeados según la precisión de los sensores
        
        Args:
            test_id: ID del test
            pressure_bar: Presión en bar
            temperature_c: Temperatura en °C
            test_state: Estado actual del test (estado de la máquina de estado)
            test_start_time: Timestamp cuando se inició el cronómetro del test (usado para sincronización, no para timestamp)
            
        Returns:
            Objeto SensorData con timestamp absoluto en formato ISO completo y valores redondeados según precisión de sensores
        """
        # ✅ TIMESTAMP ABSOLUTO: Usar hora real del sistema (con fecha ISO)
        timestamp_str = datetime.now().isoformat()
        
        # ✅ PRECISIÓN DE SENSORES: Redondear según precisión configurada
        pressure_bar = round(pressure_bar, PRESSURE_SENSOR_DECIMALS)
        temperature_c = round(temperature_c, TEMPERATURE_SENSOR_DECIMALS)
        
        return SensorData(
            test_id=test_id,
            timestamp=timestamp_str,
            pressure_bar=pressure_bar,
            temperature_c=temperature_c,
            test_state=test_state
        )
    
    def should_continue_after_blackout(self, test_id: str, current_pressure: float, 
                                     setpoint_pressure: float) -> tuple[str, str]:
        """
        Determina la estrategia de recovery post-blackout
        
        Args:
            test_id: ID del test
            current_pressure: Presión actual de la rama
            setpoint_pressure: Presión objetivo (Pe)
            
        Returns:
            Tupla (action, reason) donde action es 'continue', 'repress', o 'abort'
        """
        if setpoint_pressure <= 0:
            return 'abort', 'Setpoint inválido'
        
        # Calcular caída de presión en porcentaje
        pressure_drop_percent = ((setpoint_pressure - current_pressure) / setpoint_pressure) * 100
        
        if pressure_drop_percent < BLACKOUT_RECOVERY_CONTINUE_PERCENT:
            return 'continue', f'Caída {pressure_drop_percent:.1f}% < {BLACKOUT_RECOVERY_CONTINUE_PERCENT}%, continuar directamente'
        elif pressure_drop_percent < BLACKOUT_RECOVERY_ABORT_PERCENT:
            return 'repress', f'Caída {pressure_drop_percent:.1f}% entre {BLACKOUT_RECOVERY_CONTINUE_PERCENT}% y {BLACKOUT_RECOVERY_ABORT_PERCENT}%, represurizar'
        else:
            return 'abort', f'Caída {pressure_drop_percent:.1f}% > {BLACKOUT_RECOVERY_ABORT_PERCENT}%, abortar'
    
    def get_deadband_config(self, test_type: str) -> Dict[str, float]:
        """
        Obtiene la configuración de deadband para un tipo de test
        
        Args:
            test_type: Tipo de test
            
        Returns:
            Diccionario con configuración
        """
        return {
            'deadband_abs': DEADBAND_ABS.get(test_type, DEADBAND_ABS['1h']),
            'deadband_percent': DEADBAND_PERCENT.get(test_type, DEADBAND_PERCENT['1h']),
            'watchdog_time': WATCHDOG_TIME.get(test_type, WATCHDOG_TIME['1h'])
        }
    
    def reset_test_state(self, test_id: str):
        """Resetea el estado interno para un test específico"""
        if test_id in self.last_pressures:
            del self.last_pressures[test_id]
        if test_id in self.last_save_times:
            del self.last_save_times[test_id]
    
    def get_test_state(self, test_id: str) -> Dict[str, Any]:
        """Obtiene el estado interno de un test"""
        return {
            'last_pressure': self.last_pressures.get(test_id),
            'last_save_time': self.last_save_times.get(test_id),
            'current_time': time.time()
        }


