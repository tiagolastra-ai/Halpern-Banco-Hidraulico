"""
Cronómetro para Tests Hidráulicos
==================================

Maneja el tiempo transcurrido desde el inicio del ensayo hasta su finalización.
El controlador es responsable de calcular y actualizar el cronómetro del test.

Características:
- Encapsula el estado del cronómetro (start_time, paused_time, final_time)
- Formatea el tiempo para visualización en HMI (MM:SS)
- Soporta serialización para recovery/blackout
- Método helper para actualizar test_info directamente

Autor: Sistema de Control Banco Halpern
Versión: 1.0
Fecha: Octubre 2024
"""

import time
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class TestTimer:
    """
    Cronómetro para tests hidráulicos.
    
    Maneja el tiempo transcurrido desde el inicio del ensayo hasta su finalización.
    El controlador es responsable de calcular y actualizar el cronómetro del test.
    
    Uso:
        timer = TestTimer()
        timer.start()
        elapsed = timer.get_elapsed_seconds()
        formatted = timer.get_formatted()
        timer.update_test_info(test_info)
    """
    
    start_time: Optional[float] = None
    paused_time: float = 0.0
    final_time: Optional[float] = None
    is_paused: bool = False
    
    def start(self) -> None:
        """Inicia el cronómetro."""
        if self.start_time is None:
            self.start_time = time.time()
            self.paused_time = 0.0
            self.is_paused = False
    
    def pause(self) -> None:
        """Pausa el cronómetro (útil para represurizaciones)."""
        if self.start_time and not self.is_paused:
            self.paused_time += time.time() - self.start_time
            self.start_time = None
            self.is_paused = True
    
    def resume(self) -> None:
        """Reanuda el cronómetro."""
        if self.is_paused:
            self.start_time = time.time()
            self.is_paused = False
    
    def get_elapsed_seconds(self) -> float:
        """
        Retorna segundos transcurridos.
        
        Returns:
            Tiempo transcurrido en segundos. Si el timer está detenido,
            retorna el tiempo final guardado.
        """
        if self.final_time is not None:
            return self.final_time
        
        if self.start_time is None:
            return self.paused_time
        
        if self.is_paused:
            return self.paused_time
        
        return self.paused_time + (time.time() - self.start_time)
    
    def get_formatted(self) -> str:
        """
        Retorna tiempo formateado MM:SS.
        
        Returns:
            String formateado "MM:SS" o "--" si no hay tiempo transcurrido.
        """
        elapsed = self.get_elapsed_seconds()
        if elapsed <= 0:
            return '--'
        minutes = int(elapsed // 60)
        seconds = int(elapsed % 60)
        return f"{minutes:02d}:{seconds:02d}"
    
    def stop(self) -> float:
        """
        Detiene el cronómetro y retorna tiempo final.
        
        Returns:
            Tiempo final en segundos.
        """
        final_time = self.get_elapsed_seconds()
        self.final_time = final_time
        self.start_time = None
        self.is_paused = False
        return final_time
    
    def reset(self) -> None:
        """Resetea el cronómetro completamente."""
        self.start_time = None
        self.paused_time = 0.0
        self.final_time = None
        self.is_paused = False
    
    def update_test_info(self, test_info: dict) -> None:
        """
        Actualiza test_info con los valores del timer.
        
        Helper para integrar fácilmente con el código existente.
        Actualiza los campos:
        - duration_seconds: tiempo transcurrido del cronómetro en segundos
        - elapsed_time_display: tiempo formateado MM:SS
        
        Args:
            test_info: Diccionario con información del test (se modifica in-place)
        """
        elapsed = self.get_elapsed_seconds()
        formatted = self.get_formatted()
        
        # ✅ duration_seconds ahora es el tiempo transcurrido del cronómetro
        test_info['duration_seconds'] = int(elapsed)
        test_info['elapsed_time_display'] = formatted
    
    def should_complete(self, duration_seconds: Optional[float]) -> bool:
        """
        Verifica si el test debe finalizarse por tiempo.
        
        Args:
            duration_seconds: Duración del test en segundos
            
        Returns:
            True si el tiempo transcurrido >= duración, False en caso contrario
        """
        if duration_seconds is None:
            return False
        
        elapsed = self.get_elapsed_seconds()
        return elapsed >= duration_seconds
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Serializa el timer para recovery/blackout.
        
        Returns:
            Diccionario con el estado del timer
        """
        return {
            'start_time': self.start_time,
            'paused_time': self.paused_time,
            'final_time': self.final_time,
            'is_paused': self.is_paused,
            'elapsed_seconds': self.get_elapsed_seconds(),
            'elapsed_display': self.get_formatted()
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TestTimer':
        """
        Deserializa el timer desde recovery/blackout.
        
        Args:
            data: Diccionario con el estado del timer
            
        Returns:
            Instancia de TestTimer restaurada
        """
        timer = cls()
        timer.start_time = data.get('start_time')
        timer.paused_time = data.get('paused_time', 0.0)
        timer.final_time = data.get('final_time')
        timer.is_paused = data.get('is_paused', False)
        return timer





