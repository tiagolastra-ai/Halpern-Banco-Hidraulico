"""
Arduino Hardware Manager - Gemelo Digital
==========================================

Gestor de hardware para comunicación I2C con Arduino Uno que simula
los transmisores de presión y la física del sistema hidráulico.
"""

import time
from typing import Optional
from dataclasses import dataclass

try:
    import smbus2
    SMBUS_AVAILABLE = True
except ImportError:
    SMBUS_AVAILABLE = False
    print("⚠️ smbus2 no disponible. Instalar con: pip install smbus2")

from .protocol import (
    I2C_ARDUINO_ADDRESS,
    I2C_TIMEOUT_MS,
    REG_P_COLECTOR,
    REG_P_RAMA_A,
    REG_P_RAMA_B,
    REG_TEMPERATURA,
    REG_VALVE_PROP_MA,
    REG_MOTOR_STATE,
    REG_VALVE_RAMA_A,
    REG_VALVE_RAMA_B,
    REG_ERROR_STATUS,
    float_to_bytes,
    bytes_to_float,
    validate_pressure,
    validate_temperature,
    validate_valve_ma,
)

from src.config import (
    I2C_MAX_CONSECUTIVE_ERRORS,
    I2C_TIMEOUT_MS as CONFIG_I2C_TIMEOUT_MS,
)


@dataclass
class ArduinoSensors:
    """Snapshot de todos los sensores del Arduino."""
    p_colector: float
    p_rama_a: float
    p_rama_b: float
    temperatura: float
    timestamp: float


@dataclass
class ArduinoActuators:
    """Snapshot de todos los actuadores."""
    motor_on: bool
    valve_prop_ma: float
    valve_rama_a_open: bool
    valve_rama_b_open: bool
    timestamp: float


