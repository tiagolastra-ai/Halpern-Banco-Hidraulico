"""
Controladores del Banco de Pruebas Hidráulico
==============================================

Este paquete contiene los controladores de lazo cerrado para el sistema.

Controladores disponibles:
- RampController: Control por rampa temporal (RECOMENDADO - Simple y predecible)
- SimpleColectorController: Control simple con lookup table
- PIController: Control PI avanzado
"""

from .ramp_controller import RampController, create_ramp_controller
from .test_timer import TestTimer

__all__ = [
    'RampController',
    'create_ramp_controller',
    'TestTimer'
]

