"""
Helpers para tests hidráulicos
===============================
"""

from typing import Optional


def get_planned_duration_seconds(test_type: str, custom_duration: Optional[int] = None) -> Optional[int]:
    """
    Calcula la duración planificada en segundos desde el tipo de test.
    
    Args:
        test_type: Tipo de test ('6m', '1h', '1000h', 'custom')
        custom_duration: Duración personalizada en segundos (solo para 'custom')
    
    Returns:
        Duración planificada en segundos, o None si no se puede calcular
    """
    if test_type == '6m':
        return 6 * 60  # 360 segundos
    elif test_type == '1h':
        return 60 * 60  # 3600 segundos
    elif test_type == '1000h':
        return 1000 * 60 * 60  # 3600000 segundos
    elif test_type == 'custom':
        return custom_duration  # Duración personalizada
    return None

