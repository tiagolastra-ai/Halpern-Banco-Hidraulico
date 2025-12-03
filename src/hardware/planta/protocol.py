"""
Protocolo I2C - Planta Hardware (Arduino)
==========================================

Definiciones del protocolo de comunicación I2C entre Raspberry Pi y Arduino Uno.
El Arduino actúa como esclavo I2C y simula la planta real.

El protocolo trabaja con tensiones digitales (0-2.5V) que representan:
- Para válvula proporcional: Tensión que simula salida MCP4725 → Convertidor V→A → Corriente 4-20mA
- Para transmisores: Tensión que simula salida convertidor A→V (que recibió 4-20mA de transmisores)
"""

# Dirección I2C del Arduino
I2C_ARDUINO_ADDRESS = 0x08

# Velocidad I2C (100kHz estándar)
I2C_SPEED_HZ = 100000

# Timeout de comunicación (ms)
I2C_TIMEOUT_MS = 100

# ============================================================================
# REGISTROS I2C
# ============================================================================

# Registros de lectura (sensores) - ahora contienen tensiones (0-2.5V)
REG_V_COLECTOR = 0x00      # Tensión colector (float, 4 bytes) - representa salida convertidor A→V
REG_V_RAMA_A = 0x04        # Tensión rama A (float, 4 bytes) - representa salida convertidor A→V
REG_V_RAMA_B = 0x08        # Tensión rama B (float, 4 bytes) - representa salida convertidor A→V
REG_TEMPERATURA = 0x0C     # Temperatura (float, 4 bytes) - enviada directamente
REG_ERROR_STATUS = 0x18    # Estado de error (uint8, 1 byte)

# Registros de escritura (comandos)
REG_VALVE_PROP_VOLTAGE = 0x10  # Tensión válvula proporcional (float, 4 bytes) - 0-2.5V
REG_SYNC = 0x17                # Comando de sincronización (uint8)

# Nota: Motor y válvulas ON/OFF ahora se controlan por GPIO, no por I2C

# ============================================================================
# CONSTANTES DE CONVERSIÓN
# ============================================================================

# Rangos de tensión
VOLTAGE_MIN_V = 0.0
VOLTAGE_MAX_V = 2.5

# Rangos de corriente (4-20mA estándar)
CURRENT_MIN_MA = 4.0
CURRENT_MAX_MA = 20.0

# Rangos de presión
PRESSURE_MIN_BAR = 0.0
PRESSURE_MAX_BAR = 100.0

# Rangos de temperatura
TEMP_MIN_C = 0.0
TEMP_MAX_C = 100.0

# Parámetros de simulación física (deben coincidir con Arduino)
SIM_PRESSURE_RATE = 15.0       # bar/s (tasa de cambio de presión)
SIM_TRANSFER_RATE = 10.0       # bar/s (tasa de transferencia colector→rama)
SIM_TEMP_RATE = 0.5            # °C/s (tasa de cambio de temperatura)
SIM_AMBIENT_TEMP = 25.0        # °C (temperatura ambiente)
MOTOR_STARTUP_DELAY_S = 3.0    # s (delay de arranque del motor)

# ============================================================================
# FUNCIONES HELPER - Conversión de datos
# ============================================================================

def float_to_bytes(value: float) -> bytes:
    """Convierte un float a 4 bytes (little-endian)."""
    import struct
    return struct.pack('<f', value)


def bytes_to_float(data: bytes) -> float:
    """Convierte 4 bytes (little-endian) a float."""
    import struct
    if len(data) < 4:
        raise ValueError(f"Se requieren 4 bytes, se recibieron {len(data)}")
    return struct.unpack('<f', data[:4])[0]


# ============================================================================
# FUNCIONES HELPER - Conversión tensión ↔ presión
# ============================================================================

def voltage_to_current_ma(voltage: float) -> float:
    """
    Convierte tensión (0-2.5V) → corriente simulada (4-20mA).
    
    Simula la conversión inversa del convertidor A→V:
    - En el circuito real: Transmisor genera 4-20mA → Convertidor A→V → Tensión 0-2.5V
    - Aquí: Tensión recibida → Corriente que habría generado el transmisor
    
    Args:
        voltage: Tensión en voltios (0-2.5V)
    
    Returns:
        Corriente en mA (4-20mA)
    """
    voltage = max(VOLTAGE_MIN_V, min(VOLTAGE_MAX_V, voltage))
    # Conversión lineal: 0V → 4mA, 2.5V → 20mA
    current_ma = (voltage / VOLTAGE_MAX_V) * (CURRENT_MAX_MA - CURRENT_MIN_MA) + CURRENT_MIN_MA
    return max(CURRENT_MIN_MA, min(CURRENT_MAX_MA, current_ma))


