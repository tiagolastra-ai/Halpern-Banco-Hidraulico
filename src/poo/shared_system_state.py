"""
Estado Compartido del Sistema
=============================

Clase que mantiene el estado compartido del circuito común (colector).
Se actualiza UNA VEZ por iteración en el loop del controlador.
Todos los tests leen de este objeto compartido para mantener sincronización.

Atributos:
- p_colector: Presión del colector (bar)
- p_rama_a: Presión rama A (bar)
- p_rama_b: Presión rama B (bar)
- temperatura: Temperatura del fluido (°C)
- motor_on: Estado del motor (bool)
- valve_prop_ma: Posición actual de válvula proporcional (mA)
"""

import time


class SharedSystemState:
    """
    Estado compartido del sistema que se actualiza una vez por iteración.
    Todos los TestStateMachine tienen referencia a este objeto.
    
    ✅ LECTURA ÚNICA: read_all_sensors() se llama UNA VEZ aquí,
    garantizando que sensors y tests[].pressure_bar tengan valores idénticos.
    """
    
    def __init__(self):
        # Atributos del colector (circuito común)
        self.p_colector = 0.0  # Presión del colector (bar)
        self.temperatura = 0.0  # Temperatura del fluido (°C)
        self.last_read_timestamp = None
        
        # ✅ Presiones de ramas (leídas UNA VEZ junto con el resto)
        self.p_rama_a = 0.0  # Presión rama A (bar)
        self.p_rama_b = 0.0  # Presión rama B (bar)
        
        # Estado de actuadores compartidos
        self.motor_on = False  # Estado del motor
        self.valve_prop_ma = 4.0  # Posición actual de válvula proporcional (mA)
        
        # Salud del hardware
        self.sensors_valid = True
        self.hardware_health = {}
    
    def update_from_hardware(self, hardware):
        """
        Actualiza el estado desde el hardware.
        Debe llamarse UNA VEZ por iteración en el loop del controlador.
        
        ✅ LECTURA ÚNICA: read_all_sensors() se llama aquí una sola vez,
        y todos los valores (colector, ramas, temperatura) se actualizan
        desde la misma lectura, garantizando consistencia.
        
        Args:
            hardware: Instancia del hardware manager
        """
        # ✅ LEER HARDWARE UNA SOLA VEZ
        sensors = hardware.read_all_sensors()
        
        # Actualizar todos los valores desde la misma lectura
        self.p_colector = sensors.p_colector if sensors.p_colector is not None else 0.0
        self.temperatura = sensors.temperatura if sensors.temperatura is not None else 0.0
        self.p_rama_a = sensors.p_rama_a if sensors.p_rama_a is not None else 0.0
        self.p_rama_b = sensors.p_rama_b if sensors.p_rama_b is not None else 0.0
        self.last_read_timestamp = sensors.timestamp
        self.sensors_valid = True
        
        # Leer estado de actuadores
        try:
            actuators = hardware.get_actuator_states()
            self.motor_on = actuators.motor_on
            self.valve_prop_ma = actuators.valve_prop_ma
        except Exception:
            # Mantener último estado conocido si no se puede leer actuadores
            pass
        
        # Guardar salud del hardware
        if hasattr(hardware, "get_health_status"):
            self.hardware_health = hardware.get_health_status()
        else:
            self.hardware_health = {}
    
    def mark_invalid(self, hardware) -> None:
        """Marca la lectura de sensores como inválida conservando estado previo."""
        self.sensors_valid = False
        self.last_read_timestamp = time.time()
        self.p_colector = None
        self.p_rama_a = None
        self.p_rama_b = None
        self.temperatura = None
        if hasattr(hardware, "get_health_status"):
            self.hardware_health = hardware.get_health_status()
        else:
            self.hardware_health = {}
        # Mantener valores de actuadores sin cambios (último conocido)
    
    def __repr__(self):
        return (f"SharedSystemState("
                f"p_col={self.p_colector:.2f}bar, "
                f"p_a={self.p_rama_a:.2f}bar, "
                f"p_b={self.p_rama_b:.2f}bar, "
                f"T={self.temperatura:.1f}°C, "
                f"motor={'ON' if self.motor_on else 'OFF'}, "
                f"valve={self.valve_prop_ma:.1f}mA)")



