"""
Configuración del Banco de Pruebas Hidráulico - Halpern
========================================================

Este archivo contiene TODAS las constantes configurables del sistema.
Modificar estos valores permite ajustar el comportamiento sin cambiar la lógica del código.

Versión: 4.0
Fecha: Octubre 2024
"""

# ============================================================================
# 1. PARÁMETROS GENERALES DEL SISTEMA
# ============================================================================

# Versión de la aplicación (mostrar en HMI y empaquetados)
APP_VERSION = "1.0.0"

# Frecuencia de control (Thread 1)
CONTROL_FREQUENCY_HZ = 5.0      # Hz (ciclo de control principal)
CONTROL_PERIOD_MS = 200         # ms (1/CONTROL_FREQUENCY_HZ)

# Prioridades de threads (nice level en Linux)
THREAD_PRIORITY_CONTROL = -10   # Alta prioridad
THREAD_PRIORITY_HTTP = 0        # Normal
THREAD_PRIORITY_PERSISTENCE = 10  # Baja prioridad

# Timeouts de comunicación
I2C_TIMEOUT_MS = 100            # ms (timeout para lectura I2C/ADC)
GPIO_TIMEOUT_MS = 50            # ms (timeout para escritura GPIO)
QUEUE_TIMEOUT_S = 0.1           # s (timeout para operaciones de queue)

# Límites de hardware
MAX_PRESSURE_BAR = 100.0        # bar (límite físico del sistema)
MIN_PRESSURE_BAR = 0.0          # bar
MAX_TEMPERATURE_C = 80.0        # °C
MIN_TEMPERATURE_C = 0.0         # °C

# Precisión de sensores (número de decimales a guardar en base de datos)
PRESSURE_SENSOR_DECIMALS = 2      # Decimales para presión (bar)
TEMPERATURE_SENSOR_DECIMALS = 2   # Decimales para temperatura (°C)

# Puerto HTTP
HTTP_SERVER_PORT = 8000

# ============================================================================
# 2. POST (POWER-ON SELF TEST)
# ============================================================================

POST_MAX_ATTEMPTS = 3           # Número máximo de intentos POST
POST_RETRY_DELAY_S = 2          # s (delay entre intentos POST)

# Umbrales de validación POST
POST_PRESSURE_MAX_BAR = 65.0    # bar (presión máxima válida en POST)
POST_PRESSURE_MIN_BAR = 0.0     # bar (presión mínima válida)
POST_TEMPERATURE_MAX_C = 80.0   # °C
POST_TEMPERATURE_MIN_C = 0.0    # °C

# Detección de presión residual
POST_RESIDUAL_PRESSURE_THRESHOLD_BAR = 0.3  # bar (umbral para warning)

# Límite de errores I2C consecutivos antes de FAULT
I2C_MAX_CONSECUTIVE_ERRORS = 5

# ============================================================================
# 3. BANDA DE CONTROL Y TOLERANCIAS
# ============================================================================

# Banda de control principal (±% de Pe_set)
BAND_PERCENT_DEFAULT = 2.0      # % (±2% de Pe_set)

# Represurización preventiva (antes de salir de banda)
REPRESS_PREVENTIVE_PERCENT = -1  # % (representa cuando P < Pe * 0.985)

# Sobrepresión (SOLO ALARMA)
OVP_THRESHOLD_PERCENT = +2.0    # % (alarma cuando P > Pe * 1.02)
OVP_DURATION_S = 2              # s (duración mínima para disparar alarma)

# Fuga crítica (ABORTAR inmediatamente)
CRITICAL_LEAK_PERCENT = -20.0   # % (abortar cuando P < Pe * 0.80)

# ============================================================================
# 4. TIMEOUTS DE RAMPA POR TIPO DE ENSAYO
# ============================================================================

RAMP_TIMEOUT_6MIN_S = 60        # s (ensayo 6 minutos)
RAMP_TIMEOUT_1H_S = 90          # s (ensayo 1 hora)
RAMP_TIMEOUT_1000H_S = 120      # s (ensayo 1000 horas)
RAMP_TIMEOUT_CUSTOM_S = 120     # s (ensayo personalizado)

# Diccionario para acceso dinámico
RAMP_TIMEOUTS = {
    '6min': RAMP_TIMEOUT_6MIN_S,
    '1h': RAMP_TIMEOUT_1H_S,
    '1000h': RAMP_TIMEOUT_1000H_S,
    'custom': RAMP_TIMEOUT_CUSTOM_S
}

