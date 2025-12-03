"""
Interfaces Abstractas - Hardware
=================================

Define las interfaces base para todos los componentes de hardware.
"""

from abc import ABC, abstractmethod
from typing import Any


class Sensor(ABC):
    """Interfaz base para todos los sensores."""
    
    @abstractmethod
    def read(self) -> float:
        """Lee el valor actual del sensor."""
        pass
    
    @abstractmethod
    def is_valid(self) -> bool:
        """Verifica si la lectura es válida (no NaN, dentro de rango)."""
        pass


class Actuator(ABC):
    """Interfaz base para todos los actuadores."""
    
    @abstractmethod
    def write(self, value: Any) -> None:
        """Escribe un valor al actuador."""
        pass
    
    @abstractmethod
    def get_current_value(self) -> Any:
        """Obtiene el valor actual del actuador."""
        pass


