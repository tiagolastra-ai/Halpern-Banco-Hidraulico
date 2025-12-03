"""
Protocolo I2C - Arduino Digital Twin
=====================================

Definiciones del protocolo de comunicación I2C entre Raspberry Pi y Arduino Uno.

El Arduino actúa como esclavo I2C con dirección 0x08.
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

# Registros de lectura (sensores)
REG_P_COLECTOR = 0x00      # Presión colector (float, 4 bytes)
REG_P_RAMA_A = 0x04        # Presión rama A (float, 4 bytes)
REG_P_RAMA_B = 0x08        # Presión rama B (float, 4 bytes)
REG_TEMPERATURA = 0x0C     # Temperatura (float, 4 bytes)
REG_ERROR_STATUS = 0x18    # Estado de error (uint8, 1 byte)

# Registros de escritura (comandos)
REG_VALVE_PROP_MA = 0x10   # Comando válvula proporcional (float, 4 bytes)
REG_MOTOR_STATE = 0x14     # Estado motor (uint8: 0=OFF, 1=ON)
REG_VALVE_RAMA_A = 0x15    # Estado válvula rama A (uint8: 0=cerrada, 1=abierta)
REG_VALVE_RAMA_B = 0x16    # Estado válvula rama B (uint8: 0=cerrada, 1=abierta)
REG_SYNC = 0x17            # Comando de sincronización (uint8)

# ============================================================================
# CONSTANTES FÍSICAS (deben coincidir con Arduino)
# ============================================================================

# Parámetros de simulación física
SIM_PRESSURE_RATE = 15.0       # bar/s (tasa de cambio de presión)
SIM_TRANSFER_RATE = 10.0       # bar/s (tasa de transferencia colector→rama)
SIM_TEMP_RATE = 0.5            # °C/s (tasa de cambio de temperatura)
SIM_AMBIENT_TEMP = 25.0        # °C (temperatura ambiente)
MOTOR_STARTUP_DELAY_S = 3.0    # s (delay de arranque del motor)

# Rangos válidos
PRESSURE_MIN_BAR = 0.0
PRESSURE_MAX_BAR = 100.0
TEMP_MIN_C = 0.0
TEMP_MAX_C = 100.0
VALVE_MIN_MA = 4.0
VALVE_MAX_MA = 20.0

# ============================================================================
# FUNCIONES HELPER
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


def validate_pressure(value: float) -> float:
    """Valida y ajusta presión al rango válido."""
    return max(PRESSURE_MIN_BAR, min(PRESSURE_MAX_BAR, value))


def validate_temperature(value: float) -> float:
    """Valida y ajusta temperatura al rango válido."""
    return max(TEMP_MIN_C, min(TEMP_MAX_C, value))


def validate_valve_ma(value: float) -> float:
    """Valida y ajusta corriente de válvula al rango válido."""
    return max(VALVE_MIN_MA, min(VALVE_MAX_MA, value))

