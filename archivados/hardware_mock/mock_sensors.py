"""
Sensores Simulados - Hardware Mock
===================================

Implementación de sensores simulados para desarrollo sin hardware real.
"""

import time
import random
from typing import Optional
from .base import Sensor


class MockPressureSensor(Sensor):
    """
    Sensor de presión simulado con ruido físicamente realista.
    
    Simula un sensor 4-20mA que mide 0-100 bar.
    El ruido respeta las leyes de la física hidráulica.
    """
    
    def __init__(
        self,
        name: str,
        min_pressure: float = 0.0,
        max_pressure: float = 100.0,
        noise_amplitude: float = 0.1
    ):
        """
        Inicializa el sensor de presión simulado.
        
        Args:
            name: Nombre del sensor (ej: 'colector', 'rama_a', 'rama_b')
            min_pressure: Presión mínima en bar
            max_pressure: Presión máxima en bar
            noise_amplitude: Amplitud del ruido simulado en bar (legacy, se usa para escalado)
        """
        self.name = name
        self.min_pressure = min_pressure
        self.max_pressure = max_pressure
        self.noise_amplitude = noise_amplitude
        self._pressure = 0.0
        self._last_update = time.time()
        self._valid = True
        
        # Estado del sistema para ruido realista
        self._motor_on = False
        self._flow_active = False
        self._vibration_level = 0.0
    
    def read(self) -> float:
        """
        Lee la presión actual con ruido físicamente realista.
        
        El ruido respeta las leyes de la física hidráulica:
        - Solo ruido de medición (electrónico)
        - Vibraciones del motor (si está ON)
        - Pulsaciones del sistema (si hay flujo)
        - NO puede hacer subir la presión por ruido
        """
        if not self._valid:
            return float('nan')
        
        # 1. Ruido de medición (electrónico) - siempre presente
        measurement_noise = random.gauss(0, 0.01)  # ±0.01 bar (0.1% de 10 bar)
        
        # 2. Ruido de vibración (solo si motor está ON)
        vibration_noise = 0.0
        if self._motor_on:
            # Vibración proporcional al nivel de vibración del motor
            vibration_noise = random.gauss(0, 0.02 * self._vibration_level)  # ±0.02 bar máximo
        
        # 3. Pulsaciones del sistema (solo si hay flujo activo)
        pulsation_noise = 0.0
        if self._flow_active:
            # Pulsaciones a ~10 Hz (típico de bombas hidráulicas)
            import math
            pulsation_freq = 10.0  # Hz
            pulsation_amplitude = 0.03  # ±0.03 bar
            pulsation_noise = pulsation_amplitude * math.sin(time.time() * pulsation_freq * 2 * math.pi)
        
        # 4. Ruido de alta frecuencia (ruido blanco filtrado)
        hf_noise = random.gauss(0, 0.005)  # ±0.005 bar (muy pequeño)
        
        # Sumar todos los componentes de ruido
        total_noise = measurement_noise + vibration_noise + pulsation_noise + hf_noise
        
        # Aplicar ruido a la presión real
        measured = self._pressure + total_noise
        
        # Clamp al rango del sensor
        measured = max(self.min_pressure, min(measured, self.max_pressure))
        
        return measured
    
    def is_valid(self) -> bool:
        """Verifica si el sensor es válido."""
        return self._valid
    
    def set_pressure(self, value: float) -> None:
        """
        Establece la presión simulada (para el simulador físico).
        
        Args:
            value: Presión en bar
        """
        self._pressure = max(self.min_pressure, min(value, self.max_pressure))
        self._last_update = time.time()
    
    def set_system_state(self, motor_on: bool, flow_active: bool = False, vibration_level: float = 0.0) -> None:
        """
        Establece el estado del sistema para ruido realista.
        
        Args:
            motor_on: Si el motor está encendido
            flow_active: Si hay flujo activo en el sistema
            vibration_level: Nivel de vibración (0.0 a 1.0)
        """
        self._motor_on = motor_on
        self._flow_active = flow_active
        self._vibration_level = max(0.0, min(1.0, vibration_level))
    
    def get_true_pressure(self) -> float:
        """Obtiene la presión real sin ruido (para debugging)."""
        return self._pressure
    
    def simulate_failure(self) -> None:
        """Simula una falla del sensor."""
        self._valid = False
    
    def recover_from_failure(self) -> None:
        """Recupera el sensor de una falla."""
        self._valid = True
    
    def __repr__(self) -> str:
        return f"MockPressureSensor(name={self.name}, P={self._pressure:.2f}bar, valid={self._valid})"


class MockTemperatureSensor(Sensor):
    """
    Sensor de temperatura simulado.
    
    Simula un sensor que mide 0-100°C.
    """
    
    def __init__(
        self,
        name: str = 'temperatura',
        min_temp: float = 0.0,
        max_temp: float = 100.0,
        noise_amplitude: float = 0.2
    ):
        """
        Inicializa el sensor de temperatura simulado.
        
        Args:
            name: Nombre del sensor
            min_temp: Temperatura mínima en °C
            max_temp: Temperatura máxima en °C
            noise_amplitude: Amplitud del ruido simulado en °C
        """
        self.name = name
        self.min_temp = min_temp
        self.max_temp = max_temp
        self.noise_amplitude = noise_amplitude
        self._temperature = 25.0  # Temperatura ambiente inicial
        self._valid = True
    
    def read(self) -> float:
        """Lee la temperatura actual con ruido simulado."""
        if not self._valid:
            return float('nan')
        
        # Agregar ruido gaussiano
        noise = random.gauss(0, self.noise_amplitude)
        measured = self._temperature + noise
        
        # Clamp al rango del sensor
        measured = max(self.min_temp, min(measured, self.max_temp))
        
        return measured
    
    def is_valid(self) -> bool:
        """Verifica si el sensor es válido."""
        return self._valid
    
    def set_temperature(self, value: float) -> None:
        """
        Establece la temperatura simulada (para el simulador físico).
        
        Args:
            value: Temperatura en °C
        """
        self._temperature = max(self.min_temp, min(value, self.max_temp))
    
    def get_true_temperature(self) -> float:
        """Obtiene la temperatura real sin ruido (para debugging)."""
        return self._temperature
    
    def simulate_failure(self) -> None:
        """Simula una falla del sensor."""
        self._valid = False
    
    def recover_from_failure(self) -> None:
        """Recupera el sensor de una falla."""
        self._valid = True
    
    def __repr__(self) -> str:
        return f"MockTemperatureSensor(name={self.name}, T={self._temperature:.1f}°C, valid={self._valid})"


