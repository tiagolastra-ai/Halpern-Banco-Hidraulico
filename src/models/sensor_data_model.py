"""
Modelo de datos para SensorData
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class SensorData:
    """
    Modelo de datos para una muestra de sensores
    """
    test_id: str
    timestamp: str  # ✅ Timestamp absoluto en formato ISO completo
    pressure_bar: float
    temperature_c: float
    test_state: Optional[str] = None  # Estado de la máquina de estado
    id: Optional[int] = None  # ID de la base de datos
    
    def to_dict(self) -> dict:
        """Convierte el modelo a diccionario para serialización"""
        return {
            'id': self.id,
            'test_id': self.test_id,
            'timestamp': self.timestamp,  # ✅ Ya es string, no necesita isoformat()
            'pressure_bar': self.pressure_bar,
            'temperature_c': self.temperature_c,
            'test_state': self.test_state
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'SensorData':
        """Crea un SensorData desde un diccionario"""
        return cls(
            id=data.get('id'),
            test_id=data['test_id'],
            timestamp=data['timestamp'],  # ✅ Ya es string, no necesita fromisoformat()
            pressure_bar=data['pressure_bar'],
            temperature_c=data['temperature_c'],
            test_state=data.get('test_state')
        )
    
    def get_pressure_change_percent(self, previous_pressure: float) -> float:
        """Calcula el cambio de presión en porcentaje"""
        if previous_pressure == 0:
            return 0.0
        return ((self.pressure_bar - previous_pressure) / previous_pressure) * 100
    
    def get_pressure_change_abs(self, previous_pressure: float) -> float:
        """Calcula el cambio de presión absoluto en bar"""
        return abs(self.pressure_bar - previous_pressure)


