"""
Almacenamiento persistente en Raspberry Pi con índices JSON
"""

import os
import json
import shutil
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path

from src.config import RPI_DATA_PATH, LOCAL_DATA_PATH
from src.persistence.database_schema import DatabaseSchema
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData


class DualStorageManager:
    """
    Gestiona el almacenamiento persistente en la Raspberry Pi.
    """
    
    def __init__(self, rpi_path: str = RPI_DATA_PATH, local_path: Optional[str] = LOCAL_DATA_PATH):
        self.rpi_path = rpi_path
        # Índices JSON (por compatibilidad se permite customizar, por defecto usa la misma ruta que RPi)
        self.index_base_path = local_path or rpi_path
        self._ensure_directories()
    
    def _ensure_directories(self):
        """Asegura que los directorios de almacenamiento existen"""
        os.makedirs(self.rpi_path, exist_ok=True)
        os.makedirs(self.index_base_path, exist_ok=True)
    
    def get_test_db_path(self, test_id: str, storage_path: str) -> str:
        """Obtiene la ruta de la base de datos para un test específico"""
        # Crear estructura por fecha: YYYY/MM/DD/
        now = datetime.now()
        date_path = os.path.join(storage_path, str(now.year), f"{now.month:02d}", f"{now.day:02d}")
        os.makedirs(date_path, exist_ok=True)
        
        # Nombre del archivo: test_YYYYMMDD_HHMMSS.db
        db_filename = f"{test_id}.db"
        return os.path.join(date_path, db_filename)
    
    def save_test(self, test: Test) -> bool:
        """
        Guarda un test en el almacenamiento principal (Raspberry Pi).
        """
        rpi_success = False
        
        # Guardar en RPi
        try:
            # Primero intentar encontrar la base de datos existente
            rpi_db_path = self._find_test_db_path(test.id, self.rpi_path)
            # Si no existe, crear nueva ruta usando fecha actual
            if not rpi_db_path:
                rpi_db_path = self.get_test_db_path(test.id, self.rpi_path)
            
            rpi_db = DatabaseSchema(rpi_db_path)
            rpi_success = rpi_db.save_test(test)
        except Exception as e:
            print(f"Error guardando test en RPi: {e}")
        
        # Actualizar índices si se guardó correctamente
        if rpi_success:
            self._update_indexes(test)
        
        return rpi_success
    
    def save_sensor_data(self, sensor_data: SensorData) -> bool:
        """
        Guarda datos de sensores en el almacenamiento principal (Raspberry Pi)
        """
        rpi_success = False
        
        # Guardar en RPi
        try:
            rpi_db_path = self.get_test_db_path(sensor_data.test_id, self.rpi_path)
            rpi_db = DatabaseSchema(rpi_db_path)
            rpi_success = rpi_db.save_sensor_data(sensor_data)
        except Exception as e:
            print(f"Error guardando sensor data en RPi: {e}")
        
        return rpi_success
    
    def save_event(self, test_id: str, event_type: str, description: str, 
                   pressure_bar: Optional[float] = None) -> bool:
        """
        Guarda un evento crítico en el almacenamiento principal (Raspberry Pi)
        """
        rpi_success = False
        
        # Guardar en RPi
        try:
            rpi_db_path = self.get_test_db_path(test_id, self.rpi_path)
            rpi_db = DatabaseSchema(rpi_db_path)
            rpi_success = rpi_db.save_event(test_id, event_type, description, pressure_bar)
        except Exception as e:
            print(f"Error guardando evento en RPi: {e}")
        
        return rpi_success
    
    def get_test(self, test_id: str) -> Optional[Test]:
        """
        Obtiene un test exclusivamente desde el almacenamiento de la Raspberry Pi.
        """
        try:
            rpi_db_path = self._find_test_db_path(test_id, self.rpi_path)
            if rpi_db_path:
                rpi_db = DatabaseSchema(rpi_db_path)
                return rpi_db.get_test(test_id)
        except Exception as e:
            print(f"Error obteniendo test desde RPi: {e}")
        
        return None
    
    def get_last_sensor_data(self, test_id: str) -> Optional[SensorData]:
        """Obtiene el último dato de sensores de un test únicamente desde la Raspberry Pi."""
        try:
            rpi_db_path = self._find_test_db_path(test_id, self.rpi_path)
            if rpi_db_path:
                rpi_db = DatabaseSchema(rpi_db_path)
                return rpi_db.get_last_sensor_data(test_id)
        except Exception as e:
            print(f"Error obteniendo sensor data desde RPi: {e}")
        
        return None
    
    def get_running_tests(self, limit: int = 2) -> List[Test]:
        """
        Obtiene los tests en estado 'running', limitado a los más recientes.
        
        Args:
            limit: Número máximo de tests a retornar (por defecto 2, una por rama)
        
        Returns:
            Lista de tests 'running' ordenados por start_time DESC (más recientes primero)
        """
        running_tests = []
        
        # Buscar en RPi
        try:
            rpi_tests = self._scan_for_tests(self.rpi_path, 'running')
            running_tests.extend(rpi_tests)
        except Exception as e:
            print(f"Error escaneando tests running en RPi: {e}")
        
        # Ordenar por start_time DESC (más recientes primero)
        # Filtrar tests sin start_time al final
        running_tests_with_time = [t for t in running_tests if t.start_time]
        running_tests_without_time = [t for t in running_tests if not t.start_time]
        
        running_tests_with_time.sort(key=lambda t: t.start_time, reverse=True)
        
        # Combinar: primero los con tiempo, luego los sin tiempo
        sorted_tests = running_tests_with_time + running_tests_without_time
        
        # Limitar a los más recientes
        if len(sorted_tests) > limit:
            print(f"⚠️ Encontrados {len(sorted_tests)} tests 'running', limitando a los {limit} más recientes")
            return sorted_tests[:limit]
        
        return sorted_tests
    
    def _normalize_branch_id(self, branch: str) -> str:
        """
        Normaliza un branch_id para comparación consistente.
        
        Args:
            branch: Branch ID a normalizar
            
        Returns:
            Branch ID normalizado ('rama_a', 'rama_b', o el valor original)
        """
        branch_lower = str(branch).lower().strip()
        if branch_lower in ['1', 'rama_a', 'rama a', 'a']:
            return 'rama_a'
        elif branch_lower in ['2', 'rama_b', 'rama b', 'b']:
            return 'rama_b'
        else:
            return branch_lower
    
    def cleanup_stale_running_tests(self, max_age_days: Optional[int] = None, older_than_tests_by_branch: Optional[Dict[str, Test]] = None) -> int:
        """
        Marca como 'aborted' los tests 'running' que son más antiguos que los tests de referencia por rama.
        
        Si se proporciona `older_than_tests_by_branch`, limpia todos los tests más antiguos que esos por rama.
        Si se proporciona `max_age_days`, limpia tests más antiguos que ese umbral (compatibilidad).
        
        Args:
            max_age_days: Número máximo de días sin datos (solo si no se proporciona older_than_tests_by_branch)
            older_than_tests_by_branch: Diccionario {rama_normalizada: test_referencia} - se limpian todos los tests más antiguos que estos por rama
        
        Returns:
            Número de tests limpiados
        """
        running_tests = self.get_running_tests(limit=100)  # Obtener más para limpiar
        cleaned = 0
        
        # Determinar umbrales por rama
        cutoff_times_by_branch = {}
        
        if older_than_tests_by_branch and len(older_than_tests_by_branch) > 0:
            # Usar los tests de referencia por rama
            for branch_key, reference_test in older_than_tests_by_branch.items():
                if reference_test.start_time:
                    cutoff_times_by_branch[branch_key] = reference_test.start_time
                    print(f"🧹 Limpiando tests 'running' de {branch_key} más antiguos que {reference_test.id} (iniciado: {reference_test.start_time})...")
                elif reference_test.created_at:
                    cutoff_times_by_branch[branch_key] = reference_test.created_at
                    print(f"🧹 Limpiando tests 'running' de {branch_key} más antiguos que {reference_test.id} (creado: {reference_test.created_at})...")
            
            if not cutoff_times_by_branch:
                print("⚠️ Tests de referencia sin start_time/created_at - no se puede determinar umbral de limpieza")
                return 0
        elif max_age_days:
            # Modo compatibilidad: usar días (sin distinción por rama)
            global_cutoff_time = datetime.now() - timedelta(days=max_age_days)
            print(f"🧹 Limpiando tests 'running' antiguos (más de {max_age_days} días sin datos)...")
        else:
            # Sin parámetros, no limpiar
            print("⚠️ No se proporcionaron parámetros de limpieza")
            return 0
        
        for test in running_tests:
            # Normalizar branch del test
            test_branch_normalized = self._normalize_branch_id(test.branch)
            
            # Determinar el umbral para esta rama
            if older_than_tests_by_branch and test_branch_normalized in cutoff_times_by_branch:
                # Limpieza por rama: usar el umbral específico de esta rama
                cutoff_time = cutoff_times_by_branch[test_branch_normalized]
            elif max_age_days:
                # Limpieza por días: usar el umbral global
                cutoff_time = global_cutoff_time
            else:
                # Sin umbral para esta rama, saltar
                continue
            
            # Verificar si el test es más antiguo que el umbral
            if test.start_time and test.start_time < cutoff_time:
                # Test más antiguo que el umbral
                print(f"  🗑️ Limpiando test antiguo: {test.id} (rama: {test.branch}, iniciado: {test.start_time})")
                test.status = 'aborted'
                test.end_time = datetime.now()
                test.duration_seconds = test.get_duration_seconds()
                
                # Guardar en ambos almacenamientos
                rpi_success = self.save_test(test)
                if rpi_success:
                    cleaned += 1
                    print(f"    ✓ Test {test.id} marcado como 'aborted'")
                else:
                    print(f"    ✗ Error guardando test {test.id}")
            elif not test.start_time and test.created_at:
                # Test sin start_time, verificar por created_at
                if test.created_at < cutoff_time:
                    print(f"  🗑️ Limpiando test sin start_time: {test.id} (rama: {test.branch}, creado: {test.created_at})")
                    test.status = 'aborted'
                    test.end_time = datetime.now()
                    test.duration_seconds = test.get_duration_seconds()
                    
                    rpi_success = self.save_test(test)
                    if rpi_success:
                        cleaned += 1
                        print(f"    ✓ Test {test.id} marcado como 'aborted'")
                    else:
                        print(f"    ✗ Error guardando test {test.id}")
        
        if cleaned > 0:
            print(f"✅ Limpieza completada: {cleaned} test(s) marcados como 'aborted'")
        else:
            print(f"✅ No hay tests antiguos para limpiar")
        
        return cleaned
    
    def _find_test_db_path(self, test_id: str, storage_path: str) -> Optional[str]:
        """Busca la ruta de la base de datos de un test"""
        # Buscar en estructura de carpetas por fecha
        for year in os.listdir(storage_path):
            year_path = os.path.join(storage_path, year)
            if not os.path.isdir(year_path):
                continue
            
            for month in os.listdir(year_path):
                month_path = os.path.join(year_path, month)
                if not os.path.isdir(month_path):
                    continue
                
                for day in os.listdir(month_path):
                    day_path = os.path.join(month_path, day)
                    if not os.path.isdir(day_path):
                        continue
                    
                    db_path = os.path.join(day_path, f"{test_id}.db")
                    if os.path.exists(db_path):
                        return db_path
        
        return None
    
    def _scan_for_tests(self, storage_path: str, status: Optional[str] = None) -> List[Test]:
        """Escanea un almacenamiento buscando tests (opcionalmente filtrados por status)"""
        tests = []
        
        try:
            for year in os.listdir(storage_path):
                year_path = os.path.join(storage_path, year)
                if not os.path.isdir(year_path):
                    continue
                
                for month in os.listdir(year_path):
                    month_path = os.path.join(year_path, month)
                    if not os.path.isdir(month_path):
                        continue
                    
                    for day in os.listdir(month_path):
                        day_path = os.path.join(month_path, day)
                        if not os.path.isdir(day_path):
                            continue
                        
                        for file in os.listdir(day_path):
                            if file.endswith('.db'):
                                try:
                                    db_path = os.path.join(day_path, file)
                                    db = DatabaseSchema(db_path)
                                    
                                    # Obtener todos los tests de esta DB
                                    all_tests = db.get_all_tests()
                                    
                                    # Filtrar por status si se especifica
                                    if status is None:
                                        tests.extend(all_tests)
                                    else:
                                        tests.extend([t for t in all_tests if t.status == status])
                                except Exception as e:
                                    print(f"Error escaneando {db_path}: {e}")
        except OSError as e:
            print(f"Error accediendo a {storage_path}: {e}")
        
        return tests
    
    def _update_indexes(self, test: Test):
        """Actualiza los índices JSON con información del test"""
        try:
            # Actualizar índice del día
            self._update_daily_index(test)
            
            # Actualizar índice del mes
            self._update_monthly_index(test)
            
            # Actualizar índice del año
            self._update_yearly_index(test)
        except Exception as e:
            print(f"Error actualizando índices: {e}")
    
    def _update_daily_index(self, test: Test):
        """Actualiza el índice JSON del día"""
        now = datetime.now()
        index_path = os.path.join(self.index_base_path, str(now.year), f"{now.month:02d}", f"{now.day:02d}", "index.json")
        
        # Crear directorio si no existe
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        
        # Cargar índice existente o crear nuevo
        if os.path.exists(index_path):
            with open(index_path, 'r') as f:
                index_data = json.load(f)
        else:
            index_data = {
                "date": f"{now.year}-{now.month:02d}-{now.day:02d}",
                "tests": [],
                "summary": {
                    "total_tests": 0,
                    "completed": 0,
                    "running": 0,
                    "aborted": 0
                }
            }
        
        # Actualizar o agregar test
        test_found = False
        for i, existing_test in enumerate(index_data["tests"]):
            if existing_test["id"] == test.id:
                index_data["tests"][i] = test.to_dict()
                test_found = True
                break
        
        if not test_found:
            index_data["tests"].append(test.to_dict())
        
        # Actualizar resumen
        self._update_summary(index_data)
        
        # Guardar índice
        with open(index_path, 'w') as f:
            json.dump(index_data, f, indent=2)
    
    def _update_monthly_index(self, test: Test):
        """Actualiza el índice JSON del mes"""
        now = datetime.now()
        index_path = os.path.join(self.index_base_path, str(now.year), f"{now.month:02d}", "index.json")
        
        # Crear directorio si no existe
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        
        # Cargar índice existente o crear nuevo
        if os.path.exists(index_path):
            with open(index_path, 'r') as f:
                index_data = json.load(f)
        else:
            index_data = {
                "year": now.year,
                "month": now.month,
                "tests": [],
                "summary": {
                    "total_tests": 0,
                    "completed": 0,
                    "running": 0,
                    "aborted": 0
                }
            }
        
        # Actualizar o agregar test
        test_found = False
        for i, existing_test in enumerate(index_data["tests"]):
            if existing_test["id"] == test.id:
                index_data["tests"][i] = test.to_dict()
                test_found = True
                break
        
        if not test_found:
            index_data["tests"].append(test.to_dict())
        
        # Actualizar resumen
        self._update_summary(index_data)
        
        # Guardar índice
        with open(index_path, 'w') as f:
            json.dump(index_data, f, indent=2)
    
    def _update_yearly_index(self, test: Test):
        """Actualiza el índice JSON del año"""
        now = datetime.now()
        index_path = os.path.join(self.index_base_path, str(now.year), "index.json")
        
        # Crear directorio si no existe
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        
        # Cargar índice existente o crear nuevo
        if os.path.exists(index_path):
            with open(index_path, 'r') as f:
                index_data = json.load(f)
        else:
            index_data = {
                "year": now.year,
                "tests": [],
                "summary": {
                    "total_tests": 0,
                    "completed": 0,
                    "running": 0,
                    "aborted": 0
                }
            }
        
        # Actualizar o agregar test
        test_found = False
        for i, existing_test in enumerate(index_data["tests"]):
            if existing_test["id"] == test.id:
                index_data["tests"][i] = test.to_dict()
                test_found = True
                break
        
        if not test_found:
            index_data["tests"].append(test.to_dict())
        
        # Actualizar resumen
        self._update_summary(index_data)
        
        # Guardar índice
        with open(index_path, 'w') as f:
            json.dump(index_data, f, indent=2)
    
    def _update_summary(self, index_data: Dict[str, Any]):
        """Actualiza el resumen de tests en un índice"""
        tests = index_data.get("tests", [])
        
        summary = {
            "total_tests": len(tests),
            "completed": len([t for t in tests if t.get("status") == "completed"]),
            "running": len([t for t in tests if t.get("status") == "running"]),
            "aborted": len([t for t in tests if t.get("status") == "aborted"])
        }
        
        index_data["summary"] = summary
    
    def search_tests(self, operator: Optional[str] = None, test_type: Optional[str] = None,
                    status: Optional[str] = None, date_from: Optional[datetime] = None,
                    date_to: Optional[datetime] = None) -> List[Test]:
        """
        Busca tests según criterios
        
        Args:
            operator: Nombre del operario
            test_type: Tipo de test
            status: Estado del test
            date_from: Fecha desde
            date_to: Fecha hasta
            
        Returns:
            Lista de tests que coinciden con los criterios
        """
        all_tests = []
        seen_ids = set()  # Evitar duplicados
        
        # Buscar únicamente en el almacenamiento principal
        for storage_path in [self.rpi_path]:
            try:
                tests = self._scan_for_tests(storage_path, None)  # None = traer todos
                for test in tests:
                    if test.id not in seen_ids:  # Solo agregar si no existe
                        all_tests.append(test)
                        seen_ids.add(test.id)
            except Exception as e:
                print(f"Error buscando tests en {storage_path}: {e}")
        
        # Filtrar según criterios
        filtered_tests = []
        for test in all_tests:
            if operator and test.operator != operator:
                continue
            if test_type and test.test_type != test_type:
                continue
            if status and test.status != status:
                continue
            if date_from and test.start_time and test.start_time < date_from:
                continue
            if date_to and test.start_time and test.start_time > date_to:
                continue
            
            filtered_tests.append(test)
        
        return filtered_tests


