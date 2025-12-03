"""
Sistema de recovery automático post-blackout
"""

import time
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
from src.config import (
    BLACKOUT_RECOVERY_CONTINUE_PERCENT, BLACKOUT_RECOVERY_ABORT_PERCENT,
    BLACKOUT_RECOVERY_REPRESS_PERCENT
)
from src.persistence.data_manager import DataManager
from src.persistence.dual_storage import DualStorageManager
from src.models.test_model import Test


class AutoRecovery:
    """
    Maneja la recuperación automática de tests interrumpidos por blackout
    """
    
    def __init__(self, storage_manager: DualStorageManager, data_manager: DataManager):
        self.storage_manager = storage_manager
        self.data_manager = data_manager
    
    def handle_blackout_recovery_auto(self, blackout_info: Dict[str, Any]) -> bool:
        """
        Maneja automáticamente la recuperación de un test interrumpido
        
        Args:
            blackout_info: Información del blackout detectado
            
        Returns:
            True si la recuperación fue exitosa, False si falló
        """
        test = blackout_info['interrupted_test']
        blackout_duration = blackout_info['blackout_duration']
        reason = blackout_info['reason']
        
        print(f"🔄 RECOVERY AUTOMÁTICO INICIADO")
        print(f"   Test: {test.id}")
        print(f"   Blackout: {blackout_duration:.1f}s")
        print(f"   Razón: {reason}")
        
        # Determinar estrategia de recovery (pasar blackout_info completo)
        action, action_reason = self._determine_recovery_strategy(test, blackout_duration, blackout_info)
        
        print(f"   Estrategia: {action.upper()}")
        print(f"   Razón: {action_reason}")
        
        # Ejecutar recovery
        # Si la acción es 'abort', asegurar que la razón incluya "blackout" para establecer el flag
        if action == 'abort' and 'blackout' not in action_reason.lower():
            action_reason = f"Blackout detectado - {action_reason}"
        
        success = self._execute_recovery(test, action, action_reason)
        
        if success:
            print(f"✅ RECOVERY EXITOSO: {action}")
            self._log_recovery_event(test.id, action, action_reason, blackout_duration)
        else:
            print(f"❌ FALLO EN RECOVERY: {action}")
            self._log_recovery_event(test.id, 'failed', f"Fallo en {action}", blackout_duration)
        
        return success
    
    def _determine_recovery_strategy(self, test: Test, blackout_duration: float, blackout_info: Dict[str, Any]) -> Tuple[str, str]:
        """
        Determina la estrategia de recovery basándose en el estado actual del hardware.
        
        Prioridad: Usar estado real del hardware si está disponible.
        Si no está disponible, simular basándose en duración del blackout.
        
        Args:
            test: Test interrumpido
            blackout_duration: Duración del blackout en segundos
            blackout_info: Información completa del blackout (incluye current_hardware_state si está disponible)
            
        Returns:
            Tupla (action, reason) donde action es 'continue', 'repress', o 'abort'
        """
        # ✅ PRIORIDAD: Usar estado real del hardware si está disponible
        if 'current_hardware_state' in blackout_info and blackout_info['current_hardware_state']:
            hw_state = blackout_info['current_hardware_state']
            # Determinar qué rama corresponde a este test
            branch_id = test.branch  # 'rama_a', 'rama_b', '1', '2', etc.
            
            # Mapear branch_id a presión correspondiente
            if 'rama_a' in branch_id.lower() or branch_id == '1':
                current_pressure = hw_state.get('p_rama_a', 0.0)
            elif 'rama_b' in branch_id.lower() or branch_id == '2':
                current_pressure = hw_state.get('p_rama_b', 0.0)
            else:
                # Fallback: usar presión del colector
                current_pressure = hw_state.get('p_colector', 0.0)
            
            print(f"   Presión actual (hardware real): {current_pressure:.2f} bar")
            
            # ✅ DETECCIÓN ESPECIAL PARA MOCK:
            # Si la presión es 0 y el test debería tener presión, es hardware mock
            # El hardware mock no mantiene estado, por lo que el test no es recuperable
            if current_pressure == 0.0 and test.pe_bar > 5.0:
                print(f"   ⚠️ Presión en 0 bar - Hardware mock detectado (no mantiene estado)")
                print(f"   ⚠️ Test no recuperable con hardware simulado")
                return 'abort', 'Hardware simulado no mantiene estado - Test no recuperable'
        else:
            # Fallback: simular presión (comportamiento anterior)
            current_pressure = self._simulate_current_pressure(test.pe_bar, blackout_duration)
            print(f"   Presión actual simulada: {current_pressure:.2f} bar")
        
        print(f"   Setpoint: {test.pe_bar:.2f} bar")
        
        # Usar la lógica del DataManager para determinar estrategia
        action, reason = self.data_manager.should_continue_after_blackout(
            test.id, current_pressure, test.pe_bar
        )
        
        return action, reason
    
    def _simulate_current_pressure(self, setpoint: float, blackout_duration: float) -> float:
        """
        Simula la presión actual basándose en la duración del blackout
        
        En implementación real, esto se reemplazaría con lectura real del hardware
        """
        # Simular caída de presión basada en duración del blackout
        # Fuga típica: ~0.1 bar por hora
        leak_rate_per_hour = 0.1  # bar/hora
        leak_rate_per_second = leak_rate_per_hour / 3600  # bar/segundo
        
        pressure_drop = leak_rate_per_second * blackout_duration
        current_pressure = max(0, setpoint - pressure_drop)
        
        return current_pressure
    
    def _execute_recovery(self, test: Test, action: str, reason: str) -> bool:
        """
        Ejecuta la estrategia de recovery determinada
        
        Args:
            test: Test a recuperar
            action: Acción a ejecutar ('continue', 'repress', 'abort')
            reason: Razón de la acción
            
        Returns:
            True si exitoso, False si falló
        """
        try:
            if action == 'continue':
                return self._continue_test(test, reason)
            elif action == 'repress':
                return self._repressurize_test(test, reason)
            elif action == 'abort':
                return self._abort_test(test, reason)
            else:
                print(f"❌ Acción de recovery desconocida: {action}")
                return False
        except Exception as e:
            print(f"❌ Error ejecutando recovery: {e}")
            return False
    
    def _continue_test(self, test: Test, reason: str) -> bool:
        """
        Continúa el test directamente sin represurización
        
        Args:
            test: Test a continuar
            reason: Razón para continuar
            
        Returns:
            True si exitoso
        """
        print(f"🔄 Continuando test {test.id} directamente")
        
        # Actualizar estado del test (persistencia usa 'running')
        test.status = 'running'
        
        # Guardar en almacenamiento principal (RPi)
        if self.storage_manager.save_test(test):
            print(f"✅ Test {test.id} continuado exitosamente")
            return True
        else:
            print(f"❌ Error guardando test {test.id}")
            return False
    
    def _repressurize_test(self, test: Test, reason: str) -> bool:
        """
        Represuriza y continúa el test
        
        Args:
            test: Test a represurizar
            reason: Razón para represurizar
            
        Returns:
            True si exitoso
        """
        print(f"🔄 Represurizando test {test.id}")
        
        # Actualizar estado del test (mantener 'running' para persistencia)
        test.status = 'running'
        test.repress_count += 1
        
        # Guardar estado de represurización
        if self.storage_manager.save_test(test):
            print(f"✅ Test {test.id} en represurización")
            
            # Simular proceso de represurización
            # En implementación real, esto activaría el control de presión
            time.sleep(1)  # Simular tiempo de represurización
            
            # Cambiar a estado de test running (persistencia => 'running')
            test.status = 'running'
            self.storage_manager.save_test(test)
            
            return True
        else:
            print(f"❌ Error guardando test {test.id} en represurización")
            return False
    
    def _abort_test(self, test: Test, reason: str) -> bool:
        """
        Aborta el test por blackout o porque no es recuperable
        
        Args:
            test: Test a abortar
            reason: Razón para abortar (puede incluir "no recuperable" o "blackout")
            
        Returns:
            True si exitoso
        """
        print(f"🔄 Abortando test {test.id}")
        
        # Determinar si es "no recuperable" o aborto normal
        is_not_recoverable = 'no recuperable' in reason.lower() or 'no mantiene estado' in reason.lower()
        is_blackout_abort = 'blackout' in reason.lower() or 'blackout detectado' in reason.lower()
        
        if is_not_recoverable:
            print(f"   ⚠️ Test marcado como NO RECUPERABLE: {reason}")
        
        if is_blackout_abort:
            print(f"   ⚠️ Test abortado por BLACKOUT: {reason}")
        
        # Actualizar estado del test
        test.status = 'aborted'
        test.end_time = datetime.now()
        test.duration_seconds = test.get_duration_seconds()
        test.aborted_by_blackout = is_blackout_abort  # Establecer flag de blackout
        
        # Guardar estado final en almacenamiento principal
        if self.storage_manager.save_test(test):
            if is_blackout_abort:
                print(f"✅ Test {test.id} abortado por blackout (flag: aborted_by_blackout=True)")
            elif is_not_recoverable:
                print(f"✅ Test {test.id} marcado como NO RECUPERABLE y abortado")
            else:
                print(f"✅ Test {test.id} abortado exitosamente")
            return True
        else:
            print(f"❌ Error guardando test {test.id} abortado")
            return False
    
    def _log_recovery_event(self, test_id: str, action: str, reason: str, blackout_duration: float):
        """
        Registra un evento de recovery en la base de datos
        
        Args:
            test_id: ID del test
            action: Acción realizada
            reason: Razón de la acción
            blackout_duration: Duración del blackout
        """
        event_type = f"blackout_recovery_{action}"
        description = f"Recovery automático: {action} - {reason} (blackout: {blackout_duration:.1f}s)"
        
        # Guardar evento en ambos almacenamientos
        self.storage_manager.save_event(test_id, event_type, description)
    
    def attempt_test_continuation(self, test_id: str) -> bool:
        """
        Intenta continuar un test específico
        
        Args:
            test_id: ID del test a continuar
            
        Returns:
            True si exitoso
        """
        # Obtener test
        test = self.storage_manager.get_test(test_id)
        if not test:
            print(f"❌ Test {test_id} no encontrado")
            return False
        
        # Crear información de blackout simulada
        blackout_info = {
            'interrupted_test': test,
            'blackout_duration': 0,  # Simular blackout mínimo
            'reason': 'Continuación manual',
            'detection_time': datetime.now()
        }
        
        return self.handle_blackout_recovery_auto(blackout_info)
    
    def get_recovery_status(self, test_id: str) -> Dict[str, Any]:
        """
        Obtiene el estado de recovery de un test
        
        Args:
            test_id: ID del test
            
        Returns:
            Diccionario con estado de recovery
        """
        test = self.storage_manager.get_test(test_id)
        if not test:
            return {'error': 'Test no encontrado'}
        
        return {
            'test_id': test_id,
            'status': test.status,
            'repress_count': test.repress_count,
            'blackout_events': test.blackout_events,
            'is_running': test.is_running(),
            'is_completed': test.is_completed()
        }


