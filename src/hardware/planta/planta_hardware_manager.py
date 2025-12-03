"""
Planta Hardware Manager - Gemelo Digital con Arduino
=====================================================

Gestor de hardware para comunicación I2C con Arduino Uno que simula
los transmisores de presión y la física del sistema hidráulico.

Usa GPIO para control digital (motor, válvulas ON/OFF, luz estado)
e I2C para comunicación bidireccional (válvula proporcional, sensores).
"""

import time
from typing import Optional, Dict, Any
from dataclasses import dataclass, replace
from enum import Enum, auto

try:
    import smbus2
    SMBUS_AVAILABLE = True
except ImportError:
    SMBUS_AVAILABLE = False
    print("⚠️ smbus2 no disponible. Instalar con: pip install smbus2")

try:
    import RPi.GPIO as GPIO
    GPIO_AVAILABLE = True
except ImportError:
    GPIO_AVAILABLE = False
    print("⚠️ RPi.GPIO no disponible. Instalar con: pip install RPi.GPIO")

from .protocol import (
    I2C_ARDUINO_ADDRESS,
    I2C_TIMEOUT_MS,
    REG_V_COLECTOR,
    REG_V_RAMA_A,
    REG_V_RAMA_B,
    REG_TEMPERATURA,
    REG_VALVE_PROP_VOLTAGE,
    REG_ERROR_STATUS,
    float_to_bytes,
    bytes_to_float,
    voltage_to_pressure,
    pressure_to_voltage,
    current_ma_to_voltage,
    validate_voltage,
    validate_pressure,
    validate_temperature,
    validate_current_ma,
)

from src.config import I2C_MAX_CONSECUTIVE_ERRORS


class SensorReadError(IOError):
    """Error específico para fallos consecutivos al leer sensores."""


class ValveWriteError(IOError):
    """Error específico para fallos consecutivos al comandar la válvula proporcional."""


# ============================================================================
# GPIO PINS CONFIGURATION
# ============================================================================

# Pines GPIO de la Raspberry Pi
GPIO_VALVE_RAMA_A = 17    # Válvula rama A (ON/OFF)
GPIO_VALVE_RAMA_B = 27    # Válvula rama B (ON/OFF)
GPIO_MOTOR = 22           # Motor (ON/OFF)
GPIO_STATUS_LIGHT_COLECTOR = 23
GPIO_STATUS_LIGHT_RAMA_A = 24
GPIO_STATUS_LIGHT_RAMA_B = 25

# Parámetros de control para luces de estado
STATUS_LIGHT_IDLE_THRESHOLD = 0.8
STATUS_LIGHT_PRESSURIZED_THRESHOLD = 4.5
STATUS_LIGHT_STABLE_DELTA = 0.1
STATUS_LIGHT_BLINK_HZ = 2.0
STATUS_LIGHT_HALF_PERIOD = 0.5 / STATUS_LIGHT_BLINK_HZ


@dataclass
class PlantaSensors:
    """Snapshot de todos los sensores de la planta."""
    p_colector: float
    p_rama_a: float
    p_rama_b: float
    temperatura: float
    timestamp: float


@dataclass
class PlantaActuators:
    """Snapshot de todos los actuadores."""
    motor_on: bool
    valve_prop_ma: float
    valve_rama_a_open: bool
    valve_rama_b_open: bool
    status_light_on: bool
    status_light_states: Dict[str, str]
    timestamp: float


class LightMode(Enum):
    OFF = auto()
    STEADY = auto()
    BLINK = auto()


@dataclass
class LightChannelState:
    gpio: int
    mode: LightMode = LightMode.OFF
    is_on: bool = False
    last_toggle: float = 0.0
    last_pressure: float = 0.0
    last_timestamp: float = 0.0


