"""
Hardware Manager con Simulador Físico - Mock
=============================================

Orquestador de hardware simulado con física simple del sistema hidráulico.
"""

import time
import threading
from typing import Dict, Any, Optional
from dataclasses import dataclass

from .mock_sensors import MockPressureSensor, MockTemperatureSensor
from .mock_actuators import MockProportionalValve, MockOnOffValve, MockMotor

try:
    from src.config import (
        MOTOR_STARTUP_DELAY_S,
        VALVE_PROP_MIN_MA,
        VALVE_PROP_MAX_MA
    )
except ImportError:
    MOTOR_STARTUP_DELAY_S = 3
    VALVE_PROP_MIN_MA = 4.0
    VALVE_PROP_MAX_MA = 20.0


@dataclass
class HardwareSensors:
    """Snapshot de todos los sensores."""
    p_colector: float
    p_rama_a: float
    p_rama_b: float
    temperatura: float
    timestamp: float


@dataclass
class HardwareActuators:
    """Snapshot de todos los actuadores."""
    motor_on: bool
    valve_prop_ma: float
    valve_rama_a_open: bool
    valve_rama_b_open: bool
    timestamp: float


class MockHardwareManager:
    """
    Gestor de hardware simulado con simulador físico.
    
    Simula la física del sistema hidráulico:
    - Presión del colector aumenta/disminuye según válvula proporcional
    - Presión de ramas se transfiere desde colector cuando ON/OFF abiertas
    - Temperatura sube con motor encendido
    - Física simple pero realista
    """
    
    def __init__(self):
        """Inicializa el gestor de hardware simulado."""
        # Sensores
        self.sensor_p_colector = MockPressureSensor('colector')
        self.sensor_p_rama_a = MockPressureSensor('rama_a')
        self.sensor_p_rama_b = MockPressureSensor('rama_b')
        self.sensor_temperatura = MockTemperatureSensor('temperatura')
        
        # Actuadores
        self.valve_proporcional = MockProportionalValve('proporcional')
        self.valve_rama_a = MockOnOffValve('rama_a')
        self.valve_rama_b = MockOnOffValve('rama_b')
        self.motor = MockMotor('motor')
        
        # Simulador físico
        self._lock = threading.Lock()
        self._running = False
        self._simulator_thread: Optional[threading.Thread] = None
        self._last_sim_update = time.time()
        
        # Parámetros del simulador (calibrables)
        self.sim_pressure_rate = 15.0  # bar/s que sube/baja presión colector (3x más rápido)
        self.sim_transfer_rate = 10.0  # bar/s transferencia colector→rama
        self.sim_temp_rate = 0.5  # °C/s que sube temperatura con motor ON
        self.sim_ambient_temp = 25.0  # °C temperatura ambiente
        
    def start_simulator(self) -> None:
        """Inicia el simulador físico en thread separado."""
        if self._running:
            return
        
        self._running = True
        self._simulator_thread = threading.Thread(
            target=self._run_physical_simulator,
            daemon=True
        )
        self._simulator_thread.start()
        print("✓ Simulador físico iniciado")
    
    def stop_simulator(self) -> None:
        """Detiene el simulador físico."""
        self._running = False
        if self._simulator_thread:
            self._simulator_thread.join(timeout=2.0)
        print("✓ Simulador físico detenido")
    
    def _run_physical_simulator(self) -> None:
        """
        Loop del simulador físico (ejecuta en thread separado).
        
        Simula la física del sistema hidráulico a 10 Hz.
        """
        sim_freq = 10  # Hz
        sim_dt = 1.0 / sim_freq
        
        while self._running:
            start_time = time.time()
            
            with self._lock:
                self._simulate_physics(sim_dt)
            
            # Sleep hasta próximo ciclo
            elapsed = time.time() - start_time
            sleep_time = max(0, sim_dt - elapsed)
            time.sleep(sleep_time)
    
    def _simulate_physics(self, dt: float) -> None:
        """
        Simula un paso de física del sistema hidráulico.
        
        Args:
            dt: Delta de tiempo en segundos
        """
        # 1. Simular presión del colector
        self._simulate_colector_pressure(dt)
        
        # 2. Simular transferencia de presión ramas
        self._simulate_branch_pressure_transfer('rama_a', self.valve_rama_a, dt)
        self._simulate_branch_pressure_transfer('rama_b', self.valve_rama_b, dt)
        
        # 3. Simular temperatura
        self._simulate_temperature(dt)
        
        # 4. Actualizar estado del sistema en sensores para ruido realista
        self._update_sensor_system_state()
    
    def _simulate_colector_pressure(self, dt: float) -> None:
        """
        Simula la presión del colector según estado del motor y válvula proporcional.
        
        Física simplificada con VÁLVULA NO (Normalmente Abierta):
        - Motor ON + 20mA (cerrada) → presión sube
        - Motor ON + 4mA (abierta) → presión baja (despresuriza)
        - Motor OFF → presión se mantiene o baja lentamente
        """
        p_current = self.sensor_p_colector.get_true_pressure()
        
        # Solo el motor puede generar presión
        if not self.motor.is_on():
            # Motor OFF: fuga más rápida cuando válvula está abierta
            valve_cmd = self.valve_proporcional.get_current_value()
            if valve_cmd <= 8.0:  # Válvula muy abierta (≤8mA)
                leak_rate = 2.0  # bar/s (fuga rápida)
            else:
                leak_rate = 0.5  # bar/s (fuga normal)
            
            p_new = max(0, p_current - leak_rate * dt)
            self.sensor_p_colector.set_pressure(p_new)
            return
        
        # Motor ON pero en startup (primeros 3s): sin presión todavía
        if not self.motor.is_ready(MOTOR_STARTUP_DELAY_S):
            return
        
        # Motor ON y listo: presión depende de válvula proporcional
        valve_cmd = self.valve_proporcional.get_current_value()
        valve_opening_pct = self.valve_proporcional.get_opening_percent()
        
        # Mapeo para VÁLVULA NO (Normalmente Abierta):
        # valve_opening_pct viene de: (cmd_ma - 4) / 16 * 100
        # - 4mA  → 0%   (pero físicamente 100% ABIERTA → despresuriza → 0 bar)
        # - 12mA → 50%  (medio cerrada → ~30 bar)
        # - 20mA → 100% (físicamente 0% abierta/CERRADA → presuriza → 60 bar)
        
        # Target pressure: más "opening_pct" → más presión (porque cierra la válvula)
        # CORRECTO para válvula NO: 4mA=abierta=0bar, 20mA=cerrada=60bar
        target_p = 60.0 * (valve_opening_pct / 100.0)
        
        # Acercar presión al target gradualmente
        error = target_p - p_current
        delta_p = error * self.sim_pressure_rate * dt / 3.0  # Ajuste más rápido (era /10.0)
        
        # Clamp delta para evitar cambios bruscos
        delta_p = max(-self.sim_pressure_rate * dt, min(delta_p, self.sim_pressure_rate * dt))
        
        p_new = max(0, min(100, p_current + delta_p))
        self.sensor_p_colector.set_pressure(p_new)
    
    def _simulate_branch_pressure_transfer(
        self,
        branch_name: str,
        valve: MockOnOffValve,
        dt: float
    ) -> None:
        """
        Simula transferencia de presión del colector a una rama.
        
        Args:
            branch_name: 'rama_a' o 'rama_b'
            valve: Válvula ON/OFF de la rama
            dt: Delta de tiempo
        """
        if branch_name == 'rama_a':
            sensor_branch = self.sensor_p_rama_a
        else:
            sensor_branch = self.sensor_p_rama_b
        
        p_colector = self.sensor_p_colector.get_true_pressure()
        p_branch = sensor_branch.get_true_pressure()
        
        if valve.is_open():
            # Válvula abierta: presiones se equilibran
            # Transferencia proporcional a la diferencia (ajustada para ser más realista)
            delta_p = (p_colector - p_branch) * self.sim_transfer_rate * dt
            
            # Limitar velocidad de transferencia
            max_transfer = self.sim_transfer_rate * dt
            delta_p = max(-max_transfer, min(delta_p, max_transfer))
            
            p_new_branch = max(0, min(100, p_branch + delta_p))
            sensor_branch.set_pressure(p_new_branch)
            
            # El colector pierde presión al transferir (conservación)
            # Pero el efecto es pequeño porque el colector se recarga
            p_new_colector = max(0, p_colector - delta_p * 0.1)
            self.sensor_p_colector.set_pressure(p_new_colector)
        else:
            # Válvula cerrada: pequeña fuga natural (muy lenta)
            leak_rate = 0.005  # bar/s (más lento para pruebas)
            p_new = max(0, p_branch - leak_rate * dt)
            sensor_branch.set_pressure(p_new)
    
    def _simulate_temperature(self, dt: float) -> None:
        """
        Simula temperatura del fluido.
        
        - Motor ON: temperatura sube gradualmente
        - Motor OFF: temperatura baja hacia ambiente
        """
        t_current = self.sensor_temperatura.get_true_temperature()
        
        if self.motor.is_on():
            # Motor ON: sube temperatura
            target_t = self.sim_ambient_temp + 15.0  # +15°C sobre ambiente
            delta_t = (target_t - t_current) * self.sim_temp_rate * dt / 10.0
        else:
            # Motor OFF: baja hacia ambiente
            delta_t = (self.sim_ambient_temp - t_current) * self.sim_temp_rate * dt / 5.0
        
        t_new = max(0, min(100, t_current + delta_t))
        self.sensor_temperatura.set_temperature(t_new)
    
    def _update_sensor_system_state(self) -> None:
        """
        Actualiza el estado del sistema en todos los sensores para ruido realista.
        
        Esto permite que los sensores generen ruido físicamente correcto
        basado en el estado real del sistema.
        """
        # Estado del motor
        motor_on = self.motor.is_on()
        
        # Detectar flujo activo (válvulas abiertas con diferencia de presión)
        flow_active = False
        if motor_on and self.motor.is_ready(MOTOR_STARTUP_DELAY_S):
            p_colector = self.sensor_p_colector.get_true_pressure()
            p_rama_a = self.sensor_p_rama_a.get_true_pressure()
            p_rama_b = self.sensor_p_rama_b.get_true_pressure()
            
            # Hay flujo si alguna válvula está abierta y hay diferencia de presión
            if (self.valve_rama_a.is_open() and abs(p_colector - p_rama_a) > 1.0) or \
               (self.valve_rama_b.is_open() and abs(p_colector - p_rama_b) > 1.0):
                flow_active = True
        
        # Nivel de vibración (proporcional a la presión del colector si motor ON)
        vibration_level = 0.0
        if motor_on:
            p_colector = self.sensor_p_colector.get_true_pressure()
            # Más vibración a mayor presión (0.0 a 1.0)
            vibration_level = min(1.0, p_colector / 60.0)  # Máximo a 60 bar
        
        # Actualizar estado en todos los sensores de presión
        for sensor in [self.sensor_p_colector, self.sensor_p_rama_a, self.sensor_p_rama_b]:
            sensor.set_system_state(motor_on, flow_active, vibration_level)
    
    # ========================================================================
    # API PÚBLICA - Leer sensores
    # ========================================================================
    
    def read_all_sensors(self) -> HardwareSensors:
        """
        Lee todos los sensores de una vez.
        
        Returns:
            Snapshot de todos los sensores
        """
        with self._lock:
            return HardwareSensors(
                p_colector=self.sensor_p_colector.read(),
                p_rama_a=self.sensor_p_rama_a.read(),
                p_rama_b=self.sensor_p_rama_b.read(),
                temperatura=self.sensor_temperatura.read(),
                timestamp=time.time()
            )
    
    def read_pressure(self, location: str) -> float:
        """
        Lee presión de una ubicación específica.
        
        Args:
            location: 'colector', 'rama_a', 'rama_b'
        
        Returns:
            Presión en bar
        """
        with self._lock:
            if location == 'colector':
                return self.sensor_p_colector.read()
            elif location == 'rama_a':
                return self.sensor_p_rama_a.read()
            elif location == 'rama_b':
                return self.sensor_p_rama_b.read()
            else:
                raise ValueError(f"Ubicación desconocida: {location}")
    
    def read_temperature(self) -> float:
        """Lee temperatura del fluido."""
        with self._lock:
            return self.sensor_temperatura.read()
    
    # ========================================================================
    # API PÚBLICA - Escribir actuadores
    # ========================================================================
    
    def write_all_actuators(self, actuators: HardwareActuators) -> None:
        """
        Escribe todos los actuadores de una vez.
        
        Args:
            actuators: Valores de todos los actuadores
        """
        with self._lock:
            self.motor.write(actuators.motor_on)
            self.valve_proporcional.write(actuators.valve_prop_ma)
            self.valve_rama_a.write(actuators.valve_rama_a_open)
            self.valve_rama_b.write(actuators.valve_rama_b_open)
    
    def set_motor(self, state: bool) -> None:
        """Enciende/apaga el motor."""
        with self._lock:
            self.motor.write(state)
    
    def set_valve_proportional(self, command_ma: float) -> None:
        """Establece comando de válvula proporcional (4-20 mA)."""
        with self._lock:
            self.valve_proporcional.write(command_ma)
    
    def set_valve_onoff(self, branch: str, state: bool) -> None:
        """
        Abre/cierra válvula ON/OFF de una rama.
        
        Args:
            branch: 'rama_a', 'rama_b', '1', '2', etc.
            state: True=abierta, False=cerrada
        """
        with self._lock:
            print(f"  [HARDWARE] set_valve_onoff: branch='{branch}' (tipo: {type(branch)}), state={state}")
            
            # Mapear cualquier branch_id a rama física (escalable)
            if branch in ['rama_a', '1']:
                print(f"  [HARDWARE] Mapeando a rama_a")
                self.valve_rama_a.write(state)
                print(f"  [HARDWARE] ✓ Válvula rama_a = {state}")
            elif branch in ['rama_b', '2']:
                print(f"  [HARDWARE] Mapeando a rama_b")
                self.valve_rama_b.write(state)
                print(f"  [HARDWARE] ✓ Válvula rama_b = {state}")
            else:
                # Para futuras expansiones, mapear a ramas existentes
                try:
                    branch_num = int(branch) if branch.isdigit() else 1
                    if branch_num % 2 == 1:  # Impares van a rama_a
                        print(f"  [HARDWARE] Mapeando número {branch_num} (impar) a rama_a")
                        self.valve_rama_a.write(state)
                        print(f"  [HARDWARE] ✓ Válvula rama_a = {state}")
                    else:  # Pares van a rama_b
                        print(f"  [HARDWARE] Mapeando número {branch_num} (par) a rama_b")
                        self.valve_rama_b.write(state)
                        print(f"  [HARDWARE] ✓ Válvula rama_b = {state}")
                except (ValueError, TypeError):
                    # Fallback a rama_a si no se puede mapear
                    print(f"  [HARDWARE] Fallback a rama_a para branch='{branch}'")
                    self.valve_rama_a.write(state)
                    print(f"  [HARDWARE] ✓ Válvula rama_a = {state}")
    
    def get_actuator_states(self) -> HardwareActuators:
        """Obtiene el estado actual de todos los actuadores."""
        with self._lock:
            return HardwareActuators(
                motor_on=self.motor.get_current_value(),
                valve_prop_ma=self.valve_proporcional.get_current_value(),
                valve_rama_a_open=self.valve_rama_a.get_current_value(),
                valve_rama_b_open=self.valve_rama_b.get_current_value(),
                timestamp=time.time()
            )
    
    # ========================================================================
    # UTILIDADES PARA TESTING
    # ========================================================================
    
    def inject_pressure(self, location: str, value: float) -> None:
        """Inyecta una presión directamente (para testing)."""
        with self._lock:
            if location == 'colector':
                self.sensor_p_colector.set_pressure(value)
            elif location == 'rama_a':
                self.sensor_p_rama_a.set_pressure(value)
            elif location == 'rama_b':
                self.sensor_p_rama_b.set_pressure(value)
    
    def simulate_blackout(self) -> None:
        """Simula un blackout (apaga motor, válvulas vuelven a NC)."""
        with self._lock:
            self.motor.write(False)
            self.valve_proporcional.write(VALVE_PROP_MIN_MA)  # Abierta (NC invertida)
            self.valve_rama_a.write(False)  # Cerradas (NC)
            self.valve_rama_b.write(False)
    
    def get_debug_info(self) -> Dict[str, Any]:
        """Obtiene información de debug del hardware."""
        sensors = self.read_all_sensors()
        actuators = self.get_actuator_states()
        
        return {
            'sensors': {
                'p_colector': sensors.p_colector,
                'p_rama_a': sensors.p_rama_a,
                'p_rama_b': sensors.p_rama_b,
                'temperatura': sensors.temperatura
            },
            'actuators': {
                'motor': 'ON' if actuators.motor_on else 'OFF',
                'valve_prop_ma': actuators.valve_prop_ma,
                'valve_prop_pct': self.valve_proporcional.get_opening_percent(),
                'valve_rama_a': 'ABIERTA' if actuators.valve_rama_a_open else 'CERRADA',
                'valve_rama_b': 'ABIERTA' if actuators.valve_rama_b_open else 'CERRADA'
            },
            'motor_uptime': self.motor.get_uptime() if self.motor.is_on() else 0,
            'motor_ready': self.motor.is_ready()
        }
    
    def __repr__(self) -> str:
        sensors = self.read_all_sensors()
        return (
            f"MockHardwareManager("
            f"P_col={sensors.p_colector:.1f}bar, "
            f"P_A={sensors.p_rama_a:.1f}bar, "
            f"P_B={sensors.p_rama_b:.1f}bar, "
            f"T={sensors.temperatura:.1f}°C, "
            f"Motor={'ON' if self.motor.is_on() else 'OFF'})"
        )


