"""
Hardware Abstraction Layer - Banco de Pruebas Hidráulico
========================================================

Este paquete contiene la abstracción del hardware físico del banco.

Componentes:
- base: Interfaces abstractas para sensores y actuadores
- mock_*: Implementaciones simuladas para desarrollo sin RPi
- real_*: Implementaciones reales para producción (futuro)

Uso:
    # Desarrollo (sin hardware real)
    from src.hardware import create_mock_hardware
    hw = create_mock_hardware()
    
    # Producción (con RPi)
    from src.hardware import create_real_hardware
    hw = create_real_hardware()
"""

from .base import Sensor, Actuator
from .mock_sensors import MockPressureSensor, MockTemperatureSensor
from .mock_actuators import MockProportionalValve, MockOnOffValve, MockMotor
from .mock_manager import MockHardwareManager, create_mock_hardware

__all__ = [
    # Base
    'Sensor',
    'Actuator',
    # Mock components
    'MockPressureSensor',
    'MockTemperatureSensor',
    'MockProportionalValve',
    'MockOnOffValve',
    'MockMotor',
    # Manager
    'MockHardwareManager',
    'create_mock_hardware'
]


