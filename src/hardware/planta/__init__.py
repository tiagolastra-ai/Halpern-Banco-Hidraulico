"""
Planta Hardware Manager
=======================

Gestor de hardware para comunicación con Arduino que simula la planta real.
Usa GPIO para control digital e I2C para comunicación bidireccional.
"""

from .planta_hardware_manager import PlantaHardwareManager, PlantaSensors, PlantaActuators

__all__ = ['PlantaHardwareManager', 'PlantaSensors', 'PlantaActuators']