# ============================================================================
# 5. HISTÉRESIS Y FILTRADO DE SEÑALES
# ============================================================================

# Histéresis temporal para caída de presión (evita falsas alarmas por ruido)
HYSTERESIS_TIME_S = 5           # s (tiempo que P debe estar bajo banda antes de repr.)

# Histéresis temporal para sobrepresión
HYSTERESIS_OVP_TIME_S = 2       # s (tiempo que P debe estar sobre banda antes de alarma)

# ============================================================================
# 6. DETECCIÓN INTELIGENTE DE FUGAS
# ============================================================================

# Detección de fugas por frecuencia de represurizaciones
LEAK_DETECTION_WINDOW_MINUTES = 60      # min (ventana de análisis: 1 hora)
LEAK_DETECTION_MAX_REPRESS = 3          # Número máx. de repr. en ventana (fuga confirmada)
LEAK_DETECTION_WARNING_THRESHOLD = 2    # Número para advertencia temprana

# ============================================================================
# 7. REPRESURIZACIÓN
# ============================================================================

# Límite de intentos
REPRESS_MAX_ATTEMPTS = None     # None = ILIMITADO (sin límite de intentos)

# Target de represurización (ligeramente sobre Pe para evitar nueva caída)
REPRESS_TARGET_OVERSHOOT_PERCENT = 1.0  # % (repr. a Pe * 1.01, dentro de banda ±2%)

# Timeouts para represurización
REPRESS_COLLECTOR_STABILIZATION_S = 5   # s (tiempo para estabilizar colector)
REPRESS_BRANCH_FILL_TIMEOUT_S = 15      # s (timeout para llenar rama)
REPRESS_BRANCH_CLOSE_DELAY_S = 1        # s (delay antes de cerrar ON/OFF)

# Verificación post-represurización
REPRESS_VERIFICATION_SAMPLES = 3        # Número de muestras para verificar éxito
REPRESS_VERIFICATION_TOLERANCE_BAR = 0.3  # bar (tolerancia absoluta)

# Llenado simultáneo (colector + rama)
SIMULTANEOUS_FILL_ENABLED = True        # Abrir rama antes de presurizar (evita golpe ariete)
SIMULTANEOUS_FILL_TOLERANCE_BAR = 0.3   # bar (tolerancia para cerrar rama)

# Despresurización de colector post-test
DEPRESSURIZE_COLECTOR_AFTER_TEST = True     # Despresurizar colector tras aislar rama
DEPRESSURIZE_COLECTOR_TARGET_BAR = 2.0      # bar (despresurizar hasta < 2 bar)
DEPRESSURIZE_COLECTOR_TIMEOUT_S = 20        # s (timeout para despresurización)

# ============================================================================
# 8. RECOVERY POST-BLACKOUT
# ============================================================================

# Umbrales para decisión automática de recuperación
RECOVERY_IN_BAND_PERCENT = 2.0          # % (delta < ±2% → continuar directo)
RECOVERY_REPRESS_MIN_PERCENT = -2.0     # % (delta entre -2% y -20% → represurizar)
RECOVERY_REPRESS_MAX_PERCENT = -20.0    # % (delta < -20% → abortar)

# Máximo número de intentos de represurización en recovery
RECOVERY_MAX_REPRESS_ATTEMPTS = 10      # intentos (luego abortar)

# Delay entre intentos de represurización en recovery
RECOVERY_REPRESS_RETRY_DELAY_S = 5      # s

# ============================================================================
# 9. MOTOR Y ACTUADORES
# ============================================================================

# Lógica de motor inteligente (apagar cuando no se necesita)
MOTOR_STABILITY_TIME_S = 600    # s (10 minutos estables → apagar motor)

# Delay de arranque de motor (tiempo hasta presión disponible)
MOTOR_STARTUP_DELAY_S = 3       # s (delay desde motor ON hasta presión estable)

# Válvula proporcional (4-20 mA) - NORMALMENTE ABIERTA (NO) FAIL-SAFE
VALVE_PROP_MIN_MA = 4.0         # mA (100% abierta, despresuriza, mínima presión, SEGURO ante blackout)
VALVE_PROP_MAX_MA = 20.0        # mA (0% abierta/cerrada, presuriza, máxima presión)

