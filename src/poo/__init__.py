"""
Módulo POO - Máquina de Estados para Tests
===========================================

Implementación orientada a objetos de la máquina de estados para control de tests.
"""

from src.poo.colector_manager import ColectorResourceManager
from src.poo.shared_system_state import SharedSystemState
from src.poo.system_state_machine import SystemStateMachine

# TestStateMachine se importa condicionalmente para evitar dependencias circulares
try:
    from src.poo.test_state_machine import TestStateMachine
    __all__ = [
        'TestStateMachine',
        'ColectorResourceManager',
        'SharedSystemState',
        'SystemStateMachine',
    ]
except ImportError:
    __all__ = [
        'ColectorResourceManager',
        'SharedSystemState',
        'SystemStateMachine',
    ]

