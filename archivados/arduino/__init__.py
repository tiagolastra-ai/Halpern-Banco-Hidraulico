"""
Hardware Arduino - Gemelo Digital
==================================

Módulo para comunicación I2C con Arduino Uno que simula los transmisores de presión
y la física del sistema hidráulico.

El Arduino actúa como esclavo I2C y simula:
- Transmisores de presión (colector, rama A, rama B)
- Sensor de temperatura
- Física del sistema hidráulico (presión, transferencia, temperatura)
"""

from .arduino_hardware_manager import ArduinoHardwareManager

__all__ = ['ArduinoHardwareManager']