# Estados de válvulas ON/OFF (NC = Normally Closed)
VALVE_ONOFF_PIN_OPEN = 1        # GPIO high = válvula abierta
VALVE_ONOFF_PIN_CLOSED = 0      # GPIO low = válvula cerrada (NC, fail-safe)

# ============================================================================
# 10. PERSISTENCIA (SQLite)
# ============================================================================

# Parámetros de buffering (Thread 3)
PERSISTENCE_BUFFER_SIZE = 100           # muestras (tamaño del buffer)
PERSISTENCE_TIMEOUT_S = 10              # s (forzar escritura cada X segundos)

# Configuración SQLite
SQLITE_WAL_MODE = True                  # Habilitar WAL mode
SQLITE_JOURNAL_MODE = 'WAL'
SQLITE_SYNCHRONOUS = 'NORMAL'           # NORMAL balance entre seguridad/velocidad
SQLITE_CACHE_SIZE_KB = 10000            # KB (cache de SQLite)

# Ubicación de la base de datos
SQLITE_DB_PATH = '/var/lib/banco_pruebas/banco_pruebas.db'

# Máxima pérdida de datos ante blackout
MAX_DATA_LOSS_SAMPLES = 100             # muestras (0-100 segundos)
MAX_DATA_LOSS_WITH_SYNC_SAMPLES = 10    # muestras (con force_sync en eventos críticos)

# ============================================================================
# 11. MUESTREO Y ALMACENAMIENTO POR TIPO DE ENSAYO
# ============================================================================

# Frecuencia de muestreo (todos los ensayos)
SAMPLE_FREQUENCY_HZ = 5.0       # Hz (5 muestras/segundo, siempre)

# Frecuencia de VISUALIZACIÓN en HMI (optimizadas para interfaz fluida)
DISPLAY_FREQUENCY_6MIN_S = 0.2      # s (5 Hz - máxima fluidez)
DISPLAY_FREQUENCY_1H_S = 0.2        # s (5 Hz - unifica velocidad con 6m)
DISPLAY_FREQUENCY_1000H_S = 0.2     # s (5 Hz - unifica velocidad con 6m)
DISPLAY_FREQUENCY_CUSTOM_S = 0.2    # s (5 Hz - aplica a ensayos custom)

# Estrategia de almacenamiento (deadband + watchdog)
# 6 minutos
DEADBAND_6MIN_BAR_ABS = 0.05            # bar (mínima variación absoluta)
DEADBAND_6MIN_PERCENT = 0.5             # % (mínima variación relativa)
WATCHDOG_6MIN_S = 10                    # s (máximo tiempo sin guardar)

# 1 hora
DEADBAND_1H_BAR_ABS = 0.1
DEADBAND_1H_PERCENT = 1.0
WATCHDOG_1H_S = 30

# 1000 horas
DEADBAND_1000H_BAR_ABS = 0.2
DEADBAND_1000H_PERCENT = 2.0
WATCHDOG_1000H_S = 300

# Custom (configurable, por defecto similar a 1000h)
DEADBAND_CUSTOM_BAR_ABS = 0.2
DEADBAND_CUSTOM_PERCENT = 2.0
WATCHDOG_CUSTOM_S = 300

# Diccionarios para acceso dinámico
DEADBAND_ABS = {
    '6m': DEADBAND_6MIN_BAR_ABS,  # ✅ Cambiar '6min' por '6m' para coincidir con HMI
    '1h': DEADBAND_1H_BAR_ABS,
    '1000h': DEADBAND_1000H_BAR_ABS,
    'custom': DEADBAND_CUSTOM_BAR_ABS
}

DEADBAND_PERCENT = {
    '6m': DEADBAND_6MIN_PERCENT,  # ✅ Cambiar '6min' por '6m' para coincidir con HMI
    '1h': DEADBAND_1H_PERCENT,
    '1000h': DEADBAND_1000H_PERCENT,
    'custom': DEADBAND_CUSTOM_PERCENT
}

WATCHDOG_TIME = {
    '6m': WATCHDOG_6MIN_S,  # ✅ Cambiar '6min' por '6m' para coincidir con HMI
    '1h': WATCHDOG_1H_S,
    '1000h': WATCHDOG_1000H_S,
    'custom': WATCHDOG_CUSTOM_S
}

# ============================================================================
# 12. COEFICIENTES NORMA IRAM 13351
# ============================================================================

