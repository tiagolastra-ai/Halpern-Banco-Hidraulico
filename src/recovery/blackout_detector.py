"""
Detector de blackout y tests interrumpidos
"""

import time
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from src.config import BLACKOUT_DETECTION_TIMEOUT_S
from src.persistence.dual_storage import DualStorageManager
from src.models.test_model import Test


class BlackoutDetector:
    """
    Detecta tests interrumpidos por blackout al iniciar el sistema
    """
    
    def __init__(self, storage_manager: DualStorageManager):
        self.storage_manager = storage_manager
    
    def detect_blackout_interruption(self) -> Optional[List[Dict[str, Any]]]:
        """
        Detecta si hubo un blackout que interrumpió tests.
        
        Filtra por rama: solo considera el test más reciente de cada rama.
        Procesa todos los tests que tienen blackout (uno por rama).
        Escalable: si hay más ramas en el futuro, procesará el último test de cada rama.
        
        Returns:
            Lista de diccionarios con información de tests interrumpidos (uno por rama),
            o None si no hay blackouts detectados
        """
        print("🔍 Verificando tests interrumpidos por blackout...")
        
        # Buscar tests en estado 'running' (limitado a los más recientes)
        running_tests = self.storage_manager.get_running_tests(limit=10)
        
        if not running_tests:
            print("✅ No hay tests en ejecución")
            return None
        
        print(f"⚠️ Encontrados {len(running_tests)} tests en estado 'running'")
        
        # Filtrar por rama: máximo 1 test por rama (el más reciente de cada rama)
        tests_by_branch = {}
        for test in running_tests:
            # Normalizar branch_id para comparación
            branch = str(test.branch).lower().strip()
            # Mapear variaciones comunes de nombres de rama
            if branch in ['1', 'rama_a', 'rama a', 'a']:
                branch_key = 'rama_a'
            elif branch in ['2', 'rama_b', 'rama b', 'b']:
                branch_key = 'rama_b'
            else:
                # Si no coincide, usar el valor original como clave
                branch_key = branch
            
            # Si no hay test para esta rama, o este test es más reciente, usarlo
            if branch_key not in tests_by_branch:
                tests_by_branch[branch_key] = test
            elif test.start_time and tests_by_branch[branch_key].start_time:
                if test.start_time > tests_by_branch[branch_key].start_time:
                    tests_by_branch[branch_key] = test
        
        # Obtener los tests filtrados (máximo 1 por rama)
        filtered_tests = list(tests_by_branch.values())
        
        # Si hay más de 2 ramas (caso anormal), tomar solo los 2 más recientes
        if len(filtered_tests) > 2:
            print(f"⚠️ Más de 2 ramas con tests running detectadas, usando los 2 tests más recientes")
            filtered_tests.sort(key=lambda t: t.start_time if t.start_time else datetime.min, reverse=True)
            filtered_tests = filtered_tests[:2]
        
        print(f"📋 Analizando {len(filtered_tests)} test(s) (último de cada rama): {[t.id for t in filtered_tests]}")
        
        # Al reiniciar, cualquier test en 'running' debe pasar por recuperación
        blackout_tests = []
        for test in filtered_tests:
            print(f"🔍 Preparando recovery para test {test.id} (rama: {test.branch})...")
            
            # Obtener último dato de sensores (opcional, para información)
            last_sensor_data = self.storage_manager.get_last_sensor_data(test.id)
            
            blackout_info = self._create_blackout_info(
                test,
                0,
                "Reinicio del sistema - test en ejecución"
            )
            
            if last_sensor_data:
                try:
                    blackout_info['last_data_time'] = datetime.fromisoformat(last_sensor_data.timestamp)
                except Exception:
                    blackout_info['last_data_time'] = None
            
            blackout_tests.append(blackout_info)
        
        print(f"🚨 Tests pendientes de recovery tras reinicio: {len(blackout_tests)} (uno por rama)")
        return blackout_tests if blackout_tests else None
    
    def _create_blackout_info(self, test: Test, blackout_duration: float, reason: str) -> Dict[str, Any]:
        """
        Crea la información de blackout para un test
        
        Args:
            test: Test interrumpido
            blackout_duration: Duración del blackout en segundos
            reason: Razón del blackout
            
        Returns:
            Diccionario con información del blackout
        """
        return {
            'interrupted_test': test,
            'blackout_duration': blackout_duration,
            'reason': reason,
            'detection_time': datetime.now(),
            'last_data_time': None  # Se llenará si hay datos
        }
    
    def get_test_blackout_info(self, test_id: str) -> Optional[Dict[str, Any]]:
        """
        Obtiene información específica de blackout para un test
        
        Args:
            test_id: ID del test a verificar
            
        Returns:
            Información de blackout o None si no hay blackout
        """
        # Obtener test
        test = self.storage_manager.get_test(test_id)
        if not test or test.status != 'running':
            return None
        
        # Obtener último dato
        last_sensor_data = self.storage_manager.get_last_sensor_data(test_id)
        if not last_sensor_data:
            return self._create_blackout_info(test, 0, "Sin datos de sensores")
        
        # Calcular tiempo desde último dato
        current_time = time.time()
        last_data_time = datetime.fromisoformat(last_sensor_data.timestamp).timestamp()
        time_since_last_data = current_time - last_data_time
        
        if time_since_last_data > BLACKOUT_DETECTION_TIMEOUT_S:
            return self._create_blackout_info(test, time_since_last_data, "Blackout detectado")
        
        return None
    
    def scan_all_storage_for_running_tests(self) -> List[Test]:
        """
        Escanea todos los almacenamientos buscando tests en estado 'running'
        
        Returns:
            Lista de tests en estado 'running'
        """
        return self.storage_manager.get_running_tests()
    
    def get_blackout_statistics(self) -> Dict[str, Any]:
        """
        Obtiene estadísticas de blackouts detectados
        
        Returns:
            Diccionario con estadísticas
        """
        running_tests = self.storage_manager.get_running_tests()
        
        stats = {
            'total_running_tests': len(running_tests),
            'blackout_candidates': 0,
            'healthy_tests': 0,
            'tests_without_data': 0
        }
        
        current_time = time.time()
        
        for test in running_tests:
            last_sensor_data = self.storage_manager.get_last_sensor_data(test.id)
            
            if not last_sensor_data:
                stats['tests_without_data'] += 1
                stats['blackout_candidates'] += 1
            else:
                last_data_time = datetime.fromisoformat(last_sensor_data.timestamp).timestamp()
                time_since_last_data = current_time - last_data_time
                
                if time_since_last_data > BLACKOUT_DETECTION_TIMEOUT_S:
                    stats['blackout_candidates'] += 1
                else:
                    stats['healthy_tests'] += 1
        
        return stats
    
    def is_blackout_detected(self) -> bool:
        """
        Verifica si hay blackouts detectados
        
        Returns:
            True si hay blackouts, False si no
        """
        blackout_tests = self.detect_blackout_interruption()
        return blackout_tests is not None and len(blackout_tests) > 0
    
    def get_blackout_summary(self) -> str:
        """
        Obtiene un resumen de texto de la situación de blackout
        
        Returns:
            String con resumen
        """
        stats = self.get_blackout_statistics()
        
        if stats['total_running_tests'] == 0:
            return "✅ No hay tests en ejecución"
        
        if stats['blackout_candidates'] == 0:
            return f"✅ {stats['healthy_tests']} tests activos y saludables"
        
        return (f"⚠️ {stats['blackout_candidates']} tests con posible blackout "
                f"({stats['tests_without_data']} sin datos, "
                f"{stats['healthy_tests']} saludables)")


