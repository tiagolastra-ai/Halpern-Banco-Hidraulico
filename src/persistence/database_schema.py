"""
Esquema de base de datos SQLite para tests
"""

import sqlite3
import os
from datetime import datetime
from typing import List, Optional, Dict, Any
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData


class DatabaseSchema:
    """
    Maneja el esquema de base de datos SQLite para un test individual
    """
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._ensure_directory()
        self._create_tables()
    
    @staticmethod
    def _parse_datetime(value) -> Optional[datetime]:
        """
        Parsea un valor a datetime de forma segura.
        
        Args:
            value: Valor a parsear (puede ser string, None, o otro tipo)
            
        Returns:
            datetime si el valor es un string válido, None en caso contrario
        """
        if value is None:
            return None
        if isinstance(value, str) and value.strip():
            try:
                return datetime.fromisoformat(value)
            except (ValueError, AttributeError):
                return None
        return None
    
    def _ensure_directory(self):
        """Asegura que el directorio de la base de datos existe"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
    
    def _create_tables(self):
        """Crea las tablas necesarias en la base de datos"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Tabla principal de tests
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tests (
                    id TEXT PRIMARY KEY,
                    operator TEXT NOT NULL,
                    test_type TEXT NOT NULL,
                    branch TEXT NOT NULL,
                    pn_bar REAL NOT NULL,
                    pe_bar REAL NOT NULL,
                    start_time TIMESTAMP NOT NULL,
                    end_time TIMESTAMP,
                    duration_seconds INTEGER,
                    status TEXT NOT NULL DEFAULT 'running',
                    final_pressure REAL,
                    repress_count INTEGER DEFAULT 0,
                    blackout_events INTEGER DEFAULT 0,
                    aborted_by_blackout INTEGER DEFAULT 0,
                    designacion_tubo TEXT,
                    nro_lote TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Migración: Agregar columna aborted_by_blackout si no existe (para bases de datos antiguas)
            try:
                cursor.execute("""
                    SELECT COUNT(*) FROM pragma_table_info('tests') 
                    WHERE name='aborted_by_blackout'
                """)
                if cursor.fetchone()[0] == 0:
                    cursor.execute("ALTER TABLE tests ADD COLUMN aborted_by_blackout INTEGER DEFAULT 0")
                    conn.commit()
            except Exception as e:
                # Si falla la migración, continuar (puede ser que la tabla no exista aún)
                pass
            
            # Migración: Agregar columnas de designación y lote si no existen
            try:
                cursor.execute("""
                    SELECT COUNT(*) FROM pragma_table_info('tests')
                    WHERE name='designacion_tubo'
                """)
                if cursor.fetchone()[0] == 0:
                    cursor.execute("ALTER TABLE tests ADD COLUMN designacion_tubo TEXT")
                    conn.commit()
            except Exception:
                pass
            
            try:
                cursor.execute("""
                    SELECT COUNT(*) FROM pragma_table_info('tests')
                    WHERE name='nro_lote'
                """)
                if cursor.fetchone()[0] == 0:
                    cursor.execute("ALTER TABLE tests ADD COLUMN nro_lote TEXT")
                    conn.commit()
            except Exception:
                pass
            
            # Migración: Agregar columna observaciones si no existe
            try:
                cursor.execute("""
                    SELECT COUNT(*) FROM pragma_table_info('tests')
                    WHERE name='observaciones'
                """)
                if cursor.fetchone()[0] == 0:
                    cursor.execute("ALTER TABLE tests ADD COLUMN observaciones TEXT")
                    conn.commit()
            except Exception:
                pass
            
            # Tabla de datos de sensores
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sensor_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_id TEXT NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    pressure_bar REAL NOT NULL,
                    temperature_c REAL NOT NULL,
                    test_state TEXT,
                    FOREIGN KEY (test_id) REFERENCES tests(id)
                )
            """)
            
            # Tabla de eventos críticos
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_id TEXT NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    event_type TEXT NOT NULL,
                    description TEXT,
                    pressure_bar REAL,
                    FOREIGN KEY (test_id) REFERENCES tests(id)
                )
            """)
            
            # Índices para optimizar consultas
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensor_data_test_id ON sensor_data(test_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensor_data_timestamp ON sensor_data(timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_test_id ON events(test_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp)")
            
            conn.commit()
    
    def save_test(self, test: Test) -> bool:
        """Guarda o actualiza un test en la base de datos"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Verificar si el test ya existe
                cursor.execute("SELECT id FROM tests WHERE id = ?", (test.id,))
                exists = cursor.fetchone() is not None
                
                if exists:
                    # Actualizar test existente
                    cursor.execute("""
                        UPDATE tests SET
                            operator = ?, test_type = ?, branch = ?, pn_bar = ?, pe_bar = ?,
                            start_time = ?, end_time = ?, duration_seconds = ?, status = ?,
                            final_pressure = ?, repress_count = ?, blackout_events = ?,
                            aborted_by_blackout = ?, designacion_tubo = ?, nro_lote = ?, observaciones = ?
                        WHERE id = ?
                    """, (
                        test.operator, test.test_type, test.branch, test.pn_bar, test.pe_bar,
                        test.start_time.isoformat() if test.start_time else None,
                        test.end_time.isoformat() if test.end_time else None,
                        test.duration_seconds, test.status, test.final_pressure,
                        test.repress_count, test.blackout_events,
                        1 if test.aborted_by_blackout else 0,
                        test.designacion_tubo, test.nro_lote,
                        getattr(test, 'observaciones', None),
                        test.id
                    ))
                else:
                    # Insertar nuevo test
                    cursor.execute("""
                        INSERT INTO tests (
                            id, operator, test_type, branch, pn_bar, pe_bar,
                            start_time, end_time, duration_seconds, status,
                            final_pressure, repress_count, blackout_events, 
                            aborted_by_blackout, designacion_tubo, nro_lote, observaciones, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        test.id, test.operator, test.test_type, test.branch, test.pn_bar, test.pe_bar,
                        test.start_time.isoformat() if test.start_time else None,
                        test.end_time.isoformat() if test.end_time else None,
                        test.duration_seconds, test.status, test.final_pressure,
                        test.repress_count, test.blackout_events,
                        1 if test.aborted_by_blackout else 0,
                        test.designacion_tubo, test.nro_lote,
                        getattr(test, 'observaciones', None),
                        test.created_at.isoformat() if test.created_at else None
                    ))
                
                conn.commit()
                return True
        except Exception as e:
            print(f"Error guardando test {test.id}: {e}")
            return False
    
    def save_sensor_data(self, sensor_data: SensorData) -> bool:
        """Guarda datos de sensores en la base de datos"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute("""
                    INSERT INTO sensor_data (
                        test_id, timestamp, pressure_bar, temperature_c,
                        test_state
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    sensor_data.test_id,
                    sensor_data.timestamp,  # ✅ Ya es string, no necesita isoformat()
                    sensor_data.pressure_bar,
                    sensor_data.temperature_c,
                    sensor_data.test_state
                ))
                
                conn.commit()
                return True
        except Exception as e:
            print(f"Error guardando sensor data: {e}")
            return False
    
    def save_event(self, test_id: str, event_type: str, description: str, 
                   pressure_bar: Optional[float] = None) -> bool:
        """Guarda un evento crítico en la base de datos"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute("""
                    INSERT INTO events (test_id, timestamp, event_type, description, pressure_bar)
                    VALUES (?, ?, ?, ?, ?)
                """, (test_id, datetime.now().isoformat(), event_type, description, pressure_bar))
                
                conn.commit()
                return True
        except Exception as e:
            print(f"Error guardando evento: {e}")
            return False
    
    def get_test(self, test_id: str) -> Optional[Test]:
        """Obtiene un test por ID"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM tests WHERE id = ?", (test_id,))
                row = cursor.fetchone()
                
                if row:
                    columns = [desc[0] for desc in cursor.description]
                    data = dict(zip(columns, row))
                    
                    return Test(
                        id=data['id'],
                        operator=data['operator'],
                        test_type=data['test_type'],
                        branch=data['branch'],
                        pn_bar=data['pn_bar'],
                        pe_bar=data['pe_bar'],
                        start_time=self._parse_datetime(data.get('start_time')),
                        end_time=self._parse_datetime(data.get('end_time')),
                        duration_seconds=data.get('duration_seconds'),
                        status=data.get('status', 'running'),
                        final_pressure=data.get('final_pressure'),
                        repress_count=data.get('repress_count', 0),
                        blackout_events=data.get('blackout_events', 0),
                        aborted_by_blackout=bool(data.get('aborted_by_blackout', 0)),
                        designacion_tubo=data.get('designacion_tubo'),
                        nro_lote=data.get('nro_lote'),
                        observaciones=data.get('observaciones'),
                        created_at=self._parse_datetime(data.get('created_at'))
                    )
                return None
        except Exception as e:
            print(f"Error obteniendo test {test_id}: {e}")
            return None
    
    def get_last_sensor_data(self, test_id: str) -> Optional[SensorData]:
        """Obtiene el último dato de sensores de un test"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT * FROM sensor_data 
                    WHERE test_id = ? 
                    ORDER BY timestamp DESC 
                    LIMIT 1
                """, (test_id,))
                row = cursor.fetchone()
                
                if row:
                    return SensorData(
                        id=row[0], test_id=row[1],
                        timestamp=row[2],  # ✅ Ya es string, no necesita fromisoformat()
                        pressure_bar=row[3], temperature_c=row[4],
                        test_state=row[5]
                    )
                return None
        except Exception as e:
            print(f"Error obteniendo último sensor data: {e}")
            return None
    
    def get_sensor_data_range(self, test_id: str, start_time: Optional[datetime] = None,
                             end_time: Optional[datetime] = None) -> List[SensorData]:
        """Obtiene datos de sensores en un rango de tiempo"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                query = "SELECT * FROM sensor_data WHERE test_id = ?"
                params = [test_id]
                
                if start_time:
                    query += " AND timestamp >= ?"
                    params.append(start_time.isoformat())
                
                if end_time:
                    query += " AND timestamp <= ?"
                    params.append(end_time.isoformat())
                
                query += " ORDER BY timestamp ASC"
                
                cursor.execute(query, params)
                rows = cursor.fetchall()
                
                return [SensorData(
                    id=row[0], test_id=row[1],
                    timestamp=row[2],  # ✅ Ya es string, no necesita fromisoformat()
                    pressure_bar=row[3], temperature_c=row[4],
                    test_state=row[5]
                ) for row in rows]
        except Exception as e:
            print(f"Error obteniendo sensor data range: {e}")
            return []
    
    def get_events(self, test_id: str) -> List[Dict[str, Any]]:
        """Obtiene todos los eventos de un test"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, timestamp, event_type, description, pressure_bar
                    FROM events 
                    WHERE test_id = ? 
                    ORDER BY timestamp ASC
                """, (test_id,))
                rows = cursor.fetchall()
                
                return [{
                    'id': row[0],
                    'timestamp': row[1],
                    'event_type': row[2],
                    'description': row[3],
                    'pressure_bar': row[4]
                } for row in rows]
        except Exception as e:
            print(f"Error obteniendo eventos: {e}")
            return []
    
    def get_running_tests(self, limit: int = 2) -> List[Test]:
        """
        Obtiene los tests en estado 'running', limitado a los más recientes.
        
        Args:
            limit: Número máximo de tests a retornar (por defecto 2, una por rama)
        
        Returns:
            Lista de tests 'running' ordenados por start_time DESC (más recientes primero)
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT * FROM tests 
                    WHERE status = 'running' 
                    ORDER BY start_time DESC 
                    LIMIT ?
                """, (limit,))
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                tests = []
                for row in rows:
                    data = dict(zip(columns, row))
                    tests.append(Test(
                        id=data['id'],
                        operator=data['operator'],
                        test_type=data['test_type'],
                        branch=data['branch'],
                        pn_bar=data['pn_bar'],
                        pe_bar=data['pe_bar'],
                        start_time=self._parse_datetime(data.get('start_time')),
                        end_time=self._parse_datetime(data.get('end_time')),
                        duration_seconds=data.get('duration_seconds'),
                        status=data.get('status', 'running'),
                        final_pressure=data.get('final_pressure'),
                        repress_count=data.get('repress_count', 0),
                        blackout_events=data.get('blackout_events', 0),
                        aborted_by_blackout=bool(data.get('aborted_by_blackout', 0)),
                        designacion_tubo=data.get('designacion_tubo'),
                        nro_lote=data.get('nro_lote'),
                        observaciones=data.get('observaciones'),
                        created_at=self._parse_datetime(data.get('created_at'))
                    ))
                return tests
        except Exception as e:
            print(f"Error obteniendo tests running: {e}")
            return []
    
    def get_all_tests(self) -> List[Test]:
        """Obtiene todos los tests de la base de datos"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM tests")
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                tests = []
                for row in rows:
                    data = dict(zip(columns, row))
                    tests.append(Test(
                        id=data['id'],
                        operator=data['operator'],
                        test_type=data['test_type'],
                        branch=data['branch'],
                        pn_bar=data['pn_bar'],
                        pe_bar=data['pe_bar'],
                        start_time=self._parse_datetime(data.get('start_time')),
                        end_time=self._parse_datetime(data.get('end_time')),
                        duration_seconds=data.get('duration_seconds'),
                        status=data.get('status', 'running'),
                        final_pressure=data.get('final_pressure'),
                        repress_count=data.get('repress_count', 0),
                        blackout_events=data.get('blackout_events', 0),
                        aborted_by_blackout=bool(data.get('aborted_by_blackout', 0)),
                        designacion_tubo=data.get('designacion_tubo'),
                        nro_lote=data.get('nro_lote'),
                        observaciones=data.get('observaciones'),
                        created_at=self._parse_datetime(data.get('created_at'))
                    ))
                return tests
        except Exception as e:
            print(f"Error obteniendo todos los tests: {e}")
            return []