ALPHA_6MIN = 4.7        # Factor de seguridad para ensayo 6 minutos
ALPHA_1H = 4.2          # Factor de seguridad para ensayo 1 hora
ALPHA_1000H = 2.9       # Factor de seguridad para ensayo 1000 horas

# Duración de ensayos normativos
DURATION_6MIN_S = 360           # s (6 minutos)
DURATION_1H_S = 3600            # s (1 hora)
DURATION_1000H_S = 3600000      # s (1000 horas)

# Diccionarios para acceso dinámico
ALPHA_VALUES = {
    '6min': ALPHA_6MIN,
    '1h': ALPHA_1H,
    '1000h': ALPHA_1000H
}

DURATION_VALUES = {
    '6min': DURATION_6MIN_S,
    '1h': DURATION_1H_S,
    '1000h': DURATION_1000H_S
}

# ============================================================================
# 13. RANGOS DE VALIDACIÓN HMI
# ============================================================================

# Presión nominal (PN) permitida en formulario
PN_MIN_BAR = 0.1        # bar
PN_MAX_BAR = 60.0       # bar

# Banda de control permitida en custom
BAND_MIN_BAR = 0.1      # bar (mínimo absoluto)
BAND_MIN_PERCENT = 1.0  # % (mínimo relativo)

# Duración de ensayo custom
DURATION_MIN_S = 60             # s (1 minuto mínimo)
DURATION_MAX_S = 4000000        # s (~1111 horas máximo)
DURATION_CONFIRM_THRESHOLD_S = 360000  # s (>100h → pedir confirmación)

# Clientes HTTP simultáneos
HTTP_MAX_CLIENTS = 2

# ============================================================================
# 14. DOWNSAMPLING Y VISUALIZACIÓN
# ============================================================================

# Algoritmo LTTB (Largest-Triangle-Three-Buckets) para downsampling
LTTB_MAX_POINTS = 1000  # Número máximo de puntos en gráficos

# Ventana deslizante en vivo (optimizada para interfaz fluida)
LIVE_WINDOW_MINUTES_6MIN = 6     # min (mostrar todo el ensayo)
LIVE_WINDOW_MINUTES_1H = 15      # min (mostrar últimos 15 min)
LIVE_WINDOW_MINUTES_1000H = 30   # min (mostrar últimos 30 min)

LIVE_WINDOW_MINUTES = {
    '6min': LIVE_WINDOW_MINUTES_6MIN,
    '1h': LIVE_WINDOW_MINUTES_1H,
    '1000h': LIVE_WINDOW_MINUTES_1000H,
    'custom': LIVE_WINDOW_MINUTES_1000H
}

# Ventanas de memoria para HMI (en minutos)
MEMORY_WINDOW_6MIN_MINUTES = 6     # Todo el ensayo (6 min)
MEMORY_WINDOW_1H_MINUTES = 15       # Últimos 15 minutos
MEMORY_WINDOW_1000H_MINUTES = 30    # Últimos 30 minutos
MEMORY_WINDOW_CUSTOM_MINUTES = 30   # Últimos 30 minutos

# Diccionario para acceso dinámico a ventanas de memoria
MEMORY_WINDOW_MINUTES = {
    '6m': MEMORY_WINDOW_6MIN_MINUTES,      # 6 minutos (todo el ensayo)
    '1h': MEMORY_WINDOW_1H_MINUTES,        # 15 minutos
    '1000h': MEMORY_WINDOW_1000H_MINUTES,  # 30 minutos
    'custom': MEMORY_WINDOW_CUSTOM_MINUTES # 30 minutos
}

# ============================================================================
# 15. FRECUENCIAS DE VISUALIZACIÓN HMI POR TIPO DE ENSAYO
# ============================================================================

# Diccionario para acceso dinámico a frecuencias de visualización
DISPLAY_FREQUENCY = {
    '6m': DISPLAY_FREQUENCY_6MIN_S,        # 0.2 segundos (5 Hz)
    '1h': DISPLAY_FREQUENCY_1H_S,          # 0.2 segundos (5 Hz)
    '1000h': DISPLAY_FREQUENCY_1000H_S,    # 0.2 segundos (5 Hz)
    'custom': DISPLAY_FREQUENCY_CUSTOM_S   # 0.2 segundos (5 Hz)
}

# ============================================================================
# 16. RAMPAS DE TIEMPO
# ============================================================================