# ============================================================================
# FACTORY FUNCTION
# ============================================================================

def create_mock_hardware(start_simulator: bool = True) -> MockHardwareManager:
    """
    Factory function para crear hardware mock preconfigurado.
    
    Args:
        start_simulator: Si True, inicia el simulador físico automáticamente
    
    Returns:
        Instancia de MockHardwareManager
    """
    hw = MockHardwareManager()
    
    if start_simulator:
        hw.start_simulator()
    
    return hw


# ============================================================================
# EJEMPLO DE USO
# ============================================================================

if __name__ == '__main__':
    print("=" * 70)
    print("HARDWARE MOCK - BANCO DE PRUEBAS HIDRÁULICO")
    print("=" * 70)
    
    # Crear hardware mock
    hw = create_mock_hardware(start_simulator=True)
    
    print(f"\n✓ {hw}")
    print("\n📊 Simulando presurización del colector...")
    print("-" * 70)
    
    # Encender motor y cerrar válvula (presurizar)
    hw.set_motor(True)
    hw.set_valve_proportional(7.0)  # mA (medianamente cerrada)
    
    # Observar presión subiendo
    for i in range(15):
        time.sleep(1)
        sensors = hw.read_all_sensors()
        actuators = hw.get_actuator_states()
        
        print(
            f"T+{i+1:2d}s: "
            f"P_col={sensors.p_colector:5.1f}bar, "
            f"T={sensors.temperatura:4.1f}°C, "
            f"Motor={actuators.motor_on}, "
            f"Válv={actuators.valve_prop_ma:.1f}mA"
        )
    
    print("\n✓ Simulación completada")
    print(f"\n{hw}")
    
    # Detener simulador
    hw.stop_simulator()
    print("\n" + "=" * 70)