class PlantaHardwareManager:
    """
    Gestor de hardware para comunicación con Arduino que simula la planta real.
    
    El Arduino actúa como esclavo I2C y simula:
    - Transmisores de presión (colector, rama A, rama B)
    - Sensor de temperatura
    - Física del sistema hidráulico
    
    Control:
    - GPIO: Motor, válvulas ON/OFF, luz de estado
    - I2C: Válvula proporcional (tensión 0-2.5V), lectura de sensores (tensiones)
    """
    
    def __init__(self, bus_number: int = 1):
        """
        Inicializa el gestor de hardware de la planta.
        
        Args:
            bus_number: Número del bus I2C (1 para Raspberry Pi, 0 para modelos antiguos)
        """
        if not SMBUS_AVAILABLE:
            raise ImportError("smbus2 no está disponible. Instalar con: pip install smbus2")
        
        if not GPIO_AVAILABLE:
            raise ImportError("RPi.GPIO no está disponible. Instalar con: pip install RPi.GPIO")
        
        print("Inicializando hardware de planta (GPIO + I2C)...")
        
        self.bus_number = bus_number
        self.bus: Optional[smbus2.SMBus] = None
        self.address = I2C_ARDUINO_ADDRESS
        
        # Estado interno
        self._motor_on = False
        self._valve_prop_ma = 4.0
        self._valve_rama_a_open = False
        self._valve_rama_b_open = False
        self._lights: Dict[str, LightChannelState] = {
            'colector': LightChannelState(GPIO_STATUS_LIGHT_COLECTOR),
            'rama_a': LightChannelState(GPIO_STATUS_LIGHT_RAMA_A),
            'rama_b': LightChannelState(GPIO_STATUS_LIGHT_RAMA_B),
        }
        self._last_valid_sensors = PlantaSensors(
            p_colector=0.0,
            p_rama_a=0.0,
            p_rama_b=0.0,
            temperatura=0.0,
            timestamp=time.time()
        )
        
        # Manejo de errores diferenciados
        self._sensor_errors = 0
        self._valve_errors = 0
        self._last_sensor_error: Optional[str] = None
        self._last_valve_error: Optional[str] = None
        self._last_valve_command_ma: Optional[float] = None
        self._last_valve_command_time: Optional[float] = None
        
        # Inicializar GPIO
        self._setup_gpio()
        
        # Inicializar I2C
        try:
            self.bus = smbus2.SMBus(bus_number)
            print(f"✓ Bus I2C {bus_number} inicializado")
        except Exception as e:
            raise RuntimeError(f"Error inicializando bus I2C {bus_number}: {e}")
        
        # Verificar comunicación con Arduino
        try:
            self._test_communication()
            print(f"✓ Arduino detectado en dirección 0x{self.address:02X}")
        except Exception as e:
            print(f"⚠️ Advertencia: No se pudo verificar comunicación con Arduino: {e}")
            print("  Continuando de todas formas...")
    
    def _setup_gpio(self) -> None:
        """Configura los pines GPIO como salidas."""
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)  # Evitar warnings si pines ya están configurados
        
        # Configurar pines como salidas
        GPIO.setup(GPIO_VALVE_RAMA_A, GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(GPIO_VALVE_RAMA_B, GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(GPIO_MOTOR, GPIO.OUT, initial=GPIO.LOW)
        for light in self._lights.values():
            GPIO.setup(light.gpio, GPIO.OUT, initial=GPIO.LOW)
        
        print("✓ GPIO configurado (válvulas, motor y luces estado colector/rama_a/rama_b)")
    
    def _test_communication(self) -> None:
        """Verifica comunicación básica con Arduino."""
        try:
            # Intentar leer un registro (puede fallar si Arduino no está listo)
            self._read_register(REG_V_COLECTOR, 4)
        except Exception:
            # Si falla, intentar escribir un comando de sincronización
            try:
                self._write_register(REG_ERROR_STATUS, bytes([0x00]))
            except Exception as e:
                raise RuntimeError(f"No se pudo comunicar con Arduino: {e}")
    
    def _read_register(self, register: int, length: int) -> bytes:
        """
        Lee un registro del Arduino.
        
        Args:
            register: Dirección del registro
            length: Número de bytes a leer
        
        Returns:
            Bytes leídos
        
        Raises:
            IOError: Si hay error de comunicación
        """
        if self.bus is None:
            raise RuntimeError("Bus I2C no inicializado")
        
        try:
            data = self.bus.read_i2c_block_data(self.address, register, length)
            self._sensor_errors = 0
            self._last_sensor_error = None
            return bytes(data)
        except Exception as e:
            self._sensor_errors += 1
            self._last_sensor_error = str(e)
            if self._sensor_errors >= I2C_MAX_CONSECUTIVE_ERRORS:
                raise SensorReadError(
                    f"Error de comunicación I2C después de {self._sensor_errors} intentos: {e}"
                )
            raise SensorReadError(f"Error leyendo registro 0x{register:02X}: {e}")
    
    def _write_register(self, register: int, data: bytes) -> None:
        """
        Escribe un registro del Arduino.
        
        Args:
            register: Dirección del registro
            data: Bytes a escribir
        
        Raises:
            IOError: Si hay error de comunicación
        """
        if self.bus is None:
            raise RuntimeError("Bus I2C no inicializado")
        
        try:
            data_list = list(data)
            self.bus.write_i2c_block_data(self.address, register, data_list)
            self._valve_errors = 0
            self._last_valve_error = None
        except Exception as e:
            self._valve_errors += 1
            self._last_valve_error = str(e)
            if self._valve_errors >= I2C_MAX_CONSECUTIVE_ERRORS:
                raise ValveWriteError(
                    f"Error de comunicación I2C después de {self._valve_errors} intentos: {e}"
                )
            raise ValveWriteError(f"Error escribiendo registro 0x{register:02X}: {e}")
    
    def read_all_sensors(self) -> PlantaSensors:
        """
        Lee todos los sensores del Arduino.
        
        El Arduino envía tensiones digitales (0-2.5V) que representan
        la salida de convertidores A→V (que recibieron 4-20mA de transmisores).
        Estas tensiones se convierten a presiones.
        
        Returns:
            Snapshot de todos los sensores
        
        Raises:
            IOError: Si hay error de comunicación
        """
        try:
            # Leer todos los sensores en una sola operación (17 bytes: 4 floats + 1 byte error)
            # Arduino envía: v_colector(4) + v_rama_a(4) + v_rama_b(4) + temperatura(4) + error(1)
            data = self._read_register(REG_V_COLECTOR, 17)
            
            # Parsear valores (tensiones)
            v_colector = bytes_to_float(data[0:4])
            v_rama_a = bytes_to_float(data[4:8])
            v_rama_b = bytes_to_float(data[8:12])
            temperatura = bytes_to_float(data[12:16])
            error_status = data[16]
            
            # Validar tensiones
            v_colector = validate_voltage(v_colector)
            v_rama_a = validate_voltage(v_rama_a)
            v_rama_b = validate_voltage(v_rama_b)
            temperatura = validate_temperature(temperatura)
            
            # Convertir tensiones → presiones
            p_colector = voltage_to_pressure(v_colector)
            p_rama_a = voltage_to_pressure(v_rama_a)
            p_rama_b = voltage_to_pressure(v_rama_b)
            
            # Validar presiones
            p_colector = validate_pressure(p_colector)
            p_rama_a = validate_pressure(p_rama_a)
            p_rama_b = validate_pressure(p_rama_b)
            
            if error_status != 0:
                print(f"⚠️ Arduino reporta error: status={error_status}")
                # Reutilizar última lectura válida para evitar valores corruptos
                if self._last_valid_sensors:
                    return replace(self._last_valid_sensors, timestamp=time.time())
                return PlantaSensors(
                    p_colector=0.0,
                    p_rama_a=0.0,
                    p_rama_b=0.0,
                    temperatura=0.0,
                    timestamp=time.time()
                )
            
            timestamp = time.time()
            sensors_snapshot = PlantaSensors(
                p_colector=p_colector,
                p_rama_a=p_rama_a,
                p_rama_b=p_rama_b,
                temperatura=temperatura,
                timestamp=timestamp
            )
            self._last_valid_sensors = sensors_snapshot
            self._update_all_status_lights(sensors_snapshot, timestamp)
            return sensors_snapshot
        except Exception as e:
            print(f"❌ Error leyendo sensores: {e}")
            raise
    
    def _update_all_status_lights(self, sensors: PlantaSensors, timestamp: Optional[float] = None) -> None:
        now = timestamp or time.time()
        self._update_light('colector', sensors.p_colector, now)
        self._update_light('rama_a', sensors.p_rama_a, now)
        self._update_light('rama_b', sensors.p_rama_b, now)

    def _update_light(self, channel: str, pressure: float, timestamp: float) -> None:
        state = self._lights[channel]
        dt = max(timestamp - state.last_timestamp, 1e-3)
        rate = abs(pressure - state.last_pressure) / dt

        if pressure < STATUS_LIGHT_IDLE_THRESHOLD:
            target_mode = LightMode.OFF
        elif pressure >= STATUS_LIGHT_PRESSURIZED_THRESHOLD and rate < STATUS_LIGHT_STABLE_DELTA:
            target_mode = LightMode.STEADY
        else:
            target_mode = LightMode.BLINK

        if target_mode != state.mode:
            state.mode = target_mode
            if target_mode == LightMode.OFF:
                state.is_on = False
            elif target_mode == LightMode.STEADY:
                state.is_on = True
            state.last_toggle = timestamp

        if state.mode == LightMode.BLINK and (timestamp - state.last_toggle) >= STATUS_LIGHT_HALF_PERIOD:
            state.is_on = not state.is_on
            state.last_toggle = timestamp

        GPIO.output(state.gpio, GPIO.HIGH if state.is_on else GPIO.LOW)
        state.last_pressure = pressure
        state.last_timestamp = timestamp
    
    def read_pressure(self, location: str) -> float:
        """
        Lee presión de una ubicación específica.
        
        Args:
            location: 'colector', 'rama_a', 'rama_b'
        
        Returns:
            Presión en bar
        
        Raises:
            ValueError: Si la ubicación es desconocida
            IOError: Si hay error de comunicación
        """
        sensors = self.read_all_sensors()
        
        if location == 'colector':
            return sensors.p_colector
        elif location in ['rama_a', '1']:
            return sensors.p_rama_a
        elif location in ['rama_b', '2']:
            return sensors.p_rama_b
        else:
            raise ValueError(f"Ubicación desconocida: {location}")
    
    def read_temperature(self) -> float:
        """
        Lee temperatura del fluido.
        
        Returns:
            Temperatura en °C
        
        Raises:
            IOError: Si hay error de comunicación
        """
        sensors = self.read_all_sensors()
        return sensors.temperatura
    
    def set_motor(self, state: bool) -> None:
        """
        Controla el motor mediante GPIO.
        
        Args:
            state: True=ON, False=OFF
        
        Raises:
            RuntimeError: Si GPIO no está disponible
        """
        self._motor_on = state
        try:
            GPIO.output(GPIO_MOTOR, GPIO.HIGH if state else GPIO.LOW)
        except Exception as e:
            print(f"❌ Error controlando motor: {e}")
            raise RuntimeError(f"Error controlando motor: {e}")
    
    def set_valve_proportional(self, ma: float) -> None:
        """
        Controla válvula proporcional mediante I2C.
        
        Convierte corriente (mA) → tensión (0-2.5V) y envía por I2C.
        El Arduino simula: MCP4725 (digital→analógico) + Convertidor V→A → corriente 4-20mA.
        
        Args:
            ma: Corriente en mA (4-20)
        
        Raises:
            IOError: Si hay error de comunicación
        """
        self._valve_prop_ma = validate_current_ma(ma)
        try:
            # Convertir mA → tensión (0-2.5V)
            voltage = current_ma_to_voltage(self._valve_prop_ma)
            # Enviar tensión por I2C
            data = float_to_bytes(voltage)
            self._write_register(REG_VALVE_PROP_VOLTAGE, data)
            self._last_valve_command_ma = self._valve_prop_ma
            self._last_valve_command_time = time.time()
        except Exception as e:
            print(f"❌ Error controlando válvula proporcional: {e}")
            raise
    
    def set_valve_onoff(self, branch: str, state: bool) -> None:
        """
        Controla válvulas ON/OFF mediante GPIO.
        
        Args:
            branch: 'rama_a', 'rama_b', '1', '2', etc.
            state: True=abierta, False=cerrada
        
        Raises:
            RuntimeError: Si GPIO no está disponible
        """
        # Mapear branch a rama física
        if branch in ['rama_a', '1']:
            self._valve_rama_a_open = state
            try:
                GPIO.output(GPIO_VALVE_RAMA_A, GPIO.HIGH if state else GPIO.LOW)
            except Exception as e:
                print(f"❌ Error controlando válvula rama A: {e}")
                raise RuntimeError(f"Error controlando válvula rama A: {e}")
        elif branch in ['rama_b', '2']:
            self._valve_rama_b_open = state
            try:
                GPIO.output(GPIO_VALVE_RAMA_B, GPIO.HIGH if state else GPIO.LOW)
            except Exception as e:
                print(f"❌ Error controlando válvula rama B: {e}")
                raise RuntimeError(f"Error controlando válvula rama B: {e}")
        else:
            # Mapeo adicional para futuras expansiones
            try:
                branch_num = int(branch) if branch.isdigit() else 1
                if branch_num % 2 == 1:  # Impares van a rama_a
                    self._valve_rama_a_open = state
                    GPIO.output(GPIO_VALVE_RAMA_A, GPIO.HIGH if state else GPIO.LOW)
                else:  # Pares van a rama_b
                    self._valve_rama_b_open = state
                    GPIO.output(GPIO_VALVE_RAMA_B, GPIO.HIGH if state else GPIO.LOW)
            except (ValueError, TypeError):
                # Fallback a rama_a si no se puede mapear
                self._valve_rama_a_open = state
                GPIO.output(GPIO_VALVE_RAMA_A, GPIO.HIGH if state else GPIO.LOW)
    
    def get_actuator_states(self) -> PlantaActuators:
        """
        Obtiene el estado actual de todos los actuadores.
        
        Returns:
            Snapshot de todos los actuadores
        """
        return PlantaActuators(
            motor_on=self._motor_on,
            valve_prop_ma=self._valve_prop_ma,
            valve_rama_a_open=self._valve_rama_a_open,
            valve_rama_b_open=self._valve_rama_b_open,
            status_light_on=self._lights['colector'].is_on,
            status_light_states={
                channel: state.mode.name.lower()
                for channel, state in self._lights.items()
            },
            timestamp=time.time()
        )

    def get_health_status(self) -> Dict[str, Any]:
        """
        Devuelve información de salud del hardware para exponer en la HMI.
        """
        return {
            "sensors_ok": self._sensor_errors == 0,
            "sensor_errors": self._sensor_errors,
            "last_sensor_error": self._last_sensor_error,
            "valve_ok": self._valve_errors == 0,
            "valve_errors": self._valve_errors,
            "last_valve_error": self._last_valve_error,
            "last_valve_command_ma": self._last_valve_command_ma,
            "last_valve_command_time": self._last_valve_command_time,
        }
    
    def cleanup(self) -> None:
        """Limpia recursos I2C y GPIO."""
        # Cerrar I2C
        if self.bus is not None:
            try:
                self.bus.close()
                print("✓ Bus I2C cerrado")
            except Exception as e:
                print(f"⚠️ Error cerrando bus I2C: {e}")
            finally:
                self.bus = None
        
        # Limpiar GPIO
        try:
            # Apagar todos los pines
            GPIO.output(GPIO_VALVE_RAMA_A, GPIO.LOW)
            GPIO.output(GPIO_VALVE_RAMA_B, GPIO.LOW)
            GPIO.output(GPIO_MOTOR, GPIO.LOW)
            for light in self._lights.values():
                GPIO.output(light.gpio, GPIO.LOW)
            # Limpiar configuración GPIO
            GPIO.cleanup()
            print("✓ GPIO limpiado")
        except Exception as e:
            print(f"⚠️ Error limpiando GPIO: {e}")
    
    def __repr__(self) -> str:
        try:
            sensors = self.read_all_sensors()
            return (
                f"PlantaHardwareManager("
                f"P_col={sensors.p_colector:.1f}bar, "
                f"P_A={sensors.p_rama_a:.1f}bar, "
                f"P_B={sensors.p_rama_b:.1f}bar, "
                f"T={sensors.temperatura:.1f}°C, "
                f"Motor={'ON' if self._motor_on else 'OFF'})"
            )
        except Exception:
            return f"PlantaHardwareManager(error de comunicación)"




