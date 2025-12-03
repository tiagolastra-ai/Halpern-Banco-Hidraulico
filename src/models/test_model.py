"""
Modelo de datos para Tests
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Test:
    """
    Modelo de datos para un test/ensayo
    """
    id: str
    operator: str
    test_type: str  # '6min', '1h', '1000h', 'custom'
    branch: str
    pn_bar: float  # Presión nominal
    pe_bar: float  # Presión de ensayo
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    status: str = 'running'  # 'running', 'completed', 'aborted', 'error'
    final_pressure: Optional[float] = None
    repress_count: int = 0
    blackout_events: int = 0
    aborted_by_blackout: bool = False  # Indica si fue abortado por blackout
    designacion_tubo: Optional[str] = None
    nro_lote: Optional[str] = None
    observaciones: Optional[str] = None
    created_at: Optional[datetime] = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()
    
    def to_dict(self) -> dict:
        """Convierte el modelo a diccionario para serialización"""
        return {
            'id': self.id,
            'operator': self.operator,
            'test_type': self.test_type,
            'branch': self.branch,
            'pn_bar': self.pn_bar,
            'pe_bar': self.pe_bar,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'duration_seconds': self.duration_seconds,
            'status': self.status,
            'final_pressure': self.final_pressure,
            'repress_count': self.repress_count,
            'blackout_events': self.blackout_events,
            'aborted_by_blackout': self.aborted_by_blackout,
            'designacion_tubo': self.designacion_tubo,
            'nro_lote': self.nro_lote,
            'observaciones': self.observaciones,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'Test':
        """Crea un Test desde un diccionario"""
        return cls(
            id=data['id'],
            operator=data['operator'],
            test_type=data['test_type'],
            branch=data['branch'],
            pn_bar=data['pn_bar'],
            pe_bar=data['pe_bar'],
            start_time=datetime.fromisoformat(data['start_time']) if data.get('start_time') else None,
            end_time=datetime.fromisoformat(data['end_time']) if data.get('end_time') else None,
            duration_seconds=data.get('duration_seconds'),
            status=data.get('status', 'running'),
            final_pressure=data.get('final_pressure'),
            repress_count=data.get('repress_count', 0),
            blackout_events=data.get('blackout_events', 0),
            aborted_by_blackout=data.get('aborted_by_blackout', False),
            designacion_tubo=data.get('designacion_tubo'),
            nro_lote=data.get('nro_lote'),
            observaciones=data.get('observaciones'),
            created_at=datetime.fromisoformat(data['created_at']) if data.get('created_at') else None
        )
    
    def is_completed(self) -> bool:
        """Verifica si el test está completado"""
        return self.status in ['completed', 'aborted', 'error']
    
    def is_running(self) -> bool:
        """Verifica si el test está en ejecución"""
        return self.status == 'running'
    
    def get_duration_seconds(self) -> int:
        """
        Calcula la duración real en segundos (tiempo entre start_time y end_time).
        
        NOTA: Este método calcula el tiempo real transcurrido, no el tiempo del cronómetro.
        Para tests activos, el campo duration_seconds debe contener el tiempo del cronómetro
        que se actualiza desde el controlador.
        
        Returns:
            Tiempo real transcurrido en segundos
        """
        if self.end_time and self.start_time:
            return int((self.end_time - self.start_time).total_seconds())
        elif self.start_time:
            return int((datetime.now() - self.start_time).total_seconds())
        return 0