class ArduinoHardwareManager:
    """
    Gestor de hardware para comunicación I2C con Arduino.
    
    El Arduino actúa como esclavo I2C y simula:
    - Transmisores de presión (colector, rama A, rama B)
    - Sensor de temperatura
    - Física del sistema hidráulico
    """
    
    def __init__(self, bus_number: int = 1):
        """
        Inicializa el gestor de hardware Arduino.
        
        Args:
            bus_number: Número del bus I2C (1 para Raspberry Pi, 0 para modelos antiguos)
        """
        if not SMBUS_AVAILABLE:
            raise ImportError("smbus2 no está disponible. Instalar con: pip install smbus2")
        
        print("Inicializando hardware Arduino (I2C)...")
        
        self.bus_number = bus_number
        self.bus: Optional[smbus2.SMBus] = None
        self.address = I2C_ARDUINO_ADDRESS
        
        # Estado interno
        self._motor_on = False
        self._valve_prop_ma = 4.0
        self._valve_rama_a_open = False
        self._valve_rama_b_open = False
        
        # Manejo de errores
        self._consecutive_errors = 0
        self._last_error_time = 0.0
        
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
    
    def _test_communication(self) -> None:
        """Verifica comunicación básica con Arduino."""
        try:
            # Intentar leer un registro (puede fallar si Arduino no está listo)
            self._read_register(REG_P_COLECTOR, 4)
        except Exception:
            # Si falla, intentar escribir un comando de sincronización
            try:
                self._write_register(REG_SYNC, bytes([0x01]))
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
            # Leer bloque de datos
            data = self.bus.read_i2c_block_data(self.address, register, length)
            return bytes(data)
        except Exception as e:
            self._consecutive_errors += 1
            if self._consecutive_errors >= I2C_MAX_CONSECUTIVE_ERRORS:
                raise IOError(
                    f"Error de comunicación I2C después de {self._consecutive_errors} intentos: {e}"
                )
            raise IOError(f"Error leyendo registro 0x{register:02X}: {e}")
    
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
            # Escribir bloque de datos
            data_list = list(data)
            self.bus.write_i2c_block_data(self.address, register, data_list)
            self._consecutive_errors = 0  # Reset contador si éxito
        except Exception as e:
            self._consecutive_errors += 1
            if self._consecutive_errors >= I2C_MAX_CONSECUTIVE_ERRORS:
                raise IOError(
                    f"Error de comunicación I2C después de {self._consecutive_errors} intentos: {e}"
                )
            raise IOError(f"Error escribiendo registro 0x{register:02X}: {e}")
    
    def read_all_sensors(self) -> ArduinoSensors:
        """
        Lee todos los sensores del Arduino.
        
        Returns:
            Snapshot de todos los sensores
        
        Raises:
            IOError: Si hay error de comunicación
        """
        try:
            # Leer todos los sensores en una sola operación (17 bytes: 4 floats + 1 byte error)
            # Arduino envía: p_colector(4) + p_rama_a(4) + p_rama_b(4) + temperatura(4) + error(1)
            data = self._read_register(REG_P_COLECTOR, 17)
            
            # Parsear valores
            p_colector = bytes_to_float(data[0:4])
            p_rama_a = bytes_to_float(data[4:8])
            p_rama_b = bytes_to_float(data[8:12])
            temperatura = bytes_to_float(data[12:16])
            error_status = data[16]
            
            # Validar valores
            p_colector = validate_pressure(p_colector)
            p_rama_a = validate_pressure(p_rama_a)
            p_rama_b = validate_pressure(p_rama_b)
            temperatura = validate_temperature(temperatura)
            
            if error_status != 0:
                print(f"⚠️ Arduino reporta error: status={error_status}")
            
            return ArduinoSensors(
                p_colector=p_colector,
                p_rama_a=p_rama_a,
                p_rama_b=p_rama_b,
                temperatura=temperatura,
                timestamp=time.time()
            )
        except Exception as e:
            print(f"❌ Error leyendo sensores: {e}")
            raise
    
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
        Controla el motor.
        
        Args:
            state: True=ON, False=OFF
        
        Raises:
            IOError: Si hay error de comunicación
        """
        self._motor_on = state
        try:
            self._write_register(REG_MOTOR_STATE, bytes([1 if state else 0]))
        except Exception as e:
            print(f"❌ Error controlando motor: {e}")
            raise
    
    def set_valve_proportional(self, ma: float) -> None:
        """
        Controla válvula proporcional.
        
        Args:
            ma: Corriente en mA (4-20)
        
        Raises:
            IOError: Si hay error de comunicación
        """
        self._valve_prop_ma = validate_valve_ma(ma)
        try:
            data = float_to_bytes(self._valve_prop_ma)
            self._write_register(REG_VALVE_PROP_MA, data)
        except Exception as e:
            print(f"❌ Error controlando válvula proporcional: {e}")
            raise
    
    def set_valve_onoff(self, branch: str, state: bool) -> None:
        """
        Controla válvulas ON/OFF.
        
        Args:
            branch: 'rama_a', 'rama_b', '1', '2', etc.
            state: True=abierta, False=cerrada
        
        Raises:
            IOError: Si hay error de comunicación
        """
        # Mapear branch a rama física
        if branch in ['rama_a', '1']:
            self._valve_rama_a_open = state
            try:
                self._write_register(REG_VALVE_RAMA_A, bytes([1 if state else 0]))
            except Exception as e:
                print(f"❌ Error controlando válvula rama A: {e}")
                raise
        elif branch in ['rama_b', '2']:
            self._valve_rama_b_open = state
            try:
                self._write_register(REG_VALVE_RAMA_B, bytes([1 if state else 0]))
            except Exception as e:
                print(f"❌ Error controlando válvula rama B: {e}")
                raise
        else:
            # Mapeo adicional para futuras expansiones
            try:
                branch_num = int(branch) if branch.isdigit() else 1
                if branch_num % 2 == 1:  # Impares van a rama_a
                    self._valve_rama_a_open = state
                    self._write_register(REG_VALVE_RAMA_A, bytes([1 if state else 0]))
                else:  # Pares van a rama_b
                    self._valve_rama_b_open = state
                    self._write_register(REG_VALVE_RAMA_B, bytes([1 if state else 0]))
            except (ValueError, TypeError):
                # Fallback a rama_a si no se puede mapear
                self._valve_rama_a_open = state
                self._write_register(REG_VALVE_RAMA_A, bytes([1 if state else 0]))
    
    def get_actuator_states(self) -> ArduinoActuators:
        """
        Obtiene el estado actual de todos los actuadores.
        
        Returns:
            Snapshot de todos los actuadores
        """
        return ArduinoActuators(
            motor_on=self._motor_on,
            valve_prop_ma=self._valve_prop_ma,
            valve_rama_a_open=self._valve_rama_a_open,
            valve_rama_b_open=self._valve_rama_b_open,
            timestamp=time.time()
        )
    
    def cleanup(self) -> None:
        """Limpia recursos I2C."""
        if self.bus is not None:
            try:
                self.bus.close()
                print("✓ Bus I2C cerrado")
            except Exception as e:
                print(f"⚠️ Error cerrando bus I2C: {e}")
            finally:
                self.bus = None
    
    def __repr__(self) -> str:
        try:
            sensors = self.read_all_sensors()
            return (
                f"ArduinoHardwareManager("
                f"P_col={sensors.p_colector:.1f}bar, "
                f"P_A={sensors.p_rama_a:.1f}bar, "
                f"P_B={sensors.p_rama_b:.1f}bar, "
                f"T={sensors.temperatura:.1f}°C, "
                f"Motor={'ON' if self._motor_on else 'OFF'})"
            )
        except Exception:
            return f"ArduinoHardwareManager(error de comunicación)"

