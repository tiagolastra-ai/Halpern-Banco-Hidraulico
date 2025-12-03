"""
Gestor de Recurso Colector - Cola FIFO
========================================

Gestiona el acceso exclusivo al colector (motor + válvula proporcional).
Implementa una cola FIFO para tests que necesitan presurizar.

Copia desde main_simple.py líneas 154-230
"""


class ColectorResourceManager:
    """
    Gestiona el acceso exclusivo al colector (motor + válvula proporcional).
    Implementa una cola FIFO para tests que necesitan presurizar.
    """
    
    def __init__(self):
        self.current_owner = None  # test_id que actualmente usa el colector
        self.queue = []  # Cola de test_ids esperando
        self.last_pressure = 0  # Última presión del colector
    
    def request_colector(self, test_id: str, purpose: str) -> bool:
        """
        Solicita acceso al colector.
        
        Args:
            test_id: ID del test solicitante
            purpose: 'pressurizing', 'repressurizing', 'completion', o 'aborting'
        
        Returns:
            True si obtiene acceso inmediato, False si debe esperar
        """
        if self.current_owner is None:
            # Colector libre, otorgar acceso
            self.current_owner = test_id
            print(f"[COLECTOR] ✓ Acceso otorgado a {test_id} ({purpose})")
            return True
        elif self.current_owner == test_id:
            # Ya es dueño, permitir
            return True
        else:
            # Ocupado, agregar a cola si no está ya
            if test_id not in self.queue:
                self.queue.append(test_id)
                position = len(self.queue)
                print(f"[COLECTOR] ⏳ {test_id} en espera (posición {position} en cola, dueño actual: {self.current_owner})")
            return False
    
    def release_colector(self, test_id: str):
        """Libera el colector y asigna al siguiente en cola."""
        if self.current_owner == test_id:
            self.current_owner = None
            print(f"[COLECTOR] ✓ Liberado por {test_id}")
            
            # Asignar al siguiente en cola
            if self.queue:
                next_test = self.queue.pop(0)
                self.current_owner = next_test
                print(f"[COLECTOR] → Acceso otorgado a {next_test} (desde cola)")
    
    def is_available_for(self, test_id: str) -> bool:
        """Verifica si el colector está disponible para este test."""
        return self.current_owner == test_id
    
    def has_pending_requests(self) -> bool:
        """Verifica si hay tests esperando en la cola."""
        return len(self.queue) > 0
    
    def get_queue_position(self, test_id: str) -> int:
        """Retorna la posición en cola (0 = no está en cola)."""
        try:
            return self.queue.index(test_id) + 1
        except ValueError:
            return 0
    
    def remove_from_queue(self, test_id: str):
        """Remueve un test de la cola (si se aborta, por ejemplo)."""
        if test_id in self.queue:
            self.queue.remove(test_id)
            print(f"[COLECTOR] ✗ {test_id} removido de cola")
        if self.current_owner == test_id:
            self.release_colector(test_id)