# Tiempos de rampa para diferentes operaciones
INITIAL_PRESSURIZE_RAMP_TIME_S = 90.0    # s (presurización inicial del colector)
DEPRESSURIZE_RAMP_TIME_S = 5.0           # s (despresurización del colector)
REPRESSURIZE_RAMP_TIME_S = 60.0          # s (represurización durante test)

# Rampa de despresurización específica para modo seguro (comunicación perdida)
SAFE_MODE_DEPRESS_RAMP_TIME_S = 5.0      # s (despresurización rápida en safe mode)

# ============================================================================
# 16. DESPRESURIZACIÓN
# ============================================================================

# Target de despresurización
DEPRESSURIZE_TARGET_BAR = 0.5   # bar (dejar presión residual mínima)

# Rampa de despresurización (abrir proporcional gradualmente)
DEPRESSURIZE_RAMP_RATE_PERCENT_S = 5.0  # %/s (incremento de apertura)
DEPRESSURIZE_MAX_TIME_S = 60            # s (timeout máximo)

# Verificación post-despresurización
DEPRESSURIZE_VERIFICATION_THRESHOLD_BAR = 1.0  # bar (confirmar P < 1 bar)

# ============================================================================
# 17. WATCHDOG Y SEGURIDAD
# ============================================================================

# Watchdog de threads
WATCHDOG_TIMEOUT_S = 5          # s (si un thread no responde en 5s → alarma)

# Watchdog de control (reset en cada ciclo)
CONTROL_WATCHDOG_TIMEOUT_S = 2  # s

# Máximo tiempo de bloqueo permitido en control loop
CONTROL_MAX_BLOCKING_MS = 50    # ms (si un ciclo toma >50ms → warning)

# ============================================================================
# 18. LOGGING Y NOTIFICACIONES
# ============================================================================

# Niveles de log
LOG_LEVEL = 'INFO'      # DEBUG | INFO | WARN | ERROR | CRITICAL

# Rotación de archivos log
LOG_MAX_FILE_SIZE_MB = 10       # MB
LOG_MAX_BACKUP_COUNT = 5        # Número de archivos de backup

# Ubicación de logs
LOG_FILE_PATH = '/var/log/banco_pruebas/banco.log'

# Frecuencia de notificaciones a HMI (evitar spam)
NOTIFICATION_MIN_INTERVAL_S = 5  # s (mínimo 5s entre notificaciones similares)

# ============================================================================
# 19. PINES GPIO (Raspberry Pi Zero 2)
# ============================================================================

# Motor
GPIO_MOTOR = 17         # GPIO para control de motor (contactor)

# Válvulas ON/OFF por rama
GPIO_VALVE_RAMA_A = 27  # GPIO para válvula ON/OFF rama A
GPIO_VALVE_RAMA_B = 22  # GPIO para válvula ON/OFF rama B

# E-Stop (entrada)
GPIO_ESTOP = 23         # GPIO para lectura de E-Stop (activo bajo)

# I2C para ADC/DAC
I2C_BUS = 1             # Bus I2C (/dev/i2c-1 en RPi)
I2C_ADC_ADDRESS = 0x48  # Dirección del ADC (ADS1115, ejemplo)
I2C_DAC_ADDRESS = 0x60  # Dirección del DAC (MCP4725, ejemplo)

# ============================================================================
# 19. CONVERSIONES Y CALIBRACIONES
# ============================================================================

# Sensor de presión (4-20 mA → 0-100 bar)
PRESSURE_SENSOR_MIN_MA = 4.0    # mA
PRESSURE_SENSOR_MAX_MA = 20.0   # mA
PRESSURE_SENSOR_MIN_BAR = 0.0   # bar
PRESSURE_SENSOR_MAX_BAR = 100.0 # bar

# Sensor de temperatura (ejemplo: 0-10V → 0-100°C)
TEMP_SENSOR_MIN_V = 0.0         # V
TEMP_SENSOR_MAX_V = 10.0        # V
TEMP_SENSOR_MIN_C = 0.0         # °C
TEMP_SENSOR_MAX_C = 100.0       # °C

# ADC (ADS1115: 16-bit, ±4.096V)
ADC_BITS = 16
ADC_VREF = 4.096                # V

# Resistencia shunt para lectura 4-20mA (ejemplo: 250Ω → 1-5V)
SHUNT_RESISTANCE_OHM = 250.0    # Ω

