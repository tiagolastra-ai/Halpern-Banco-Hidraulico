"""
Utilidades de Rampa para Control de Válvulas
============================================

Funciones generales para el cálculo de rampas lineales de válvulas proporcionales.
Permite implementar rampas consistentes en todo el sistema.

Autor: Sistema de Control Banco Halpern
Versión: 1.0
Fecha: Octubre 2024
"""

from typing import Tuple
import logging

logger = logging.getLogger(__name__)

# Límites de válvula proporcional
VALVE_PROP_MIN_MA = 4.0   # 100% abierta (despresuriza, seguro)
VALVE_PROP_MAX_MA = 20.0  # 100% cerrada (máxima presión)


def calculate_ramp_valve(
    start_ma: float,
    end_ma: float, 
    ramp_duration_s: float,
    elapsed_time_s: float
) -> float:
    """
    Calcula el comando de válvula para una rampa lineal.
    
    Args:
        start_ma: Posición inicial de válvula (mA)
        end_ma: Posición final de válvula (mA)  
        ramp_duration_s: Duración total de rampa (segundos)
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
    
    Returns:
        Comando de válvula en mA (clamped entre 4.0-20.0)
        
    Examples:
        # Presurización: 4mA → 20mA en 90s
        valve_ma = calculate_ramp_valve(4.0, 20.0, 90.0, 45.0)  # → 12.0mA
        
        # Despresurización: 20mA → 4mA en 30s  
        valve_ma = calculate_ramp_valve(20.0, 4.0, 30.0, 15.0)  # → 12.0mA
    """
    if elapsed_time_s >= ramp_duration_s:
        return end_ma
    
    # Rampa lineal: start + (end - start) * progress
    progress = elapsed_time_s / ramp_duration_s
    valve_ma = start_ma + (end_ma - start_ma) * progress
    
    # Clamp entre límites válidos
    valve_ma = max(VALVE_PROP_MIN_MA, min(valve_ma, VALVE_PROP_MAX_MA))
    
    return valve_ma


def calculate_ramp_rate(start_ma: float, end_ma: float, ramp_duration_s: float) -> float:
    """
    Calcula la velocidad de rampa en mA/s.
    
    Args:
        start_ma: Posición inicial de válvula (mA)
        end_ma: Posición final de válvula (mA)
        ramp_duration_s: Duración total de rampa (segundos)
    
    Returns:
        Velocidad de rampa en mA/s
    """
    return (end_ma - start_ma) / ramp_duration_s


def is_ramp_complete(elapsed_time_s: float, ramp_duration_s: float) -> bool:
    """
    Verifica si la rampa ha completado su duración.
    
    Args:
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos)
    
    Returns:
        True si la rampa está completa
    """
    return elapsed_time_s >= ramp_duration_s


def get_ramp_progress(elapsed_time_s: float, ramp_duration_s: float) -> float:
    """
    Obtiene el progreso de la rampa como porcentaje (0.0 a 1.0).
    
    Args:
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos)
    
    Returns:
        Progreso de la rampa (0.0 = inicio, 1.0 = completo)
    """
    return min(1.0, elapsed_time_s / ramp_duration_s)


def calculate_ramp_valve_with_limits(
    start_ma: float,
    end_ma: float, 
    ramp_duration_s: float,
    elapsed_time_s: float,
    min_ma: float = VALVE_PROP_MIN_MA,
    max_ma: float = VALVE_PROP_MAX_MA
) -> Tuple[float, bool]:
    """
    Calcula el comando de válvula con límites personalizados.
    
    Args:
        start_ma: Posición inicial de válvula (mA)
        end_ma: Posición final de válvula (mA)  
        ramp_duration_s: Duración total de rampa (segundos)
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        min_ma: Límite mínimo de válvula (mA)
        max_ma: Límite máximo de válvula (mA)
    
    Returns:
        Tupla (comando_válvula_mA, rampa_completa)
    """
    if elapsed_time_s >= ramp_duration_s:
        return end_ma, True
    
    # Rampa lineal
    progress = elapsed_time_s / ramp_duration_s
    valve_ma = start_ma + (end_ma - start_ma) * progress
    
    # Clamp entre límites personalizados
    valve_ma = max(min_ma, min(valve_ma, max_ma))
    
    return valve_ma, False


# ============================================================================
# FUNCIONES DE CONVENIENCIA PARA CASOS COMUNES
# ============================================================================

def presurize_ramp(elapsed_time_s: float, ramp_duration_s: float = 90.0) -> float:
    """
    Rampa de presurización: 4mA → 20mA (cerrar válvula gradualmente).
    
    Args:
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos, default: 90s)
    
    Returns:
        Comando de válvula en mA
    """
    return calculate_ramp_valve(4.0, 20.0, ramp_duration_s, elapsed_time_s)


def depressurize_ramp(elapsed_time_s: float, ramp_duration_s: float = 5.0) -> float:
    """
    Rampa de despresurización: 20mA → 4mA (abrir válvula gradualmente).
    
    Args:
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos, default: 5s)
    
    Returns:
        Comando de válvula en mA
    """
    return calculate_ramp_valve(20.0, 4.0, ramp_duration_s, elapsed_time_s)


def custom_depressurize_ramp(
    start_ma: float, 
    elapsed_time_s: float, 
    ramp_duration_s: float = 5.0
) -> float:
    """
    Rampa de despresurización desde posición actual: start_ma → 4mA.
    
    Args:
        start_ma: Posición inicial de válvula (mA)
        elapsed_time_s: Tiempo transcurrido desde inicio (segundos)
        ramp_duration_s: Duración total de rampa (segundos, default: 5s)
    
    Returns:
        Comando de válvula en mA
    """
    return calculate_ramp_valve(start_ma, 4.0, ramp_duration_s, elapsed_time_s)


# ============================================================================
# EJEMPLO DE USO
# ============================================================================

if __name__ == '__main__':
    print("=" * 70)
    print("FUNCIONES DE RAMPA - BANCO DE PRUEBAS HIDRÁULICO")
    print("=" * 70)
    
    # Ejemplo 1: Presurización
    print("\n📈 Presurización (4mA → 20mA en 90s):")
    for t in [0, 30, 60, 90, 120]:
        valve = presurize_ramp(t, 90.0)
        percent = 100.0 - ((valve - 4.0) / 16.0) * 100.0
        print(f"  t={t:3d}s: valve={valve:5.1f}mA ({percent:4.0f}% abierta)")
    
    # Ejemplo 2: Despresurización
    print("\n📉 Despresurización (20mA → 4mA en 5s):")
    for t in [0, 1, 2, 3, 4, 5, 6]:
        valve = depressurize_ramp(t, 5.0)
        percent = 100.0 - ((valve - 4.0) / 16.0) * 100.0
        print(f"  t={t:3d}s: valve={valve:5.1f}mA ({percent:4.0f}% abierta)")
    
    # Ejemplo 3: Despresurización desde posición actual
    print("\n📉 Despresurización desde 15mA (15mA → 4mA en 5s):")
    for t in [0, 1, 2, 3, 4, 5, 6]:
        valve = custom_depressurize_ramp(15.0, t, 5.0)
        percent = 100.0 - ((valve - 4.0) / 16.0) * 100.0
        print(f"  t={t:3d}s: valve={valve:5.1f}mA ({percent:4.0f}% abierta)")
    
    print("\n" + "=" * 70)
