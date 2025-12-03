"""
Gestor de espacio en SD y limpieza de datos antiguos
"""

import os
import shutil
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Tuple
from pathlib import Path
from src.config import SD_CLEANUP_DAYS, SD_KEEP_INDEXES_ONLY, LOCAL_DATA_PATH, RPI_DATA_PATH


class SpaceManager:
    """
    Gestiona el espacio en SD y la limpieza de datos antiguos
    """
    
    def __init__(self, rpi_path: str = RPI_DATA_PATH, local_path: str = LOCAL_DATA_PATH):
        self.rpi_path = rpi_path
        self.local_path = local_path
    
    def cleanup_old_data(self, days_to_keep: int = SD_CLEANUP_DAYS) -> Dict[str, Any]:
        """
        Limpia datos antiguos de la SD manteniendo solo índices si está configurado
        
        Args:
            days_to_keep: Días de datos a mantener en SD
            
        Returns:
            Diccionario con estadísticas de limpieza
        """
        print(f"🧹 Iniciando limpieza de datos antiguos (>{days_to_keep} días)")
        
        cutoff_date = datetime.now() - timedelta(days=days_to_keep)
        stats = {
            'files_processed': 0,
            'files_moved': 0,
            'files_deleted': 0,
            'space_freed_mb': 0,
            'errors': []
        }
        
        try:
            # Escanear estructura de carpetas por fecha
            for year in os.listdir(self.rpi_path):
                year_path = os.path.join(self.rpi_path, year)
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
                        
                        # Verificar si la fecha es anterior al cutoff
                        try:
                            folder_date = datetime(int(year), int(month), int(day))
                            if folder_date < cutoff_date:
                                self._cleanup_date_folder(day_path, stats)
                        except ValueError:
                            # Ignorar carpetas con nombres de fecha inválidos
                            continue
            
            print(f"✅ Limpieza completada: {stats['files_processed']} archivos procesados")
            print(f"   Movidos: {stats['files_moved']}")
            print(f"   Eliminados: {stats['files_deleted']}")
            print(f"   Espacio liberado: {stats['space_freed_mb']:.1f} MB")
            
        except Exception as e:
            error_msg = f"Error en limpieza: {e}"
            print(f"❌ {error_msg}")
            stats['errors'].append(error_msg)
        
        return stats
    
    def _cleanup_date_folder(self, day_path: str, stats: Dict[str, Any]):
        """
        Limpia una carpeta de fecha específica
        
        Args:
            day_path: Ruta de la carpeta del día
            stats: Diccionario de estadísticas a actualizar
        """
        try:
            for file in os.listdir(day_path):
                file_path = os.path.join(day_path, file)
                
                if file.endswith('.db'):
                    # Es una base de datos de test
                    stats['files_processed'] += 1
                    
                    if SD_KEEP_INDEXES_ONLY:
                        # Mover a local y mantener solo índice
                        self._move_to_local_and_keep_index(file_path, stats)
                    else:
                        # Eliminar completamente
                        self._delete_file(file_path, stats)
                
                elif file == 'index.json':
                    # Mantener índice JSON
                    continue
                
                else:
                    # Otros archivos, eliminar
                    if os.path.isfile(file_path):
                        self._delete_file(file_path, stats)
            
            # Si la carpeta está vacía, eliminarla
            if not os.listdir(day_path):
                os.rmdir(day_path)
                print(f"🗑️ Carpeta vacía eliminada: {day_path}")
        
        except Exception as e:
            error_msg = f"Error limpiando carpeta {day_path}: {e}"
            print(f"❌ {error_msg}")
            stats['errors'].append(error_msg)
    
    def _move_to_local_and_keep_index(self, db_path: str, stats: Dict[str, Any]):
        """
        Mueve una base de datos a local y mantiene solo el índice en SD
        
        Args:
            db_path: Ruta de la base de datos
            stats: Estadísticas a actualizar
        """
        try:
            # Crear estructura equivalente en local
            relative_path = os.path.relpath(db_path, self.rpi_path)
            local_db_path = os.path.join(self.local_path, relative_path)
            local_dir = os.path.dirname(local_db_path)
            os.makedirs(local_dir, exist_ok=True)
            
            # Mover archivo a local
            shutil.move(db_path, local_db_path)
            stats['files_moved'] += 1
            
            # Obtener tamaño del archivo
            file_size_mb = os.path.getsize(local_db_path) / (1024 * 1024)
            stats['space_freed_mb'] += file_size_mb
            
            # Crear índice JSON en SD
            self._create_index_from_db(local_db_path, db_path)
            
            print(f"📦 Movido a local: {os.path.basename(db_path)} ({file_size_mb:.1f} MB)")
        
        except Exception as e:
            error_msg = f"Error moviendo {db_path}: {e}"
            print(f"❌ {error_msg}")
            stats['errors'].append(error_msg)
    
    def _delete_file(self, file_path: str, stats: Dict[str, Any]):
        """
        Elimina un archivo y actualiza estadísticas
        
        Args:
            file_path: Ruta del archivo a eliminar
            stats: Estadísticas a actualizar
        """
        try:
            # Obtener tamaño antes de eliminar
            file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
            
            # Eliminar archivo
            os.remove(file_path)
            stats['files_deleted'] += 1
            stats['space_freed_mb'] += file_size_mb
            
            print(f"🗑️ Eliminado: {os.path.basename(file_path)} ({file_size_mb:.1f} MB)")
        
        except Exception as e:
            error_msg = f"Error eliminando {file_path}: {e}"
            print(f"❌ {error_msg}")
            stats['errors'].append(error_msg)
    
    def _create_index_from_db(self, local_db_path: str, rpi_index_path: str):
        """
        Crea un índice JSON en SD basado en la base de datos local
        
        Args:
            local_db_path: Ruta de la base de datos en local
            rpi_index_path: Ruta donde crear el índice en SD
        """
        try:
            # Importar aquí para evitar dependencias circulares
            from src.persistence.database_schema import DatabaseSchema
            
            # Leer datos de la base de datos local
            local_db = DatabaseSchema(local_db_path)
            running_tests = local_db.get_running_tests()
            
            # Crear índice con información básica
            index_data = {
                'source': 'moved_to_local',
                'local_path': local_db_path,
                'moved_at': datetime.now().isoformat(),
                'tests': [test.to_dict() for test in running_tests],
                'summary': {
                    'total_tests': len(running_tests),
                    'completed': len([t for t in running_tests if t.status == 'completed']),
                    'running': len([t for t in running_tests if t.status == 'running']),
                    'aborted': len([t for t in running_tests if t.status == 'aborted'])
                }
            }
            
            # Guardar índice en SD
            with open(rpi_index_path, 'w') as f:
                json.dump(index_data, f, indent=2)
            
            print(f"📄 Índice creado: {os.path.basename(rpi_index_path)}")
        
        except Exception as e:
            print(f"❌ Error creando índice: {e}")
    
    def get_storage_usage(self) -> Dict[str, Any]:
        """
        Obtiene estadísticas de uso de almacenamiento
        
        Returns:
            Diccionario con estadísticas de uso
        """
        stats = {
            'rpi': self._get_directory_size(self.rpi_path),
            'local': self._get_directory_size(self.local_path),
            'total': {}
        }
        
        # Calcular totales
        stats['total']['size_mb'] = stats['rpi']['size_mb'] + stats['local']['size_mb']
        stats['total']['files'] = stats['rpi']['files'] + stats['local']['files']
        stats['total']['directories'] = stats['rpi']['directories'] + stats['local']['directories']
        
        return stats
    
    def _get_directory_size(self, directory: str) -> Dict[str, Any]:
        """
        Calcula el tamaño y número de archivos en un directorio
        
        Args:
            directory: Directorio a analizar
            
        Returns:
            Diccionario con estadísticas
        """
        total_size = 0
        file_count = 0
        dir_count = 0
        
        try:
            for root, dirs, files in os.walk(directory):
                dir_count += len(dirs)
                for file in files:
                    file_path = os.path.join(root, file)
                    try:
                        total_size += os.path.getsize(file_path)
                        file_count += 1
                    except OSError:
                        # Ignorar archivos inaccesibles
                        continue
        except OSError:
            # Directorio no existe o no accesible
            pass
        
        return {
            'size_mb': total_size / (1024 * 1024),
            'files': file_count,
            'directories': dir_count
        }
    
    def get_oldest_data_date(self) -> Dict[str, Any]:
        """
        Obtiene la fecha del dato más antiguo en cada almacenamiento
        
        Returns:
            Diccionario con fechas más antiguas
        """
        result = {
            'rpi': None,
            'local': None
        }
        
        for storage_name, storage_path in [('rpi', self.rpi_path), ('local', self.local_path)]:
            try:
                oldest_date = self._find_oldest_date_in_storage(storage_path)
                result[storage_name] = oldest_date.isoformat() if oldest_date else None
            except Exception as e:
                print(f"Error analizando {storage_name}: {e}")
                result[storage_name] = None
        
        return result
    
    def _find_oldest_date_in_storage(self, storage_path: str) -> datetime:
        """
        Encuentra la fecha más antigua en un almacenamiento
        
        Args:
            storage_path: Ruta del almacenamiento
            
        Returns:
            Fecha más antigua encontrada
        """
        oldest_date = None
        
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
                        
                        try:
                            folder_date = datetime(int(year), int(month), int(day))
                            if oldest_date is None or folder_date < oldest_date:
                                oldest_date = folder_date
                        except ValueError:
                            # Ignorar carpetas con nombres de fecha inválidos
                            continue
        except OSError:
            # Directorio no existe
            pass
        
        return oldest_date
    
    def schedule_cleanup(self, days_to_keep: int = SD_CLEANUP_DAYS) -> bool:
        """
        Programa una limpieza automática
        
        Args:
            days_to_keep: Días de datos a mantener
            
        Returns:
            True si se programó exitosamente
        """
        try:
            # En una implementación real, esto podría usar un scheduler como cron
            # Por ahora, solo ejecutar la limpieza
            stats = self.cleanup_old_data(days_to_keep)
            
            print(f"🧹 Limpieza programada ejecutada:")
            print(f"   Archivos procesados: {stats['files_processed']}")
            print(f"   Espacio liberado: {stats['space_freed_mb']:.1f} MB")
            
            return True
        except Exception as e:
            print(f"❌ Error en limpieza programada: {e}")
            return False