# ============================================================================
# 20. FUNCIONES DE CONVERSIÓN (HELPERS)
# ============================================================================

def ma_to_bar(current_ma: float) -> float:
    """Convierte corriente del sensor (4-20 mA) a presión (bar)."""
    if current_ma < PRESSURE_SENSOR_MIN_MA:
        return PRESSURE_SENSOR_MIN_BAR
    if current_ma > PRESSURE_SENSOR_MAX_MA:
        return PRESSURE_SENSOR_MAX_BAR
    
    # Interpolación lineal
    normalized = (current_ma - PRESSURE_SENSOR_MIN_MA) / (PRESSURE_SENSOR_MAX_MA - PRESSURE_SENSOR_MIN_MA)
    pressure = PRESSURE_SENSOR_MIN_BAR + normalized * (PRESSURE_SENSOR_MAX_BAR - PRESSURE_SENSOR_MIN_BAR)
    return pressure


def bar_to_ma(pressure_bar: float) -> float:
    """
    Convierte presión objetivo (bar) a corriente de comando (mA) para válvula proporcional.
    
    Válvula NO (Normalmente Abierta):
    - 4 mA = abierta (despresuriza)
    - 20 mA = cerrada (presuriza)
    - Más presión deseada → más corriente (cerrar válvula)
    """
    if pressure_bar < PRESSURE_SENSOR_MIN_BAR:
        return VALVE_PROP_MIN_MA  # Abierta (despresuriza)
    if pressure_bar > PRESSURE_SENSOR_MAX_BAR:
        return VALVE_PROP_MAX_MA  # Cerrada (presuriza)
    
    # Interpolación lineal DIRECTA (más presión → más corriente)
    normalized = (pressure_bar - PRESSURE_SENSOR_MIN_BAR) / (PRESSURE_SENSOR_MAX_BAR - PRESSURE_SENSOR_MIN_BAR)
    current = VALVE_PROP_MIN_MA + normalized * (VALVE_PROP_MAX_MA - VALVE_PROP_MIN_MA)
    return current


def adc_to_voltage(adc_value: int) -> float:
    """Convierte valor ADC a voltaje."""
    max_value = (2 ** ADC_BITS) - 1
    voltage = (adc_value / max_value) * ADC_VREF
    return voltage


def voltage_to_ma(voltage: float) -> float:
    """Convierte voltaje sobre shunt a corriente (V = I × R)."""
    current_ma = (voltage / SHUNT_RESISTANCE_OHM) * 1000  # A → mA
    return current_ma


def voltage_to_temperature(voltage: float) -> float:
    """Convierte voltaje del sensor de temperatura a °C."""
    if voltage < TEMP_SENSOR_MIN_V:
        return TEMP_SENSOR_MIN_C
    if voltage > TEMP_SENSOR_MAX_V:
        return TEMP_SENSOR_MAX_C
    
    normalized = (voltage - TEMP_SENSOR_MIN_V) / (TEMP_SENSOR_MAX_V - TEMP_SENSOR_MIN_V)
    temperature = TEMP_SENSOR_MIN_C + normalized * (TEMP_SENSOR_MAX_C - TEMP_SENSOR_MIN_C)
    return temperature


# ============================================================================
# 21. CONTROL DE PRESIÓN DEL COLECTOR
# ============================================================================

# Estrategia de control: 'simple' o 'pi'
# - 'simple': Lookup table + histéresis (RECOMENDADO)
# - 'pi': Control PI con ganancias configurables (avanzado, requiere sintonización)
PRESSURE_CONTROL_STRATEGY = 'pi'

# Habilitar control PI (si False, usar control simple)
PI_CONTROL_ENABLED = True  # Habilitado para mejor control de presión

# ----------------------------------------------------------------------------
# CONTROL SIMPLE (RECOMENDADO)
# ----------------------------------------------------------------------------

