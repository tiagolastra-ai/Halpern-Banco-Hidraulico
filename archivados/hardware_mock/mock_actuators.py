"""
Actuadores Simulados - Hardware Mock
=====================================

Implementación de actuadores simulados para desarrollo sin hardware real.
"""

import time
from typing import Union
from .base import Actuator


class MockProportionalValve(Actuator):
    """
    Válvula proporcional simulada (4-20 mA).
    
    Válvula NO (Normalmente Abierta) - FAIL-SAFE:
    - 4 mA: 100% ABIERTA → despresuriza → mínima presión (seguro ante blackout)
    - 20 mA: 0% abierta (CERRADA) → presuriza → máxima presión
    
    Nota: get_opening_percent() retorna 0-100% basado en (mA-4)/16*100,
    pero físicamente 0%=ABIERTA, 100%=CERRADA para válvula NO.
    """
    
    def __init__(
        self,
        name: str = 'proporcional',
        min_ma: float = 4.0,
        max_ma: float = 20.0
    ):
        """
        Inicializa la válvula proporcional simulada.
        
        Args:
            name: Nombre de la válvula
            min_ma: Corriente mínima (mA)
            max_ma: Corriente máxima (mA)
        """
        self.name = name
        self.min_ma = min_ma
        self.max_ma = max_ma
        self._current_ma = min_ma  # Inicialmente 4mA (abierta, segura)
        self._last_update = time.time()
    
    def write(self, value_ma: float) -> None:
        """
        Escribe el comando de corriente a la válvula.
        
        Args:
            value_ma: Corriente en mA (4-20)
        """
        # Clamp al rango válido
        self._current_ma = max(self.min_ma, min(value_ma, self.max_ma))
        self._last_update = time.time()
    
    def get_current_value(self) -> float:
        """Obtiene el valor actual de corriente en mA."""
        return self._current_ma
    
    def get_opening_percent(self) -> float:
        """
        Obtiene el porcentaje normalizado (0-100%).
        
        ATENCIÓN para válvula NO: Este porcentaje es INVERSO al estado físico:
        - 0% (4mA) = Válvula físicamente ABIERTA (despresuriza)
        - 100% (20mA) = Válvula físicamente CERRADA (presuriza)
        
        Returns:
            Porcentaje normalizado de la señal (0-100%)
        """
        normalized = (self._current_ma - self.min_ma) / (self.max_ma - self.min_ma)
        return normalized * 100.0
    
    def __repr__(self) -> str:
        return f"MockProportionalValve(name={self.name}, I={self._current_ma:.2f}mA, open={self.get_opening_percent():.1f}%)"


class MockOnOffValve(Actuator):
    """
    Válvula ON/OFF simulada (NC - Normally Closed).
    
    Estados:
    - pin=0 (LOW): Cerrada (aislada, fail-safe)
    - pin=1 (HIGH): Abierta (conectada al colector)
    """
    
    def __init__(
        self,
        name: str,
        normally_closed: bool = True
    ):
        """
        Inicializa la válvula ON/OFF simulada.
        
        Args:
            name: Nombre de la válvula (ej: 'rama_a', 'rama_b')
            normally_closed: Si True, válvula NC (cerrada por defecto)
        """
        self.name = name
        self.normally_closed = normally_closed
        self._state = False  # False = cerrada, True = abierta
        self._pin_value = 0  # GPIO pin value
        self._last_update = time.time()
    
    def write(self, value: Union[bool, int]) -> None:
        """
        Escribe el estado de la válvula.
        
        Args:
            value: bool (True=abierta, False=cerrada) o int (1=abierta, 0=cerrada)
        """
        if isinstance(value, int):
            self._pin_value = value
            self._state = (value == 1)
        else:
            self._state = value
            self._pin_value = 1 if value else 0
        
        self._last_update = time.time()
    
    def get_current_value(self) -> bool:
        """Obtiene el estado actual (True=abierta, False=cerrada)."""
        return self._state
    
    def get_pin_value(self) -> int:
        """Obtiene el valor del pin GPIO (0 o 1)."""
        return self._pin_value
    
    def is_open(self) -> bool:
        """Verifica si la válvula está abierta."""
        return self._state
    
    def is_closed(self) -> bool:
        """Verifica si la válvula está cerrada."""
        return not self._state
    
    def __repr__(self) -> str:
        state_str = "ABIERTA" if self._state else "CERRADA"
        return f"MockOnOffValve(name={self.name}, state={state_str}, pin={self._pin_value})"


class MockMotor(Actuator):
    """
    Motor ON/OFF simulado.
    
    Controla la bomba hidráulica.
    """
    
    def __init__(self, name: str = 'motor'):
        """
        Inicializa el motor simulado.
        
        Args:
            name: Nombre del motor
        """
        self.name = name
        self._state = False  # False = OFF, True = ON
        self._last_update = time.time()
        self._startup_time: float = 0.0  # Timestamp cuando arranca
    
    def write(self, value: Union[bool, str]) -> None:
        """
        Escribe el estado del motor.
        
        Args:
            value: bool (True=ON, False=OFF) o str ('ON', 'OFF')
        """
        if isinstance(value, str):
            new_state = (value.upper() == 'ON')
        else:
            new_state = value
        
        # Detectar arranque
        if new_state and not self._state:
            self._startup_time = time.time()
        
        self._state = new_state
        self._last_update = time.time()
    
    def get_current_value(self) -> bool:
        """Obtiene el estado actual (True=ON, False=OFF)."""
        return self._state
    
    def is_on(self) -> bool:
        """Verifica si el motor está encendido."""
        return self._state
    
    def is_off(self) -> bool:
        """Verifica si el motor está apagado."""
        return not self._state
    
    def get_uptime(self) -> float:
        """Obtiene el tiempo desde que arrancó (segundos)."""
        if not self._state or self._startup_time == 0:
            return 0.0
        return time.time() - self._startup_time
    
    def is_ready(self, startup_delay: float = 3.0) -> bool:
        """
        Verifica si el motor está listo (pasó el tiempo de arranque).
        
        Args:
            startup_delay: Tiempo de arranque en segundos
        
        Returns:
            True si el motor está ON y pasó el startup delay
        """
        if not self._state:
            return False
        return self.get_uptime() >= startup_delay
    
    def __repr__(self) -> str:
        state_str = "ON" if self._state else "OFF"
        uptime = f", uptime={self.get_uptime():.1f}s" if self._state else ""
        return f"MockMotor(name={self.name}, state={state_str}{uptime})"


