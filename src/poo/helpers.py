"""
Funciones Auxiliares para TestStateMachine
===========================================

Funciones helper extraídas de main_simple.py para uso en POO.
"""


def get_adaptive_tolerance(setpoint_bar: float) -> float:
    """
    Calcula tolerancia adaptativa según la presión objetivo.
    
    Args:
        setpoint_bar: Presión objetivo en bar
    
    Returns:
        Tolerancia en bar
    
    Equivalente a main_simple.py líneas 33-48
    """
    if setpoint_bar <= 30:
        return 0.3  # Tolerancia estricta para presiones bajas
    elif setpoint_bar <= 50:
        return 0.5  # Tolerancia media para presiones medias
    else:
        return 0.8  # Tolerancia amplia para presiones altas (>50 bar)


def map_branch_id_to_hardware(branch_id: str, mode: str) -> str:
    """
    Mapea branch_id a nombre de hardware según el modo.
    
    Args:
        branch_id: ID de rama desde HMI ('1', '2', 'rama_a', etc.)
        mode: 'simulation' o 'normal'
    
    Returns:
        Nombre de rama para hardware ('rama_a', 'rama_b', '1', '2', etc.)
    
    Equivalente a main_simple.py líneas 122-151
    """
    branch_normalized = (branch_id or '').strip().lower()
    
    mapping = {
        'rama_a': 'rama_a',
        'a': 'rama_a',
        '1': 'rama_a',
        'rama_b': 'rama_b',
        'b': 'rama_b',
        '2': 'rama_b',
    }
    return mapping.get(branch_normalized, 'rama_a')


def custom_depressurize_ramp(start_ma: float, elapsed_time_s: float, ramp_duration_s: float = 5.0) -> float:
    """
    Rampa personalizada para despresurización desde posición actual: start_ma → 4mA.
    
    Args:
        start_ma: Posición inicial de válvula (mA)
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos, default: 5s)
    
    Returns:
        Comando de válvula en mA
    
    Equivalente a main_simple.py líneas 493-510
    """
    if elapsed_time_s >= ramp_duration_s:
        return 4.0  # Completamente abierta
    
    # Rampa lineal: start_ma → 4.0 mA
    progress = elapsed_time_s / ramp_duration_s
    return start_ma - (start_ma - 4.0) * progress