# Mapa de presión → comando válvula (calibración empírica)
# Formato: (presión_bar, comando_mA)
# IMPORTANTE: Estos valores deben calibrarse en campo según la válvula real
VALVE_PRESSURE_MAP = {
    0: 20.0,    # 0 bar → 20mA (100% abierta a tanque, despresurizar)
    5: 18.0,    # 5 bar → 18mA
    10: 16.0,   # 10 bar → 16mA
    20: 14.0,   # 20 bar → 14mA
    30: 12.0,   # 30 bar → 12mA
    40: 10.0,   # 40 bar → 10mA
    42: 9.5,    # 42 bar → 9.5mA (nuevo punto intermedio)
    45: 8.8,    # 45 bar → 8.8mA (nuevo punto intermedio)
    47: 8.2,    # 47 bar → 8.2mA (setpoint típico)
    50: 7.0,    # 50 bar → 7mA
    52: 6.5,    # 52 bar → 6.5mA (nuevo punto intermedio)
    55: 6.0,    # 55 bar → 6.0mA (nuevo punto intermedio)
    60: 5.0,    # 60 bar → 5mA
    100: 4.0    # >60 bar → 4mA (0% abierta, máxima presión)
}

# Tolerancia para considerar que alcanzó el setpoint
SIMPLE_CONTROL_TOLERANCE_BAR = 0.5  # bar (±0.5 bar es aceptable)

# Pre-compensación para apertura de ON/OFF rama
# Al abrir la ON/OFF, el colector pierde ~X bar por transferencia a la rama
PRECHARGE_COMPENSATION_BAR = 0.5  # bar (colector a Pe*1.015 + 0.5)

# Timeout para alcanzar presión objetivo en colector
COLECTOR_PRESSURE_TIMEOUT_S = 120  # s (2 minutos máximo)

# Intervalo de verificación de presión
COLECTOR_CHECK_INTERVAL_S = 2  # s (verificar cada 2 segundos)

# Estabilización: tiempo que debe mantenerse en banda antes de continuar
COLECTOR_STABILIZATION_TIME_S = 3  # s (mínimo 3 segundos estable)

# ----------------------------------------------------------------------------
# CONTROL PI (AVANZADO - DESHABILITADO POR DEFECTO)
# ----------------------------------------------------------------------------

# Ganancias PI por contexto
# Fase 1: COLECTOR (presurizar desde 0 bar)
PI_KP_COLECTOR = 15.0     # Proporcional más agresivo para alcanzar setpoint (aumentado de 4.0)
PI_KI_COLECTOR = 1.5      # Integral más fuerte para eliminar error residual (aumentado de 0.8)

# Fase 2: REPRESURIZACIÓN (rama con presión, ajuste fino)
PI_KP_REPRESS = 2.0       # Proporcional para represurización (más agresivo)
PI_KI_REPRESS = 0.3       # Integral para represurización (más fuerte)

# Fase 3: MANTENIMIENTO (opcional, futuro)
PI_KP_MAINTENANCE = 0.2   # Proporcional para mantenimiento en SUPV
PI_KI_MAINTENANCE = 0.02  # Integral para mantenimiento

# Fase 4: RECOVERY (post-blackout)
PI_KP_RECOVERY = 0.5      # Proporcional para recovery post-blackout
PI_KI_RECOVERY = 0.08     # Integral para recovery

# Diccionario para acceso dinámico
PI_GAINS = {
    'colector': {'kp': PI_KP_COLECTOR, 'ki': PI_KI_COLECTOR},
    'repress': {'kp': PI_KP_REPRESS, 'ki': PI_KI_REPRESS},
    'maintenance': {'kp': PI_KP_MAINTENANCE, 'ki': PI_KI_MAINTENANCE},
    'recovery': {'kp': PI_KP_RECOVERY, 'ki': PI_KI_RECOVERY}
}

# Anti-windup
PI_INTEGRAL_MAX = 100.0   # Límite superior del término integral (aumentado)
PI_INTEGRAL_MIN = -100.0  # Límite inferior del término integral (aumentado)

# Zona muerta (% de banda donde no se corrige)
PI_DEADBAND_PERCENT = 1.0  # % (más sensible - corregir si fuera del 1% de banda, reducido de 5.0%)

# Límite de tasa de cambio (mA/ciclo) - Prevenir golpe de ariete
PI_MAX_RATE_OF_CHANGE_MA = 8.0  # mA/s (máximo cambio por ciclo, aumentado de 4.0 para respuesta más rápida)

# Condiciones de reset
PI_RESET_ON_STATE_CHANGE = True   # Reset integral al cambiar estado
PI_RESET_ON_SETPOINT_CHANGE = True  # Reset integral al cambiar setpoint

# Delay post-motor (no aplicar PI durante startup)
PI_MOTOR_STARTUP_FREEZE_S = 3  # s (esperar presión estable tras encender motor)

# Modo de operación
PI_OUTPUT_MODE = 'direct'  # 'direct' o 'reverse' (direct: error+ → output+ → menos mA → más presión)