def current_ma_to_voltage(current_ma: float) -> float:
    """
    Convierte corriente (4-20mA) → tensión (0-2.5V).
    
    Simula la conversión del convertidor A→V:
    - En el circuito real: Transmisor genera 4-20mA → Convertidor A→V → Tensión 0-2.5V
    - Aquí: Corriente → Tensión que generaría el convertidor
    
    Args:
        current_ma: Corriente en mA (4-20mA)
    
    Returns:
        Tensión en voltios (0-2.5V)
    """
    current_ma = max(CURRENT_MIN_MA, min(CURRENT_MAX_MA, current_ma))
    # Conversión lineal: 4mA → 0V, 20mA → 2.5V
    voltage = ((current_ma - CURRENT_MIN_MA) / (CURRENT_MAX_MA - CURRENT_MIN_MA)) * VOLTAGE_MAX_V
    return max(VOLTAGE_MIN_V, min(VOLTAGE_MAX_V, voltage))


def voltage_to_pressure(voltage: float) -> float:
    """
    Convierte tensión (0-2.5V) → presión (bar).
    
    Simula la cadena completa:
    1. Tensión recibida (salida convertidor A→V)
    2. → Corriente 4-20mA que habría generado el transmisor
    3. → Presión que corresponde a esa corriente
    
    Args:
        voltage: Tensión en voltios (0-2.5V) - representa salida convertidor A→V
    
    Returns:
        Presión en bar (0-100 bar)
    """
    voltage = max(VOLTAGE_MIN_V, min(VOLTAGE_MAX_V, voltage))
    # Convertir tensión → corriente
    current_ma = voltage_to_current_ma(voltage)
    # Convertir corriente → presión (lineal: 4mA = 0 bar, 20mA = 100 bar)
    pressure = ((current_ma - CURRENT_MIN_MA) / (CURRENT_MAX_MA - CURRENT_MIN_MA)) * PRESSURE_MAX_BAR
    return max(PRESSURE_MIN_BAR, min(PRESSURE_MAX_BAR, pressure))


def pressure_to_voltage(pressure: float) -> float:
    """
    Convierte presión (bar) → tensión (0-2.5V).
    
    Simula la cadena completa:
    1. Presión → Corriente 4-20mA que generaría el transmisor
    2. → Tensión que generaría el convertidor A→V
    
    Args:
        pressure: Presión en bar (0-100 bar)
    
    Returns:
        Tensión en voltios (0-2.5V) - representa salida convertidor A→V
    """
    pressure = max(PRESSURE_MIN_BAR, min(PRESSURE_MAX_BAR, pressure))
    # Convertir presión → corriente (lineal: 0 bar = 4mA, 100 bar = 20mA)
    current_ma = (pressure / PRESSURE_MAX_BAR) * (CURRENT_MAX_MA - CURRENT_MIN_MA) + CURRENT_MIN_MA
    # Convertir corriente → tensión
    voltage = current_ma_to_voltage(current_ma)
    return max(VOLTAGE_MIN_V, min(VOLTAGE_MAX_V, voltage))


# ============================================================================
# FUNCIONES HELPER - Validación
# ============================================================================

def validate_voltage(value: float) -> float:
    """Valida y ajusta tensión al rango válido."""
    return max(VOLTAGE_MIN_V, min(VOLTAGE_MAX_V, value))


def validate_pressure(value: float) -> float:
    """Valida y ajusta presión al rango válido."""
    return max(PRESSURE_MIN_BAR, min(PRESSURE_MAX_BAR, value))


def validate_temperature(value: float) -> float:
    """Valida y ajusta temperatura al rango válido."""
    return max(TEMP_MIN_C, min(TEMP_MAX_C, value))


def validate_current_ma(value: float) -> float:
    """Valida y ajusta corriente al rango válido."""
    return max(CURRENT_MIN_MA, min(CURRENT_MAX_MA, value))