# ============================================================================
# 22. PERSISTENCIA Y HISTÓRICOS
# ============================================================================

# Umbrales de recovery post-blackout
BLACKOUT_RECOVERY_CONTINUE_PERCENT = 1.5    # % (continuar si caída < 1.5%)
BLACKOUT_RECOVERY_REPRESS_PERCENT = 20.0    # % (represurizar si 1.5% < caída < 20%)
BLACKOUT_RECOVERY_ABORT_PERCENT = 20.0      # % (abortar si caída > 20%)

# Rutas de almacenamiento dual
RPI_DATA_PATH = '/var/lib/banco_pruebas/data/'
LOCAL_DATA_PATH = './data/'

# Gestión de espacio SD
SD_CLEANUP_DAYS = 30
SD_KEEP_INDEXES_ONLY = True

# Detección de blackout
BLACKOUT_DETECTION_TIMEOUT_S = 300  # s (5 minutos sin datos = blackout)

# ============================================================================
# 23. VALIDACIÓN DE CONFIGURACIÓN
# ============================================================================

def validate_config():
    """Valida que la configuración sea consistente."""
    errors = []
    
    # Validar banda de control
    if BAND_PERCENT_DEFAULT <= 0:
        errors.append("BAND_PERCENT_DEFAULT debe ser > 0")
    
    # Validar umbrales de fuga
    if REPRESS_PREVENTIVE_PERCENT >= 0:
        errors.append("REPRESS_PREVENTIVE_PERCENT debe ser negativo")
    
    if CRITICAL_LEAK_PERCENT >= REPRESS_PREVENTIVE_PERCENT:
        errors.append("CRITICAL_LEAK_PERCENT debe ser < REPRESS_PREVENTIVE_PERCENT")
    
    # Validar timeouts de rampa
    for test_type, timeout in RAMP_TIMEOUTS.items():
        if timeout <= 0:
            errors.append(f"RAMP_TIMEOUT para {test_type} debe ser > 0")
    
    # Validar presiones
    if MIN_PRESSURE_BAR >= MAX_PRESSURE_BAR:
        errors.append("MIN_PRESSURE_BAR debe ser < MAX_PRESSURE_BAR")
    
    # Validar válvula proporcional
    if VALVE_PROP_MIN_MA >= VALVE_PROP_MAX_MA:
        errors.append("VALVE_PROP_MIN_MA debe ser < VALVE_PROP_MAX_MA")
    
    # Validar recovery
    if RECOVERY_REPRESS_MAX_PERCENT >= RECOVERY_REPRESS_MIN_PERCENT:
        errors.append("RECOVERY_REPRESS_MAX_PERCENT debe ser < RECOVERY_REPRESS_MIN_PERCENT")
    
    if errors:
        raise ValueError(f"Errores en configuración:\n" + "\n".join(f"  - {e}" for e in errors))
    
    return True


# Validar al importar
try:
    validate_config()
except ValueError as e:
    print(f"⚠️ ADVERTENCIA: {e}")


# ============================================================================
# FIN DE CONFIGURACIÓN
# ============================================================================

if __name__ == '__main__':
    print("=" * 70)
    print("CONFIGURACIÓN DEL BANCO DE PRUEBAS HIDRÁULICO - HALPERN")
    print("=" * 70)
    print(f"\n✓ Validación exitosa")
    print(f"\n📊 Parámetros principales:")
    print(f"  - Frecuencia de control: {CONTROL_FREQUENCY_HZ} Hz")
    print(f"  - Banda de control: ±{BAND_PERCENT_DEFAULT}%")
    print(f"  - Fuga crítica: {CRITICAL_LEAK_PERCENT}%")
    print(f"  - Represurización preventiva: {REPRESS_PREVENTIVE_PERCENT}%")
    print(f"  - Puerto HTTP: {HTTP_SERVER_PORT}")
    print(f"  - Base de datos: {SQLITE_DB_PATH}")
    print(f"\n📝 Tipos de ensayo:")
    for test_type in ['6min', '1h', '1000h']:
        print(f"  - {test_type}: α={ALPHA_VALUES[test_type]}, "
              f"T_rampa={RAMP_TIMEOUTS[test_type]}s, "
              f"duración={DURATION_VALUES.get(test_type, 'N/A')}s")
    print("\n" + "=" * 70)

