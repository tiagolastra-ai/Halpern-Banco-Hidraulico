"""
TestStateMachine - Máquina de Estados para Tests
=================================================

Implementación orientada a objetos de la máquina de estados centralizada para cada test.
Un objeto de esta clase por test activo.

Contextos simplificados (solo 4 valores):
- 'initial': Presurización inicial del test
- 'repressurizing': Represurización durante test_running
- 'completing': Finalización por tiempo
- 'aborting': Aborto solicitado
"""

import time
import logging
from typing import Optional, Dict, Any
from datetime import datetime

from src.config import (
    INITIAL_PRESSURIZE_RAMP_TIME_S,
    DEPRESSURIZE_RAMP_TIME_S,
    REPRESSURIZE_RAMP_TIME_S,
    REPRESS_PREVENTIVE_PERCENT,
)
from src.controllers.test_timer import TestTimer
from src.utils.ramp_utils import presurize_ramp
from src.utils.test_helpers import get_planned_duration_seconds
from src.poo.helpers import custom_depressurize_ramp
from src.persistence.dual_storage import DualStorageManager
from src.persistence.data_manager import DataManager
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData
from src.poo.helpers import get_adaptive_tolerance, map_branch_id_to_hardware
from src.poo.colector_manager import ColectorResourceManager
from src.poo.shared_system_state import SharedSystemState
from src.utils.logging_utils import create_print_wrapper

logger = logging.getLogger(__name__)
print = create_print_wrapper(logger)


class TestStateMachine:
    """
    Máquina de estados centralizada para un test individual.
    Encapsula toda la lógica de control del test.
    """
    
    # Contextos válidos (simplificados)
    CONTEXT_INITIAL = 'initial'
    CONTEXT_REPRESSURIZING = 'repressurizing'
    CONTEXT_COMPLETING = 'completing'
    CONTEXT_ABORTING = 'aborting'
    
    # Estados de la máquina
    STATE_STARTING = 'starting'
    STATE_WAITING_FOR_COLECTOR = 'waiting_for_colector'
    STATE_PRESSURIZING_COLECTOR = 'pressurizing_colector'
    STATE_FINE_TUNING = 'fine_tuning'
    STATE_HOLDING = 'holding'
    STATE_DEPRESSURIZING_COLECTOR = 'depressurizing_colector'
    STATE_REPRESSURIZING = 'repressurizing'
    STATE_EQUILIBRATING = 'equilibrating'
    STATE_TEST_RUNNING = 'test_running'
    STATE_COMPLETED_CLEANUP = 'completed_cleanup'
    STATE_ABORTED_CLEANUP = 'aborted_cleanup'
    STATE_ERROR = 'error'
    MAX_HARDWARE_FAULT_RETRIES = 5
    VALID_CONTEXTS = {CONTEXT_INITIAL, CONTEXT_REPRESSURIZING, CONTEXT_COMPLETING, CONTEXT_ABORTING}
    
    def __init__(
        self,
        # Atributos del payload (completos)
        test_id: str,
        branch_id: str,
        setpoint_bar: float,
        operator: str = 'Unknown',
        test_type: str = '6m',
        unit: str = 'bar',
        pe_bar: float = 0.0,
        pn_bar: float = 0.0,
        alpha: Optional[float] = None,
        planned_duration_seconds: Optional[int] = None,  # Duración planificada del test
        mode: str = 'automatico',
        # Campos HMI-only (opcionales)
        diameter_mm: Optional[float] = None,
        thickness_mm: Optional[float] = None,
        designacion_tubo: Optional[str] = None,
        nro_lote: Optional[str] = None,
        # Atributo adicional
        hardware_type: str = 'real',  # 'real' o 'simulated'
        # Referencias a servicios
        hardware=None,
        colector_manager: Optional[ColectorResourceManager] = None,
        storage_manager: Optional[DualStorageManager] = None,
        data_manager: Optional[DataManager] = None,
        ramp_controller=None,
        shared_state: Optional[SharedSystemState] = None,
    ):
        """
        Inicializa la máquina de estados para un test.
        
        Args:
            test_id: ID único del test
            branch_id: ID de la rama ('rama_a', 'rama_b', '1', '2', etc.)
            setpoint_bar: Presión objetivo en bar
            operator: Nombre del operario
            test_type: Tipo de test ('6m', '1h', '1000h', 'custom')
            unit: Unidad de presión ('bar', 'Pa', 'MPa')
            pe_bar: Presión de ensayo en bar
            pn_bar: Presión nominal en bar
            alpha: Coeficiente α de la norma
            planned_duration_seconds: Duración planificada del test en segundos
            mode: Modo del test ('test' o 'simulation')
            diameter_mm: Diámetro del tubo en mm (opcional)
            thickness_mm: Espesor del tubo en mm (opcional)
            designacion_tubo: Designación del tubo (opcional)
            nro_lote: Número de lote (opcional)
            hardware_type: Tipo de hardware ('real' o 'simulated')
            hardware: Instancia del hardware manager
            colector_manager: Gestor de cola del colector
            storage_manager: Gestor de almacenamiento dual
            data_manager: Gestor de datos con deadband
            ramp_controller: Controlador de rampa (opcional)
            shared_state: Estado compartido del sistema (colector, temperatura, etc.)
        """
        # Atributos del payload (todos los campos)
        self.test_id = test_id
        self.branch_id = branch_id
        self.setpoint_bar = setpoint_bar
        self.operator = operator
        self.test_type = test_type
        self.unit = unit
        self.pe_bar = pe_bar
        self.pn_bar = pn_bar
        self.alpha = alpha
        # Duración planificada (para saber cuándo finalizar)
        self.planned_duration_seconds = planned_duration_seconds
        # Si no se proporciona, calcular desde test_type
        if self.planned_duration_seconds is None:
            self.planned_duration_seconds = get_planned_duration_seconds(test_type)
        self.mode = mode
        
        # Campos HMI-only (opcionales)
        self.diameter_mm = diameter_mm
        self.thickness_mm = thickness_mm
        self.designacion_tubo = designacion_tubo
        self.nro_lote = nro_lote
        
        # Atributo adicional
        self.hardware_type = hardware_type
        
        # Referencias a servicios
        self.hardware = hardware
        self.colector_manager = colector_manager
        self.storage_manager = storage_manager
        self.data_manager = data_manager
        self.ramp_controller = ramp_controller
        self.shared_state = shared_state  # Estado compartido del sistema
        
        # Estado y control
        self.state = self.STATE_STARTING
        self.timer = TestTimer()
        
        # Contexto UNIFICADO (solo 4 valores posibles)
        self.context: Optional[str] = None
        
        # Variables de estado internas
        self.pressure_bar = 0.0  # Presión de la rama
        self.temperature = 0.0  # Temperatura (leída de shared_state)
        self.start_time = time.time()
        self.test_start_time: Optional[float] = None  # Inicio del cronómetro
        
        # Variables de RAMPA (para control gradual de válvula)
        self.ramp_start_time: Optional[float] = None
        self.ramp_target: Optional[float] = None
        self.ramp_valve_ma = 4.0  # Posición inicial: válvula abierta
        self.ramp_rate: Optional[float] = None  # Velocidad de cambio en mA/s
        
        # Variables de fine_tuning
        self.fine_tune_iterations = 0
        self.fine_tune_last_adjust: Optional[float] = None
        
        # Variables de holding
        self.time_in_band_start: Optional[float] = None
        
        # Contadores y flags
        self.repress_count = 0
        self.blackout_events = 0
        self.saved_events: set = set()
        self.wait_purpose: Optional[str] = None
        self.wait_start: Optional[float] = None
        self._completion_detected = False  # Flag para evitar loop infinito en _check_duration_completion
        self.last_hardware_fault: Optional[Exception] = None
        self.hardware_fault_count: int = 0
        self.last_unexpected_exception: Optional[Exception] = None
        
        # Variables específicas de estados
        self.equilibrating_start: Optional[float] = None
        self.valve_opened = False  # Para equilibrating
        
        # Variables para repressurizing (fase de ajuste fino)
        self.repress_fase2_start: Optional[float] = None
        self.repress_target_final: Optional[float] = None
        self.repress_fase2_valve_start: Optional[float] = None
        self.repress_fase2_last_adjust: Optional[float] = None
        self.repress_fine_last: Optional[float] = None
        self.repress_fine_iterations: int = 0
        self.repress_rate: Optional[float] = None
    
    def update(self, iteration: int) -> None:
        """
        Actualiza el estado de la máquina. Se llama una vez por iteración del loop principal.
        
        Args:
            iteration: Número de iteración actual del loop
        """
        # 1. Verificar finalización por tiempo
        if self._check_duration_completion():
            return  # Test completado por tiempo, ya transicionó a waiting_for_colector
        
        # 2. Actualizar datos de sensores
        self._update_sensor_data()
        
        # 3. Guardar datos según deadband
        self._save_data_if_needed()
        
        # 4. Delegar al método del estado actual
        state_method = getattr(self, f'_handle_{self.state}', None)
        if state_method:
            try:
                state_method(iteration)
                # Si la ejecución fue exitosa, resetear contador de fallos
                if self.hardware_fault_count:
                    self.hardware_fault_count = 0
            except (IOError, OSError) as e:
                print(f"  [HW-FAULT] {self.test_id}: error en estado {self.state}: {e}")
                self.handle_hardware_fault(e)
            except Exception as e:
                print(f"  [ERROR] {self.test_id}: excepción inesperada en estado {self.state}: {e}")
                self.handle_unexpected_exception(e)
        else:
            print(f"  [ERROR] {self.test_id}: Estado desconocido '{self.state}'")
            self._handle_unknown_state()
    
    def handle_hardware_fault(self, error: Exception) -> None:
        """Maneja fallos de hardware repetidos y fuerza regreso a waiting_for_colector tras varios intentos."""
        self.last_hardware_fault = error
        self.hardware_fault_count += 1

        purpose_map = {
            self.CONTEXT_INITIAL: 'pressurizing',
            self.CONTEXT_REPRESSURIZING: 'repressurizing',
            self.CONTEXT_COMPLETING: 'completing',
            self.CONTEXT_ABORTING: 'aborting',
        }
        fallback_purpose = self.wait_purpose or 'pressurizing'
        purpose = purpose_map.get(self.context, fallback_purpose)

        print(
            f"  [HW-FAULT] {self.test_id}: intento "
            f"{self.hardware_fault_count}/{self.MAX_HARDWARE_FAULT_RETRIES} "
            f"en estado {self.state}"
        )

        if self.hardware_fault_count >= self.MAX_HARDWARE_FAULT_RETRIES:
            print(
                f"  [HW-FAULT] {self.test_id}: máximo de reintentos alcanzado. "
                "Liberando colector y volviendo a waiting_for_colector."
            )

            if self.colector_manager:
                if hasattr(self.colector_manager, 'current_owner') and self.colector_manager.current_owner == self.test_id:
                    self.colector_manager.release_colector(self.test_id)
                # Reinsertar a la cola para nuevo intento
                self.colector_manager.request_colector(self.test_id, purpose)

            self._transition_to_waiting_for_colector(purpose)
            self.hardware_fault_count = 0
        else:
            # Pequeño backoff antes del próximo ciclo
            time.sleep(0.05)

    def handle_unexpected_exception(self, error: Exception) -> None:
        """Registra excepciones inesperadas y transiciona a estado de error."""
        self.last_unexpected_exception = error
        print(f"  [ERROR] {self.test_id}: transicionando a estado ERROR por excepción inesperada.")
        self._transition_to(self.STATE_ERROR)

    def to_dict(self) -> Dict[str, Any]:
        """
        Convierte el estado de la máquina a un diccionario para compatibilidad con HMI.
        Debe incluir TODOS los campos del payload.
        
        Returns:
            Diccionario con todos los campos del payload + estado actual
        """
        # Obtener tiempo transcurrido del cronómetro
        # ✅ Usar get_elapsed_seconds() que maneja tanto timer activo como detenido (final_time)
        timer = self.timer
        if timer:
            duration_seconds = timer.get_elapsed_seconds()  # Maneja start_time y final_time
            elapsed_time_display = timer.get_formatted()
        else:
            duration_seconds = 0
            elapsed_time_display = '--'
        
        return {
            # Campos del payload (todos)
            'test_id': self.test_id,
            'branch_id': self.branch_id,
            'operator': self.operator,
            'test_type': self.test_type,
            'unit': self.unit,
            'setpoint_bar': self.setpoint_bar,
            'pe_bar': self.pe_bar,
            'pn_bar': self.pn_bar,
            'alpha': self.alpha,
            # ✅ duration_seconds ahora es el tiempo transcurrido del cronómetro
            'duration_seconds': int(duration_seconds),
            'mode': self.mode,
            # Campos HMI-only
            'diameter_mm': self.diameter_mm,
            'thickness_mm': self.thickness_mm,
            'designacion_tubo': self.designacion_tubo,
            'nro_lote': self.nro_lote,
            # Estado actual
            'state': self.state,
            'context': self.context,
            # Datos de sensores
            'pressure_bar': self.pressure_bar,
            'temperature': self.temperature,
            # Tiempos simplificados
            'elapsed_time_display': elapsed_time_display,
            # Contadores
            'repress_count': self.repress_count,
            'blackout_events': self.blackout_events,
            # Flags
            'wait_purpose': self.wait_purpose,
        }
    
    def abort(self) -> None:
        """
        Método público para abortar el test.
        Transiciona a waiting_for_colector con propósito 'aborting'.
        """
        if self.state in [self.STATE_COMPLETED_CLEANUP, self.STATE_ABORTED_CLEANUP]:
            print(f"  [WARNING] {self.test_id}: Test ya finalizado, no se puede abortar")
            return
        
        print(f"  [ABORT] {self.test_id}: Abortando test...")
        
        # Solicitar acceso al colector para aborto
        if self.colector_manager:
            self.colector_manager.request_colector(self.test_id, 'aborting')
        
        # Transicionar a waiting_for_colector
        self._transition_to_waiting_for_colector('aborting')
        
        # Detener cronómetro si está activo (preservar tiempo transcurrido)
        if self.timer and self.timer.start_time:
            # Detener el timer y preservar el tiempo transcurrido
            final_time = self.timer.stop()
            formatted = self.timer.get_formatted()
            print(f"  [TIMER] {self.test_id}: Test abortado - Cronómetro detenido (tiempo transcurrido: {formatted})")
    
    # ========== MÉTODOS DE ESTADOS (placeholder - se implementarán después) ==========
    
    def _handle_starting(self, iteration: int) -> None:
        """
        Estado: starting → siempre transiciona a waiting_for_colector.
        
        Equivalente a main_simple.py líneas 690-696
        """
        # Solicitar acceso al colector para presurización inicial
        if self.colector_manager:
            self.colector_manager.request_colector(self.test_id, 'pressurizing')
        
        # Transicionar a waiting_for_colector
        self._transition_to_waiting_for_colector('pressurizing')
        print(f"  [TEST] {self.test_id}: Solicitando colector para presurización inicial...")
    
    def _handle_waiting_for_colector(self, iteration: int) -> None:
        """
        Estado: waiting_for_colector - Espera acceso al colector.
        
        Maneja propósitos: 'pressurizing', 'repressurizing', 'completing', 'aborting'
        Cuando obtiene acceso, transiciona según el propósito.
        
        Equivalente a main_simple_prueba1.py líneas 639-682
        """
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        # Nota: Solo verificar si el propósito es 'pressurizing' o 'repressurizing'
        # (no para 'completing' o 'aborting' que ya son procesos de finalización)
        if self.wait_purpose in ['pressurizing', 'repressurizing']:
            if self._check_duration_completion():
                return
        
        # Verificar si ahora tiene acceso
        if not self.colector_manager or not self.colector_manager.is_available_for(self.test_id):
            # Seguir esperando, log cada 10s
            if self.wait_start:
                wait_time = time.time() - self.wait_start
                if int(wait_time) % 10 == 0 and wait_time > 0:
                    position = self.colector_manager.get_queue_position(self.test_id) if self.colector_manager else 0
                    current_owner = self.colector_manager.current_owner if self.colector_manager and hasattr(self.colector_manager, 'current_owner') else 'N/A'
                    is_available = self.colector_manager.is_available_for(self.test_id) if self.colector_manager else False
                    print(f"  [DEBUG] {self.test_id}: Esperando colector - current_owner={current_owner}, test_id={self.test_id}, is_available={is_available}, propósito={self.wait_purpose}, posición={position}, tiempo={wait_time:.0f}s")
            # print(f"  [WAIT] {self.test_id}: Esperando colector ({wait_time:.0f}s, posición {position})")
            return
        
        # Acceso otorgado
        wait_time = time.time() - self.wait_start if self.wait_start else 0
        purpose = self.wait_purpose or 'pressurizing'
        
        print(f"  [TEST] {self.test_id}: Acceso al colector obtenido después de {wait_time:.1f}s")
        
        # Guardar evento de salida
        self._save_waiting_event_exit(purpose, wait_time)
        
        # Transicionar según propósito (SIEMPRE pasar por waiting_for_colector primero)
        if purpose == 'pressurizing':
            self._transition_to_initial_pressurizing()
        elif purpose == 'repressurizing':
            self._transition_to_repressurizing()
        elif purpose == 'completing':
            # Completion: transicionar a pressurizing con contexto 'completing'
            self._transition_to(self.STATE_PRESSURIZING_COLECTOR, self.CONTEXT_COMPLETING)
            self._init_pressurizing_for_finalization(self.CONTEXT_COMPLETING)
        elif purpose == 'aborting':
            # Aborting: transicionar a pressurizing con contexto 'aborting'
            self._transition_to(self.STATE_PRESSURIZING_COLECTOR, self.CONTEXT_ABORTING)
            self._init_pressurizing_for_finalization(self.CONTEXT_ABORTING)
    
    def _handle_pressurizing_colector(self, iteration: int) -> None:
        """
        Estado: pressurizing_colector - Maneja múltiples contextos.
        
        Contextos: 'initial', 'repressurizing', 'completing', 'aborting'
        Delega a helpers según el contexto.
        
        Equivalente a main_simple.py líneas 773-973
        """
        # Verificar acceso al colector
        if not self.colector_manager or not self.colector_manager.is_available_for(self.test_id):
            # Perdió acceso, volver a espera
            wait_purpose_map = {
                self.CONTEXT_INITIAL: 'pressurizing',
                self.CONTEXT_REPRESSURIZING: 'repressurizing',
                self.CONTEXT_COMPLETING: 'completing',
                self.CONTEXT_ABORTING: 'aborting',
            }
            purpose = wait_purpose_map.get(self.context, 'pressurizing')
            self._transition_to_waiting_for_colector(purpose)
            print(f"  [ERROR] {self.test_id}: Perdió acceso al colector, volviendo a cola")
            return
        
        # Inicializar rampa si es primera vez
        ramp_just_started = False
        if self.ramp_start_time is None:
            self.ramp_start_time = time.time()
            ramp_just_started = True
            if self.ramp_valve_ma == 4.0:  # Solo si no fue inicializado antes
                self.ramp_valve_ma = 4.0
        
        # Delegar según contexto
        if self.context == self.CONTEXT_INITIAL:
            self._handle_pressurizing_initial(iteration, ramp_just_started)
        elif self.context == self.CONTEXT_REPRESSURIZING:
            self._handle_pressurizing_repressurizing(iteration, ramp_just_started)
        elif self.context == self.CONTEXT_COMPLETING:
            self._handle_pressurizing_finalization(iteration, ramp_just_started)
        elif self.context == self.CONTEXT_ABORTING:
            self._handle_pressurizing_finalization(iteration, ramp_just_started)
        else:
            print(f"  [ERROR] {self.test_id}: Contexto inválido en pressurizing: {self.context}")
    
    def _handle_pressurizing_initial(self, iteration: int, ramp_just_started: bool) -> None:
        """
        Helper: presurización inicial (rama abierta, target setpoint*1.015).
        
        Equivalente a main_simple.py líneas 797-910
        """
        if not self.hardware:
            return
        
        # Configuración para presurización inicial
        branch_open = True
        ramp_time = INITIAL_PRESSURIZE_RAMP_TIME_S
        
        # Asegurar que ramp_target está definido
        if self.ramp_target is None:
            self.ramp_target = self.setpoint_bar * 1.015  # +1.5%
        
        # Usar presión de rama
        p_measure = self.pressure_bar
        target_p = self.ramp_target
        error = target_p - p_measure
        tolerance = get_adaptive_tolerance(self.setpoint_bar)
        
        # Log inicial cuando empieza
        if ramp_just_started:
            print(f"  [RAMP] 🚀 Iniciando presurización inicial: P={p_measure:.2f}bar (target: {target_p:.2f}bar)")
        
        # Calcular rampa
        if self.ramp_start_time:
            ramp_elapsed = time.time() - self.ramp_start_time
            valve_ma = presurize_ramp(ramp_elapsed, ramp_time)
            self.ramp_valve_ma = valve_ma
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            # if int(ramp_elapsed) % 5 == 0 and ramp_elapsed >= 5.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(
            #         f"  [RAMP] t={ramp_elapsed:.1f}s, "
            #         f"P={p_measure:.2f}bar (target={target_p:.2f}), "
            #         f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
            #         f"err={error:+.2f}bar"
            #     )
            
            # Verificar completado
            if p_measure >= target_p - tolerance:
                print(f"  [RAMP] ✓ Alcanzó setpoint: P={p_measure:.2f}bar, valve={valve_ma:.1f}mA → FINE_TUNE")
                self._transition_to(self.STATE_FINE_TUNING, self.CONTEXT_INITIAL)
                self.fine_tune_iterations = 0
                self.fine_tune_last_adjust = time.time()
                self.time_in_band_start = None
                # Inicializar ramp_rate si no está
                if self.ramp_rate is None:
                    self.ramp_rate = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
            elif ramp_elapsed > (ramp_time + 5):  # Timeout
                if error > 2.0:
                    print(f"  [RAMP] ✗ Timeout: P={p_measure:.2f}bar < target={target_p:.2f}bar (error={error:.2f}bar)")
                    self._transition_to(self.STATE_ERROR)
                else:
                    # Cerca del target, pasar a ajuste fino
                    print(f"  [RAMP] Rampa completa ({ramp_elapsed:.1f}s), pasando a ajuste fino")
                    self._transition_to(self.STATE_FINE_TUNING, self.CONTEXT_INITIAL)
                    self.fine_tune_iterations = 0
                    self.fine_tune_last_adjust = time.time()
                    if self.ramp_rate is None:
                        self.ramp_rate = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
    
    def _handle_pressurizing_repressurizing(self, iteration: int, ramp_just_started: bool) -> None:
        """
        Helper: presurización para represurización (rama cerrada, igualar presión de rama).
        
        Equivalente a main_simple.py líneas 822-924 (repress_phase1)
        """
        if not self.hardware or not self.shared_state:
            return
        
        # Configuración: rama cerrada, igualar presión de rama
        # ✅ CORRECCIÓN: Usar REPRESSURIZE_RAMP_TIME_S (60s) en lugar de INITIAL_PRESSURIZE_RAMP_TIME_S (90s)
        ramp_time = REPRESSURIZE_RAMP_TIME_S
        
        # Leer presiones
        p_colector = self.shared_state.p_colector
        p_rama = self.pressure_bar
        
        # Log inicial cuando empieza
        if ramp_just_started:
            print(f"  [REPRESS] 🔄 Iniciando presurización colector: P_col={p_colector:.2f}bar (target: igualar P_rama={p_rama:.2f}bar)")
        
        # Asegurar que ramp_target está definido (presión actual de rama)
        if self.ramp_target is None:
            self.ramp_target = p_rama
        
        # ✅ Guardar variables necesarias para fase 2 (equivalente a main_simple_prueba1.py líneas 995-998)
        if self.repress_target_final is None:
            self.repress_target_final = self.setpoint_bar * 1.01  # Target final (+1%)
        if self.repress_rate is None:
            self.repress_rate = (20.0 - 4.0) / REPRESSURIZE_RAMP_TIME_S  # 16mA / 60s
        
        target_p = self.ramp_target
        pressure_diff = abs(p_colector - target_p)
        tolerance = 0.5  # ±0.5 bar
        
        # Calcular rampa
        if self.ramp_start_time:
            ramp_elapsed = time.time() - self.ramp_start_time
            valve_ma = presurize_ramp(ramp_elapsed, ramp_time)
            self.ramp_valve_ma = valve_ma
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            # if int(ramp_elapsed) % 5 == 0 and ramp_elapsed >= 5.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(
            #         f"  [REPRESS] t={ramp_elapsed:.1f}s, "
            #         f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
            #         f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
            #         f"Δ={pressure_diff:.2f}bar"
            #     )
            
            # Verificar completado
            if pressure_diff <= tolerance:
                print(f"  [REPRESS] ✓ Colector presurizado: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
                
                # Capturar posición actual de válvula
                current_valve_ma = self.hardware.get_actuator_states().valve_prop_ma
                self.ramp_valve_ma = current_valve_ma
                
                # Pasar a equilibrating con contexto 'repressurizing'
                self._transition_to(self.STATE_EQUILIBRATING, self.CONTEXT_REPRESSURIZING)
                self.ramp_start_time = None  # Limpiar
                
                print(f"  [REPRESS] ✓ Pasando a EQUILIBRATING (repress)...")
            elif ramp_elapsed > (ramp_time + 5):  # Timeout
                print(f"  [REPRESS] ⚠️ Timeout: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, procediendo")
                
                current_valve_ma = self.hardware.get_actuator_states().valve_prop_ma
                self.ramp_valve_ma = current_valve_ma
                
                self._transition_to(self.STATE_EQUILIBRATING, self.CONTEXT_REPRESSURIZING)
                self.ramp_start_time = None
                
                print(f"  [REPRESS] ⚠️ Timeout, pasando a EQUILIBRATING (repress)...")
    
    def _handle_pressurizing_finalization(self, iteration: int, ramp_just_started: bool) -> None:
        """
        Helper: presurización para finalización (completing o aborting).
        
        Rama cerrada, igualar presión de rama. Usa contexto para determinar prefijo de log
        y estado de transición.
        
        Equivalente a main_simple.py líneas 827-836 y 925-936 (completion_phase1 / abort_phase1)
        """
        if not self.hardware or not self.shared_state:
            return
        
        # Determinar prefijo de log según contexto
        if self.context == self.CONTEXT_COMPLETING:
            log_prefix = "[COMPLETE]"
        elif self.context == self.CONTEXT_ABORTING:
            log_prefix = "[ABORT]"
        else:
            log_prefix = "[FINAL]"  # Fallback
        
        # Configuración: rama cerrada, igualar presión de rama
        ramp_time = INITIAL_PRESSURIZE_RAMP_TIME_S
        
        # Leer presiones
        p_colector = self.shared_state.p_colector
        p_rama = self.pressure_bar
        
        # Asegurar que ramp_target está definido
        if self.ramp_target is None:
            self.ramp_target = p_rama
        
        target_p = self.ramp_target
        pressure_diff = abs(p_colector - target_p)
        tolerance = 0.5
        
        # Log inicial cuando empieza
        if ramp_just_started:
            print(f"  {log_prefix} 🔄 Iniciando presurización colector: P_col={p_colector:.2f}bar (target: igualar P_rama={p_rama:.2f}bar)")
        
        # Calcular rampa
        if self.ramp_start_time:
            ramp_elapsed = time.time() - self.ramp_start_time
            valve_ma = presurize_ramp(ramp_elapsed, ramp_time)
            self.ramp_valve_ma = valve_ma
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            # if int(ramp_elapsed) % 5 == 0 and ramp_elapsed >= 5.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(
            #         f"  {log_prefix} t={ramp_elapsed:.1f}s, "
            #         f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
            #         f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
            #         f"Δ={pressure_diff:.2f}bar"
            #     )
            
            # Verificar completado
            if pressure_diff <= tolerance:
                print(f"  {log_prefix} ✓ Colector presurizado: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
                
                # Capturar posición actual de válvula y apagar motor
                current_valve_ma = self.hardware.get_actuator_states().valve_prop_ma
                self.hardware.set_motor(False)
                
                print(f"  {log_prefix} ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
                
                # Guardar posición para despresurización
                self.ramp_valve_ma = current_valve_ma
                
                # Pasar a equilibrating con el contexto actual (completing o aborting)
                self._transition_to(self.STATE_EQUILIBRATING, self.context)
                self.ramp_start_time = None
            elif ramp_elapsed > (ramp_time + 5):  # Timeout
                print(f"  {log_prefix} ⚠️ Timeout: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, procediendo")
                
                current_valve_ma = self.hardware.get_actuator_states().valve_prop_ma
                self.hardware.set_motor(False)
                
                self.ramp_valve_ma = current_valve_ma
                self._transition_to(self.STATE_EQUILIBRATING, self.context)
                self.ramp_start_time = None
    
    def _handle_fine_tuning(self, iteration: int) -> None:
        """
        Estado: fine_tuning - Ajuste fino con contexto.
        
        Contextos: 'initial', 'repressurizing'
        La lógica es similar para ambos contextos.
        
        Equivalente a main_simple_prueba1.py líneas 740-809
        """
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if self._check_duration_completion():
            return
        
        # Verificar si debe ajustar (cada 1.5 segundos)
        current_time = time.time()
        time_since_last_adjust = current_time - (self.fine_tune_last_adjust or 0)
        
        if time_since_last_adjust < 1.5:
            return  # Esperar más tiempo
        
        # Usar presión ya actualizada
        p_branch = self.pressure_bar
        target_p = self.ramp_target or (self.setpoint_bar * 1.015)
        error = target_p - p_branch
        tolerance = get_adaptive_tolerance(self.setpoint_bar)
        
        # Inicializar ramp_rate si no está
        if self.ramp_rate is None:
            self.ramp_rate = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
        
        # Verificar si está en banda
        if abs(error) <= tolerance:
            # Dentro de banda → pasar a holding
            self._transition_to(self.STATE_HOLDING, self.context)  # Mantener mismo contexto
            self.time_in_band_start = current_time
            print(f"  [FINE] ✓ En banda: P={p_branch:.2f}bar (±{tolerance:.2f}bar) → HOLDING")
        elif self.fine_tune_iterations >= 25:
            # Máximo intentos alcanzado
            if abs(error) < 1.0:
                # Aceptar si error < 1 bar
                self._transition_to(self.STATE_HOLDING, self.context)
                self.time_in_band_start = current_time
                print(f"  [FINE] Aceptando presión actual (error={error:.2f}bar < 1 bar)")
            else:
                print(f"  [FINE] ✗ Máximo intentos alcanzado, error={error:.2f}bar")
                self._transition_to(self.STATE_ERROR)
        else:
            # Ajustar válvula con paso adaptativo
            abs_error = abs(error)
            if abs_error > 1.0:
                fine_step = self.ramp_rate * 2.0  # Paso grande
            elif abs_error > 0.5:
                fine_step = self.ramp_rate * 1.0  # Paso normal
            else:
                fine_step = self.ramp_rate * 0.5  # Paso fino
            
            current_valve = self.ramp_valve_ma
            
            if error > tolerance:
                # Presión baja → cerrar válvula más (+mA)
                new_valve = min(current_valve + fine_step, 20.0)
                action = "cerrar"
            else:
                # Presión alta → abrir válvula (-mA)
                new_valve = max(current_valve - fine_step, 4.0)
                action = "abrir"
            
            self.ramp_valve_ma = new_valve
            if self.hardware:
                self.hardware.set_valve_proportional(new_valve)
            self.fine_tune_iterations += 1
            self.fine_tune_last_adjust = current_time
            
            # percent_open = 100.0 - ((new_valve - 4.0) / 16.0) * 100.0
            # print(
            #     f"  [FINE] Iter {self.fine_tune_iterations}: "
            #     f"P={p_branch:.2f}bar, err={error:+.2f}bar → {action} {fine_step:.4f}mA "
            #     f"(valve: {current_valve:.2f} → {new_valve:.2f}mA, {percent_open:.0f}% abierta)"
            # )
    
    def _handle_holding(self, iteration: int) -> None:
        """
        Estado: holding - Estabilización con contexto.
        
        Contextos: 'initial', 'repressurizing'
        La lógica es similar para ambos contextos.
        
        Equivalente a main_simple_prueba1.py líneas 811-876
        """
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if self._check_duration_completion():
            return
        
        # Verificar estabilidad
        p_branch = self.pressure_bar
        target_p = self.ramp_target or (self.setpoint_bar * 1.015)
        error = target_p - p_branch
        tolerance = get_adaptive_tolerance(self.setpoint_bar)
        
        # Tiempo de estabilización adaptativo
        stabilization_time = 2.0 if self.setpoint_bar > 50 else 3.0
        
        if abs(error) <= tolerance:
            # Mantiene en banda
            if self.time_in_band_start is None:
                self.time_in_band_start = time.time()
            
            time_in_band = time.time() - self.time_in_band_start
            
            # Log cada 1 segundo durante holding
            # if int(time_in_band) % 1 == 0:
            #     print(
            #         f"  [HOLD] P={p_branch:.2f}bar estable, "
            #         f"t={time_in_band:.1f}s/{stabilization_time:.1f}s"
            #     )
            
            # Verificar si completó estabilización
            if (time_in_band >= stabilization_time) or (abs(error) <= tolerance * 1.5):
                # Presurización completa: cerrar rama y despresurizar colector
                if self.hardware:
                    mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
                    self.hardware.set_valve_onoff(mapped_branch, False)
                    self._log_valve_debug(mapped_branch, "repressurizing → close branch before depressurizing")
                    self._log_valve_debug(mapped_branch, "holding → close branch after stabilization")
                
                # Iniciar cronómetro (cuando se cierra la rama)
                if self.timer:
                    self.timer.start()
                    # print(f"  [TIMER] {self.test_id}: CRONÓMETRO INICIADO")
                    self.test_start_time = self.timer.start_time if self.timer.start_time else time.time()
                    
                    # ✅ Guardar evento de inicio del cronómetro
                    if self.storage_manager:
                        self.storage_manager.save_event(
                            self.test_id,
                            'test_start',
                            f'Cronómetro iniciado - Rama cerrada, test en curso',
                            self.pressure_bar
                        )
                
                # print(f"  [SYNC] {self.test_id}: Cronómetro iniciado - Guardado de datos activado")
                
                # Transicionar a depressurizing_colector manteniendo contexto
                # Si viene de repressurizing, mantener 'repressurizing'
                # Si viene de initial, mantener 'initial'
                self._transition_to(self.STATE_DEPRESSURIZING_COLECTOR, self.context)
                self.ramp_start_time = time.time()
                # ✅ Guardar posición actual de válvula para rampa de despresurización
                # (equivalente a main_simple_prueba1.py línea 861: depress_start_valve)
                # La posición ya está guardada en self.ramp_valve_ma, no necesita actualizarse
                
                # Apagar motor si no hay tests en cola
                if self.hardware and (not self.colector_manager or not self.colector_manager.has_pending_requests()):
                    self.hardware.set_motor(False)
                    # print(f"  [TEST] ✓ Presurización completa: P={p_branch:.2f}bar, {self.branch_id} AISLADA")
                    # print(f"  [TEST] Motor OFF - Despresurización iniciada...")
                else:
                    # print(f"  [TEST] ✓ Presurización completa: P={p_branch:.2f}bar, {self.branch_id} AISLADA")
                    # print(f"  [TEST] Motor mantiene ON - Tests en cola esperando...")
                    pass
        else:
            # Salió de banda → volver a ajuste fino
            self._transition_to(self.STATE_FINE_TUNING, self.context)  # Mantener contexto
            self.fine_tune_iterations = 0
            self.fine_tune_last_adjust = time.time()
            print(f"  [HOLD] Salió de banda: P={p_branch:.2f}bar, err={error:+.2f}bar → FINE_TUNE")
    
    def _handle_depressurizing_colector(self, iteration: int) -> None:
        """
        Estado: depressurizing_colector - Despresurización con contexto.
        
        Contextos: 'initial', 'repressurizing', 'completing', 'aborting'
        Delega a helpers según contexto.
        
        Equivalente a main_simple.py líneas 1131-1317
        """
        if not self.hardware:
            return
        
        # Delegar según contexto
        if self.context == self.CONTEXT_COMPLETING:
            self._handle_depressurizing_finalization(iteration)
        elif self.context == self.CONTEXT_ABORTING:
            self._handle_depressurizing_finalization(iteration)
        elif self.context == self.CONTEXT_REPRESSURIZING:
            self._handle_depressurizing_repressurizing(iteration)
        elif self.context == self.CONTEXT_INITIAL:
            self._handle_depressurizing_initial(iteration)
        else:
            print(f"  [ERROR] {self.test_id}: Contexto inválido en depressurizing_colector: {self.context}")
    
    def _handle_depressurizing_initial(self, iteration: int) -> None:
        """
        Helper: despresurización inicial (rama cerrada, rampa de DEPRESSURIZE_RAMP_TIME_S).
        
        Equivalente a main_simple_prueba1.py líneas 878-927
        """
        if not self.hardware or not self.shared_state:
            return
        
        ramp_time = DEPRESSURIZE_RAMP_TIME_S  # Usar constante de config
        pressure_threshold = 0.1  # Verificar presión de colector
        
        # Inicializar rampa si es primera vez
        if self.ramp_start_time is None:
            self.ramp_start_time = time.time()
            # ✅ Usar posición actual de válvula (equivalente a main_simple_prueba1.py línea 861)
            # Si ramp_valve_ma no está válido, usar posición actual del hardware
            if self.ramp_valve_ma is None or self.ramp_valve_ma < 4.0 or self.ramp_valve_ma > 20.0:
                actuators = self.hardware.get_actuator_states()
                self.ramp_valve_ma = actuators.valve_prop_ma
                if self.ramp_valve_ma < 4.0:
                    self.ramp_valve_ma = 20.0  # Fallback seguro
        
        depress_ramp_elapsed = time.time() - self.ramp_start_time
        p_col = self.shared_state.p_colector
        
        # Ejecutar rampa usando posición actual guardada
        if depress_ramp_elapsed < ramp_time:
            # ✅ Usar posición actual de válvula guardada (equivalente a main_simple_prueba1.py línea 886)
            start_valve = self.ramp_valve_ma  # Posición actual guardada, no fijo 20.0
            valve_ma = custom_depressurize_ramp(start_valve, depress_ramp_elapsed, ramp_time)
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            # if int(depress_ramp_elapsed) % 5 == 0 and depress_ramp_elapsed >= 5.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(f"  [DEPRESS] t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        
        # ✅ NUEVO: Después de 5s, forzar válvula a 4.0mA y verificar presión
        elif depress_ramp_elapsed >= ramp_time:
            # Asegurar que la válvula esté completamente abierta (4.0mA = 100% abierta)
            self.hardware.set_valve_proportional(4.0)
            
            # Timeout de seguridad largo (120s después de la rampa) para evitar bloqueos
            SAFETY_TIMEOUT = 120.0  # 2 minutos después de completar la rampa
            
            # Verificar si la presión ya bajó lo suficiente
            if p_col < pressure_threshold:
                # ✅ Éxito: Presión bajó correctamente
                # Motor ya se apagó al inicio de despresurización (salvo tests en cola)
                # Solo apagar si no se apagó antes
                actuators = self.hardware.get_actuator_states()
                if actuators.motor_on:
                    if not self.colector_manager or not self.colector_manager.has_pending_requests():
                        self.hardware.set_motor(False)
                        # print(f"  [TEST] {self.test_id}: Colector despresurizado ({p_col:.1f}bar), Motor OFF, ensayo en curso en {self.branch_id}")
                    else:
                        # print(f"  [TEST] {self.test_id}: Colector despresurizado ({p_col:.1f}bar), Motor mantiene ON - Tests en cola esperando")
                        pass
                else:
                    # print(f"  [TEST] {self.test_id}: Colector despresurizado ({p_col:.1f}bar), ensayo en curso en {self.branch_id}")
                    pass
                
                # Colector listo para próximo test
                self._transition_to(self.STATE_TEST_RUNNING)
                # ✅ NO reiniciar cronómetro aquí - ya está iniciado cuando se cerró la rama
                
                # ⭐ LIBERAR COLECTOR - Siguiente test en cola puede proceder
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
            
            elif depress_ramp_elapsed > (ramp_time + SAFETY_TIMEOUT):  # Timeout de seguridad (120s después de la rampa)
                # Timeout de seguridad: La presión no bajó después de 2 minutos, forzar continuación
                # Log de advertencia
                # print(f"  [WARNING] {self.test_id}: Timeout de seguridad despresurización (P_col={p_col:.1f}bar después de {depress_ramp_elapsed:.1f}s), forzando continuación")
                
                # Apagar motor si no hay tests en cola
                if not self.colector_manager or not self.colector_manager.has_pending_requests():
                    self.hardware.set_motor(False)
                
                self._transition_to(self.STATE_TEST_RUNNING)
                # ✅ NO reiniciar cronómetro aquí - ya está iniciado cuando se cerró la rama
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
            else:
                # Esperando a que baje la presión - Log cada 10 segundos para monitoreo
                wait_time = depress_ramp_elapsed - ramp_time  # Tiempo esperando después de la rampa
                if int(wait_time) % 10 == 0 and wait_time > 0:
                    # print(f"  [DEPRESS] {self.test_id}: Esperando despresurización: P_col={p_col:.1f}bar (target < {pressure_threshold:.1f}bar), t={wait_time:.0f}s/{SAFETY_TIMEOUT:.0f}s")
                    pass
    
    def _handle_depressurizing_repressurizing(self, iteration: int) -> None:
        """
        Helper: despresurización después de represurización (rama cerrada, rampa de DEPRESSURIZE_RAMP_TIME_S).
        
        Similar a initial pero con contexto 'repressurizing'
        Equivalente a main_simple_prueba1.py líneas 1146-1193 (depressurizing_final)
        """
        if not self.hardware or not self.shared_state:
            return
        
        ramp_time = DEPRESSURIZE_RAMP_TIME_S  # Usar constante de config
        pressure_threshold = 0.1
        
        if self.ramp_start_time is None:
            self.ramp_start_time = time.time()
            # ✅ Usar posición actual de válvula guardada
            if self.ramp_valve_ma is None or self.ramp_valve_ma < 4.0 or self.ramp_valve_ma > 20.0:
                actuators = self.hardware.get_actuator_states()
                self.ramp_valve_ma = actuators.valve_prop_ma
                if self.ramp_valve_ma < 4.0:
                    self.ramp_valve_ma = 20.0  # Fallback seguro
            # Log inicial
            # print(f"  [REPRESS-DEPRESS] 🔄 Iniciando despresurización colector: P_col={self.shared_state.p_colector:.2f}bar (rampa {DEPRESSURIZE_RAMP_TIME_S}s)")
        
        depress_ramp_elapsed = time.time() - self.ramp_start_time
        p_col = self.shared_state.p_colector
        
        if depress_ramp_elapsed < ramp_time:
            # ✅ Usar posición actual de válvula guardada
            start_valve = self.ramp_valve_ma  # Posición actual guardada
            valve_ma = custom_depressurize_ramp(start_valve, depress_ramp_elapsed, ramp_time)
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            # if int(depress_ramp_elapsed) % 5 == 0 and depress_ramp_elapsed >= 5.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(f"  [REPRESS-DEPRESS] t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        
        # ✅ NUEVO: Después de 5s, forzar válvula a 4.0mA y verificar presión
        elif depress_ramp_elapsed >= ramp_time:
            # Asegurar que la válvula esté completamente abierta (4.0mA = 100% abierta)
            self.hardware.set_valve_proportional(4.0)
            
            # Timeout de seguridad largo (120s después de la rampa) para evitar bloqueos
            SAFETY_TIMEOUT = 120.0  # 2 minutos después de completar la rampa
            
            # Verificar si la presión ya bajó lo suficiente
            if p_col < pressure_threshold:
                # ✅ Éxito: Presión bajó correctamente
                # Apagar motor durante despresurización
                self.hardware.set_motor(False)
                
                self._transition_to(self.STATE_TEST_RUNNING)
                # ✅ NO reiniciar cronómetro aquí - debe continuar desde el inicio del test
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
                
                # print(f"  [REPRESS-DEPRESS] ✓ Despresurización completa: P={p_col:.2f}bar, Motor OFF → test_running")
            
            elif depress_ramp_elapsed > (ramp_time + SAFETY_TIMEOUT):  # Timeout de seguridad (120s después de la rampa)
                # Timeout de seguridad: La presión no bajó después de 2 minutos, forzar continuación
                # Apagar motor
                self.hardware.set_motor(False)
                
                self._transition_to(self.STATE_TEST_RUNNING)
                # ✅ NO reiniciar cronómetro aquí - debe continuar desde el inicio del test
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
                
                # print(f"  [WARNING] [REPRESS-DEPRESS] Timeout de seguridad despresurización (P_col={p_col:.1f}bar después de {depress_ramp_elapsed:.1f}s), forzando continuación → test_running")
            else:
                # Esperando a que baje la presión - Log cada 10 segundos para monitoreo
                wait_time = depress_ramp_elapsed - ramp_time  # Tiempo esperando después de la rampa
                if int(wait_time) % 10 == 0 and wait_time > 0:
                    # print(f"  [REPRESS-DEPRESS] Esperando despresurización: P_col={p_col:.1f}bar (target < {pressure_threshold:.1f}bar), t={wait_time:.0f}s/{SAFETY_TIMEOUT:.0f}s")
                    pass
    
    def _handle_depressurizing_finalization(self, iteration: int) -> None:
        """
        Helper: despresurización para finalización (completing o aborting).
        
        Rama abierta, 5s rampa. Usa contexto para determinar prefijo de log
        y estado final de transición (completed_cleanup o aborted_cleanup).
        
        Equivalente a main_simple.py líneas 1140-1260 (completion/abort)
        """
        if not self.hardware:
            return
        
        # Determinar prefijo de log y estado final según contexto
        if self.context == self.CONTEXT_COMPLETING:
            log_prefix = "[COMPLETE]"
            final_state = self.STATE_COMPLETED_CLEANUP
        elif self.context == self.CONTEXT_ABORTING:
            log_prefix = "[ABORT]"
            final_state = self.STATE_ABORTED_CLEANUP
        else:
            log_prefix = "[FINAL]"  # Fallback
            final_state = self.STATE_COMPLETED_CLEANUP
        
        ramp_time = DEPRESSURIZE_RAMP_TIME_S  # Usar constante de config
        pressure_threshold = 0.1  # Presión de rama
        
        if self.ramp_start_time is None:
            self.ramp_start_time = time.time()
            # Usar el valor guardado si existe y es válido, sino leer del hardware
            if self.ramp_valve_ma is None or self.ramp_valve_ma < 4.0:
                current_valve = self.hardware.get_actuator_states().valve_prop_ma
                self.ramp_valve_ma = current_valve
        
        depress_ramp_elapsed = time.time() - self.ramp_start_time
        start_valve = self.ramp_valve_ma
        p_rama = self.pressure_bar
        
        # Abrir válvula de ESTA rama si está cerrada (debería estar abierta desde equilibrating)
        mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
        actuators = self.hardware.get_actuator_states()
        
        # Determinar si la válvula de ESTA rama específica está abierta
        is_this_branch_open = False
        if 'rama_a' in mapped_branch.lower() or mapped_branch == '1' or mapped_branch == 'rama_a':
            is_this_branch_open = actuators.valve_rama_a_open
        elif 'rama_b' in mapped_branch.lower() or mapped_branch == '2' or mapped_branch == 'rama_b':
            is_this_branch_open = actuators.valve_rama_b_open
        
        # Solo abrir si esta rama específica está cerrada
        if not is_this_branch_open:
            self.hardware.set_valve_onoff(mapped_branch, True)
            self._log_valve_debug(mapped_branch, f"{log_prefix} open branch for final depressurization")
            # print(f"  {log_prefix} ⚠️ Válvula {mapped_branch} estaba cerrada, abriendo para despresurización")
        else:
            # print(f"  {log_prefix} ✓ Válvula {mapped_branch} ya está abierta (desde equilibrating)")
            pass
        
        # Ejecutar rampa
        if depress_ramp_elapsed < ramp_time:
            valve_ma = custom_depressurize_ramp(start_valve, depress_ramp_elapsed, ramp_time)
            self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 1 segundo (solo para completing, aborting puede omitir logs periódicos)
            if self.context == self.CONTEXT_COMPLETING:
                if int(depress_ramp_elapsed) % 1 == 0 and depress_ramp_elapsed >= 1.0:
                    percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                    p_col = self.shared_state.p_colector if self.shared_state else 0
                    # print(f"  {log_prefix} t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar, P_rama={p_rama:.1f}bar")
                    pass
        
        # ✅ NUEVO: Después de 5s, forzar válvula a 4.0mA y verificar presión
        elif depress_ramp_elapsed >= ramp_time:
            # Asegurar que la válvula esté completamente abierta (4.0mA = 100% abierta)
            self.hardware.set_valve_proportional(4.0)
            
            # Timeout de seguridad largo (120s después de la rampa) para evitar bloqueos
            SAFETY_TIMEOUT = 120.0  # 2 minutos después de completar la rampa
            
            # Verificar si la presión ya bajó lo suficiente
            if p_rama < pressure_threshold:
                # Despresurización completa
                self.hardware.set_valve_onoff(mapped_branch, False)
                self._log_valve_debug(mapped_branch, f"{log_prefix} close branch after final depressurization")
                self.hardware.set_motor(False)
                
                # print(f"  {log_prefix} ✓ Rama despresurizada: P_rama={p_rama:.1f}bar")
                #
                # # Log adicional solo para completing con resumen
                # if self.context == self.CONTEXT_COMPLETING:
                #     elapsed = self.timer.get_elapsed_seconds() if self.timer else 0
                #     print(f"  {log_prefix} ✓ Test {self.test_id} completado y limpiado completamente")
                #     print(f"  {log_prefix} 📊 Resumen final: Tipo={self.test_type}, "
                #           f"Duración={elapsed:.1f}s, "
                #           f"Presión final={self.pressure_bar:.2f}bar, "
                #           f"Represurizaciones={self.repress_count}")
                # else:  # aborting
                #     print(f"  {log_prefix} ✓ Test {self.test_id} abortado y limpiado completamente")
                
                self._transition_to(final_state)
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
            elif depress_ramp_elapsed > (ramp_time + SAFETY_TIMEOUT):  # Timeout de seguridad (120s después de la rampa)
                # Timeout de seguridad: La presión no bajó después de 2 minutos, forzar continuación
                self.hardware.set_valve_onoff(mapped_branch, False)
                self._log_valve_debug(mapped_branch, f"{log_prefix} close branch on depressurization timeout")
                self.hardware.set_motor(False)
                
                # print(f"  {log_prefix} ⚠️ Timeout de seguridad despresurización (P_rama={p_rama:.1f}bar después de {depress_ramp_elapsed:.1f}s), forzando limpieza")
                
                if self.context == self.CONTEXT_COMPLETING:
                    print(f"  {log_prefix} ✓ Test {self.test_id} completado (timeout de seguridad)")
                else:  # aborting
                    print(f"  {log_prefix} ✓ Test {self.test_id} abortado (timeout de seguridad)")
                
                self._transition_to(final_state)
                if self.colector_manager:
                    self.colector_manager.release_colector(self.test_id)
                self.ramp_start_time = None
            else:
                # Esperando a que baje la presión - Log cada 10 segundos para monitoreo
                wait_time = depress_ramp_elapsed - ramp_time  # Tiempo esperando después de la rampa
                if int(wait_time) % 10 == 0 and wait_time > 0:
                    print(f"  {log_prefix} Esperando despresurización: P_rama={p_rama:.1f}bar (target < {pressure_threshold:.1f}bar), t={wait_time:.0f}s/{SAFETY_TIMEOUT:.0f}s")
    
    def _handle_repressurizing(self, iteration: int) -> None:
        """
        Estado: repressurizing - Fase 2 de represurización (rama abierta, presurizar juntos).
        
        Implementa la lógica específica de Fase 2 de represurización con control fino diferenciado.
        
        Equivalente a main_simple_prueba1.py líneas 1056-1144
        """
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if self._check_duration_completion():
            return
        
        # Verificar que tiene acceso al colector
        if not self.colector_manager or not self.colector_manager.is_available_for(self.test_id):
            # Perdió acceso, volver a espera
            self._transition_to_waiting_for_colector('repressurizing')
            print(f"  [ERROR] {self.test_id}: Perdió acceso al colector durante represurización fase 2")
            return
        
        if not self.hardware or not self.shared_state:
            return
        
        # Calcular tiempo transcurrido desde inicio de fase 2
            if self.repress_fase2_start is None:
                self.repress_fase2_start = time.time()
            # Inicializar variables si es primera vez
            if self.repress_fase2_valve_start is None:
                self.repress_fase2_valve_start = self.ramp_valve_ma
                self.repress_fase2_last_adjust = time.time()
            if self.repress_target_final is None:
                self.repress_target_final = self.setpoint_bar * 1.01
            # Log inicial
                # print(f"  [REPRESS-F2] 🔄 Iniciando Fase 2: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar (target: {self.repress_target_final:.2f}bar)")
        
        fase2_elapsed = time.time() - self.repress_fase2_start
        
        # Usar presión ya actualizada
        p_rama = self.pressure_bar
        p_colector = self.shared_state.p_colector
        target_final = self.repress_target_final
        error = target_final - p_rama
        tolerance = get_adaptive_tolerance(self.setpoint_bar)  # Tolerancia adaptativa
        
        # ===== LÓGICA ESPECÍFICA DE FASE 2 =====
        # Si todavía necesita más presión Y fase2_elapsed < 30s: control fino con fine_factor=0.3
        if p_rama < target_final - tolerance and fase2_elapsed < 30:
            # Control fino basado en error, no rampa continua
            time_since_adjust = time.time() - (self.repress_fase2_last_adjust or 0)
            if time_since_adjust >= 2.0:  # Ajustar cada 2 segundos
                # Factor de ajuste fino más conservador para sistemas conectados
                fine_factor = 0.3  # Más conservador que rampa continua
                valve_adjustment = error * fine_factor
                valve_ma = self.repress_fase2_valve_start + valve_adjustment
                valve_ma = max(4.0, min(valve_ma, 20.0))
                
                self.repress_fase2_valve_start = valve_ma
                self.repress_fase2_last_adjust = time.time()
                self.hardware.set_valve_proportional(valve_ma)
                self.ramp_valve_ma = valve_ma  # Mantener sincronizado
            else:
                # Usar posición actual
                valve_ma = self.repress_fase2_valve_start
                self.hardware.set_valve_proportional(valve_ma)
            
            # Log cada 3 segundos
            # if int(fase2_elapsed) % 3 == 0 and fase2_elapsed >= 3.0:
            #     percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            #     print(
            #         f"  [REPRESS-F2-FINE] t={fase2_elapsed:.1f}s, "
            #         f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
            #         f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
            #         f"err={error:+.2f}bar (control fino)"
            #     )
        
        # Si alcanzó o está cerca del target, hacer ajuste fino
        else:
            # Ajuste fino cada 3 segundos
            if self.repress_fine_last is None:
                self.repress_fine_last = time.time()
            
            time_since_fine = time.time() - self.repress_fine_last
            
            if time_since_fine >= 3.0:
                if abs(error) <= tolerance or self.repress_fine_iterations >= 5:
                    # COMPLETADO: Cerrar rama y despresurizar colector con rampa
                    mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
                    self.hardware.set_valve_onoff(mapped_branch, False)
                    
                    # Transicionar a despresurización del colector con contexto repressurizing
                    self._transition_to(self.STATE_DEPRESSURIZING_COLECTOR, self.CONTEXT_REPRESSURIZING)
                    self.ramp_start_time = time.time()
                    
                    # ⭐ LIBERAR COLECTOR - Siguiente test puede proceder
                    if self.colector_manager:
                        self.colector_manager.release_colector(self.test_id)
                    
                    # Limpiar flags de represurización
                    self.repress_fase2_start = None
                    self.repress_fase2_valve_start = None
                    self.repress_fase2_last_adjust = None
                    self.repress_fine_last = None
                    self.repress_fine_iterations = 0
                    self.repress_target_final = None
                    self.repress_rate = None
                    
                    # print(f"  [REPRESS] ✓ Represurización completa: P={p_rama:.2f}bar, {self.branch_id} AISLADA → depressurizing_final")
                else:
                    # Ajustar válvula
                    if self.repress_rate is None:
                        self.repress_rate = (20.0 - 4.0) / REPRESSURIZE_RAMP_TIME_S
                    fine_step = self.repress_rate * 1.0  # 1 segundo de rampa
                    current_valve = self.ramp_valve_ma
                    new_valve = current_valve + fine_step if error > 0 else current_valve - fine_step
                    new_valve = max(4.0, min(new_valve, 20.0))
                    
                    self.ramp_valve_ma = new_valve
                    self.hardware.set_valve_proportional(new_valve)
                    self.repress_fine_iterations += 1
                    self.repress_fine_last = time.time()
                    
                    # print(
                    #     f"  [REPRESS-FINE] Iter {self.repress_fine_iterations}: "
                    #     f"P={p_rama:.2f}bar, err={error:+.2f}bar, valve={new_valve:.1f}mA"
                    # )
    

    
    def _handle_test_running(self, iteration: int) -> None:
        """
        Estado: test_running - Test en curso, monitorear rama.
        
        Equivalente a main_simple_prueba1.py líneas 929-965
        """
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if self._check_duration_completion():
            return
        
        p_branch = self.pressure_bar
        
        # Calcular si necesita represurización
        pressure_drop_percent = ((self.setpoint_bar - p_branch) / self.setpoint_bar) * 100
        
        # Verificar si necesita represurización preventiva
        if pressure_drop_percent > abs(REPRESS_PREVENTIVE_PERCENT):
            print(f"  [REPRESS] {self.test_id}: Caída detectada {pressure_drop_percent:.1f}%, solicitando colector...")
            self.repress_count += 1
            
            # Solicitar acceso y transicionar a waiting_for_colector
            if self.colector_manager:
                self.colector_manager.request_colector(self.test_id, 'repressurizing')
            
            self._transition_to_waiting_for_colector('repressurizing')
            print(f"  [REPRESS] {self.test_id}: Entrando en cola para represurización...")
        
        # Log cada 10s
        # if self.timer and self.timer.start_time:
        #     test_elapsed = self.timer.get_elapsed_seconds()
        #     if int(test_elapsed) % 10 == 0 and int(test_elapsed) > 0:
        #         in_band = abs(p_branch - self.setpoint_bar) <= (self.setpoint_bar * 0.02)
        #         status = "✓ EN BANDA" if in_band else "⚠️ FUERA DE BANDA"
        #         print(f"  [TEST] {self.test_id}: P={p_branch:.2f}bar (Pe={self.setpoint_bar:.2f}bar), t={test_elapsed:.0f}s {status}")
    
    def _handle_equilibrating(self, iteration: int) -> None:
        """
        Estado: equilibrating - Equilibrado con contexto.
        
        Contextos: 'repressurizing', 'completing', 'aborting'
        Abre válvula ON/OFF rama y equilibra presiones.
        
        Equivalente a main_simple.py líneas 1377-1463
        """
        if not self.hardware or not self.shared_state:
            return
        
        # Inicializar si es primera vez
        if self.equilibrating_start is None:
            self.equilibrating_start = time.time()
            self.valve_opened = False
            
            # Log según contexto
            if self.context == self.CONTEXT_COMPLETING:
                log_prefix = "[COMPLETE-F2]"
            elif self.context == self.CONTEXT_REPRESSURIZING:
                log_prefix = "[REPRESS-F2]"
            else:  # aborting
                log_prefix = "[ABORT-F2]"
            
            # print(f"  {log_prefix} {self.test_id}: Esperando estabilización antes de abrir {self.branch_id}")
            # p_col_start = self.shared_state.p_colector
            # p_rama_start = self.pressure_bar
            # print(f"  {log_prefix} DEBUG: P_col={p_col_start:.2f}bar, P_rama={p_rama_start:.2f}bar")
        
        equilibrating_elapsed = time.time() - self.equilibrating_start
        p_colector = self.shared_state.p_colector
        p_rama = self.pressure_bar
        
        # Determinar log prefix según contexto
        if self.context == self.CONTEXT_COMPLETING:
            log_prefix = "[COMPLETE-F2]"
        elif self.context == self.CONTEXT_REPRESSURIZING:
            log_prefix = "[REPRESS-F2]"
        else:  # aborting
            log_prefix = "[ABORT-F2]"
        
        # Fase 1: Esperar 4 segundos de estabilización
        if equilibrating_elapsed < 4.0:
            # if int(equilibrating_elapsed) % 1 == 0:
            #     print(f"  {log_prefix} t={equilibrating_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar (estabilizando...)")
            pass
        # Fase 2: Abrir válvula ON/OFF después de 4 segundos
        elif not self.valve_opened:
            mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
            self.hardware.set_valve_onoff(mapped_branch, True)
            self.valve_opened = True
            self._log_valve_debug(mapped_branch, f"{log_prefix} opened during equilibrating (t={equilibrating_elapsed:.1f}s)")
            
            # print(f"  {log_prefix} ✓ Válvula ON/OFF {mapped_branch} abierta tras {equilibrating_elapsed:.1f}s de estabilización")
            # print(f"  {log_prefix} DEBUG: Después de abrir - P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
        
        # Fase 3: Esperar 3 segundos adicionales para equilibrio (total 7s)
        elif equilibrating_elapsed >= 4.0 and equilibrating_elapsed < 7.0:
            # if int(equilibrating_elapsed) % 2 == 0:
            #     print(f"  {log_prefix} t={equilibrating_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar (equilibrando...)")
            pass
        
        # Completar después de 7 segundos totales
        elif equilibrating_elapsed >= 7.0:
            # print(f"  {log_prefix} ✓ Presiones equilibradas: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
            
            # Transicionar según contexto
            if self.context == self.CONTEXT_REPRESSURIZING:
                # ✅ CORRECCIÓN: Para represurización, ir a repressurizing (no fine_tuning)
                # Equivalente a main_simple_prueba1.py línea 1045: después de equilibrar, pasar a Fase 2
                current_valve_ma = self.hardware.get_actuator_states().valve_prop_ma
                self.ramp_valve_ma = current_valve_ma
                
                # Inicializar variables para repressurizing
                self._transition_to(self.STATE_REPRESSURIZING, self.CONTEXT_REPRESSURIZING)
                self.repress_fase2_start = time.time()
                self.repress_fase2_valve_start = current_valve_ma
                self.repress_fine_iterations = 0
                
                # Asegurar que repress_target_final y repress_rate están definidos
                if self.repress_target_final is None:
                    self.repress_target_final = self.setpoint_bar * 1.01
                if self.repress_rate is None:
                    self.repress_rate = (20.0 - 4.0) / REPRESSURIZE_RAMP_TIME_S
                
                print(f"  {log_prefix} → REPRESSURIZING_PHASE2 para presurizar hasta {self.repress_target_final:.2f}bar (valve actual: {current_valve_ma:.1f}mA)")
            else:
                # Para completion/aborting: ir a despresurización
                self._transition_to(self.STATE_DEPRESSURIZING_COLECTOR, self.context)
                self.ramp_start_time = time.time()
            
            # Limpiar variables
            self.equilibrating_start = None
            self.valve_opened = False
    
    def _handle_completed_cleanup(self, iteration: int) -> None:
        """Estado: completed_cleanup - Limpieza tras completar"""
        pass  # Estado final, no hace nada
    
    def _handle_aborted_cleanup(self, iteration: int) -> None:
        """Estado: aborted_cleanup - Limpieza tras abortar"""
        pass  # Estado final, no hace nada
    
    # ========== HELPERS DE TRANSICIÓN ==========
    
    def _transition_to_initial_pressurizing(self) -> None:
        """Helper: transición a presurización inicial"""
        if not self.hardware:
            return
        
        # Encender motor
        self.hardware.set_motor(True)
        
        # Abrir válvula rama
        mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
        self.hardware.set_valve_onoff(mapped_branch, True)
        self._log_valve_debug(mapped_branch, "initial pressurizing → open branch")
        
        # Transicionar a pressurizing con contexto 'initial'
        self._transition_to(self.STATE_PRESSURIZING_COLECTOR, self.CONTEXT_INITIAL)
        
        # Inicializar variables de rampa
        self.ramp_start_time = time.time()
        self.ramp_target = self.setpoint_bar * 1.015  # +1.5%
        self.ramp_valve_ma = 4.0
        self.ramp_rate = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
        self.fine_tune_iterations = 0
        self.fine_tune_last_adjust = None
        self.time_in_band_start = None
        
        # print(f"  [TEST] {self.test_id}: {self.branch_id} ABIERTA, iniciando presurización...")
    
    def _transition_to_repressurizing(self) -> None:
        """Helper: transición a represurización"""
        if not self.hardware:
            return
        
        # Encender motor
        self.hardware.set_motor(True)
        print(f"  [REPRESS] {self.test_id}: Motor ON - Acceso al colector obtenido, iniciando represurización...")
        
        # Inicializar variables de represurización
        p_rama_actual = self.pressure_bar
        
        # Transicionar a pressurizing con contexto 'repressurizing'
        self._transition_to(self.STATE_PRESSURIZING_COLECTOR, self.CONTEXT_REPRESSURIZING)
        
        # Inicializar rampa
        self.ramp_start_time = time.time()
        self.ramp_valve_ma = 4.0
        
        # Guardar target de presión actual de rama (para igualar en fase 1)
        self.ramp_target = p_rama_actual
        
        print(f"  [REPRESS] {self.test_id}: Presurizar colector hasta {p_rama_actual:.2f}bar (rama cerrada)")
    
    def _init_pressurizing_for_finalization(self, context: str) -> None:
        """
        Helper: inicializar presurización para finalización (completing o aborting).
        
        Args:
            context: Contexto de finalización ('completing' o 'aborting')
        """
        if not self.hardware:
            return
        
        # Determinar prefijo de log según contexto
        if context == self.CONTEXT_COMPLETING:
            log_prefix = "[COMPLETE]"
        elif context == self.CONTEXT_ABORTING:
            log_prefix = "[ABORT]"
        else:
            log_prefix = "[FINAL]"  # Fallback
        
        # Leer presión actual de rama
        p_rama = self.hardware.read_pressure(self.branch_id)
        
        # Encender motor
        self.hardware.set_motor(True)
        
        # Inicializar rampa
        self.ramp_start_time = time.time()
        self.ramp_valve_ma = 4.0
        self.ramp_target = p_rama  # Igualar presión de rama
        
        print(f"  {log_prefix} {self.test_id}: Presurizando colector hasta {p_rama:.2f}bar (rama cerrada)")
    
    def _log_valve_debug(self, mapped_branch: str, reason: str) -> None:
        """Imprime un snapshot del estado de válvulas ON/OFF para depuración."""
        if not self.hardware:
            return

        actuators = self.hardware.get_actuator_states()
        branch_states = {
            'rama_a': 'OPEN' if actuators.valve_rama_a_open else 'CLOSED',
            'rama_b': 'OPEN' if actuators.valve_rama_b_open else 'CLOSED',
        }

        print(
            f"  [VALVE-DEBUG] {self.test_id}: {reason} | "
            f"target={mapped_branch} | "
            f"rama_a={branch_states['rama_a']} | rama_b={branch_states['rama_b']}"
        )

    def _save_waiting_event_exit(self, purpose: str, wait_time: float) -> None:
        """Helper: guardar evento de salida de waiting_for_colector"""
        if not self.storage_manager:
            return
        
        event_key = f"{self.test_id}_waiting_exit_{purpose}"
        if event_key not in self.saved_events:
            self.storage_manager.save_event(
                self.test_id,
                'waiting_for_colector_exit',
                f"Colector obtenido - propósito: {purpose}, tiempo espera: {wait_time:.1f}s",
                self.pressure_bar
            )
            self.saved_events.add(event_key)
    
    def _handle_unknown_state(self) -> None:
        """Maneja estados desconocidos"""
        print(f"  [ERROR] {self.test_id}: Estado desconocido '{self.state}', manteniendo estado actual")
    
    # ========== MÉTODOS COMUNES/HELPERS ==========
    
    def _check_duration_completion(self) -> bool:
        """
        Verifica si el test ha alcanzado su tiempo de duración y debe finalizarse.
        
        Si True, solicita acceso al colector con propósito 'completing' y transiciona a waiting_for_colector.
        
        Equivalente a main_simple.py líneas 51-119
        """
        # ✅ PREVENIR LOOP INFINITO: Si ya se detectó la finalización, no verificar de nuevo
        if self._completion_detected:
            return False
        
        if not self.timer or not self.planned_duration_seconds:
            return False
        
        # Verificar finalización por tiempo usando el timer
        if self.timer.should_complete(self.planned_duration_seconds):
            # ✅ MARCAR FLAG INMEDIATAMENTE para evitar que se vuelva a llamar
            self._completion_detected = True
            elapsed = self.timer.get_elapsed_seconds()
            formatted = self.timer.get_formatted()
            
            print(f"  [TEST] {self.test_id}: Test completado por cronómetro ({elapsed:.1f}s/{self.planned_duration_seconds:.1f}s)")
            
            # Detener el cronómetro
            self.timer.stop()
            
            # ✅ Guardar evento de fin del cronómetro
            if self.storage_manager:
                self.storage_manager.save_event(
                    self.test_id,
                    'test_end',
                    f'Cronómetro detenido - Duración: {formatted} ({elapsed:.1f}s)',
                    self.pressure_bar
                )
            
            print(f"  [SYNC] {self.test_id}: Cronómetro detenido - Guardado de datos desactivado")
            
            # Log de finalización con hora
            completion_time = datetime.now().strftime('%H:%M:%S')
            print(f"  [TEST] {self.test_id}: ⏰ ENSAYO FINALIZADO A LAS {completion_time} - Duración del ensayo: {formatted}")
            
            # Solicitar acceso al colector y transicionar a waiting_for_colector
            if self.colector_manager:
                has_access = self.colector_manager.request_colector(self.test_id, 'completing')
                print(f"  [DEBUG] {self.test_id}: request_colector('completing') retornó {has_access}")
                current_owner = self.colector_manager.current_owner if hasattr(self.colector_manager, 'current_owner') else 'N/A'
                print(f"  [DEBUG] {self.test_id}: current_owner = {current_owner}")
            
            # Transicionar a waiting_for_colector con propósito 'completing'
            self._transition_to_waiting_for_colector('completing')
            
            return True
        
        return False
    
    def _update_sensor_data(self) -> None:
        """
        Actualiza los datos de sensores del test de forma centralizada.
        Lee desde hardware y shared_state.
        
        Equivalente a main_simple.py líneas 513-578
        """
        if not self.hardware:
            return
        
        try:
            # ✅ Leer presión desde shared_state (misma lectura que sensors en payload)
            # Esto garantiza que payload['sensors']['p_rama_a'] y payload['tests'][0]['pressure_bar']
            # tengan valores idénticos porque vienen de la misma lectura única en shared_state
            if self.shared_state:
                from src.poo.helpers import map_branch_id_to_hardware
                mapped_branch = map_branch_id_to_hardware(self.branch_id, self.mode)
                
                if mapped_branch == 'rama_a':
                    self.pressure_bar = self.shared_state.p_rama_a
                elif mapped_branch == 'rama_b':
                    self.pressure_bar = self.shared_state.p_rama_b
                else:
                    # Fallback si no se puede mapear
                    self.pressure_bar = 0.0
                
                # Temperatura ya viene de shared_state
                self.temperature = self.shared_state.temperatura
            else:
                # Fallback: leer directamente del hardware (no debería pasar en uso normal)
                p_branch = self.hardware.read_pressure(self.branch_id)
                self.pressure_bar = p_branch
                
                # Leer temperatura
                sensors = self.hardware.read_all_sensors()
                self.temperature = sensors.temperatura
            
            # Leer estado de actuadores para información adicional
            actuators = self.hardware.get_actuator_states()
            
            # Actualizar información de la rama específica
            # (información adicional, no crítico para el estado)
            
            # Actualizar tiempo total del test
            # (para historial, no para cronómetro)
            
            # Actualizar tiempo del cronómetro usando timer
            if self.timer:
                self.timer.update_test_info({'test_start_time': self.test_start_time})
                if self.timer.start_time:
                    test_elapsed = self.timer.get_elapsed_seconds()
                    self.test_start_time = self.timer.start_time
                else:
                    test_elapsed = 0
            else:
                # Fallback si no hay timer
                if self.test_start_time:
                    test_elapsed = time.time() - self.test_start_time
                else:
                    test_elapsed = 0
                    
        except Exception as e:
            print(f"  [ERROR] Error actualizando sensores para test {self.test_id}: {e}")
    
    def _save_data_if_needed(self) -> None:
        """
        Verifica si debe guardar datos según deadband y guarda si corresponde.
        
        Equivalente a main_simple.py líneas 630-673
        """
        if not self.data_manager or not self.storage_manager:
            return
        
        # Verificar si debe guardar datos según deadband
        should_save = self.data_manager.should_save_data(
            self.test_id,
            self.test_type,
            self.pressure_bar,
            time.time(),
            self.test_start_time,
            self.state,
            self.context
        )
        
        if should_save:
            # Crear objeto SensorData
            sensor_data = self.data_manager.create_sensor_data(
                test_id=self.test_id,
                pressure_bar=self.pressure_bar,
                temperature_c=self.temperature,
                test_state=self.state,
                test_start_time=self.test_start_time
            )
            
            # Guardar en almacenamiento principal (RPi)
            if self.storage_manager.save_sensor_data(sensor_data):
                print(f"💾 Datos guardados: {self.test_id} - P={self.pressure_bar:.2f}bar, T={self.temperature:.1f}°C")

            # Actualizar duración del test en la base de datos mientras está en curso
            try:
                elapsed_seconds = 0
                if self.timer and self.timer.start_time:
                    elapsed_seconds = int(self.timer.get_elapsed_seconds())
                
                running_test = Test(
                    id=self.test_id,
                    operator=self.operator,
                    test_type=self.test_type,
                    branch=self.branch_id,
                    pn_bar=self.pn_bar,
                    pe_bar=self.pe_bar,
                    start_time=datetime.fromtimestamp(self.start_time) if self.start_time else datetime.now(),
                    duration_seconds=elapsed_seconds,
                    status='running',
                    final_pressure=self.pressure_bar,
                    repress_count=self.repress_count,
                    blackout_events=self.blackout_events,
                    designacion_tubo=self.designacion_tubo,
                    nro_lote=self.nro_lote
                )
                
                self.storage_manager.save_test(running_test)
            except Exception as e:
                print(f"  [WARNING] {self.test_id}: No se pudo actualizar duration_seconds en BD: {e}")
    
    def _transition_to_waiting_for_colector(self, purpose: str) -> None:
        """
        Transición común a waiting_for_colector.
        Guarda evento de entrada.
        """
        self.state = self.STATE_WAITING_FOR_COLECTOR
        self.wait_purpose = purpose
        self.wait_start = time.time()
        self._clear_context()
        
        # Guardar evento de entrada
        self._save_waiting_event_enter(purpose)
    
    def _save_waiting_event_enter(self, purpose: str) -> None:
        """Helper: guardar evento de entrada a waiting_for_colector"""
        if not self.storage_manager:
            return
        
        event_key = f"{self.test_id}_waiting_enter_{purpose}"
        if event_key not in self.saved_events:
            position = self.colector_manager.get_queue_position(self.test_id) if self.colector_manager else 0
            self.storage_manager.save_event(
                self.test_id,
                'waiting_for_colector_enter',
                f"Esperando colector - propósito: {purpose}, posición: {position}",
                self.pressure_bar
            )
            self.saved_events.add(event_key)
    
    def _transition_to(self, new_state: str, new_context: Optional[str] = None) -> None:
        """
        Helper para transiciones de estado.
        
        Args:
            new_state: Nuevo estado
            new_context: Nuevo contexto (opcional)
        """
        self.state = new_state
        if new_context:
            if new_context not in self.VALID_CONTEXTS:
                print(f"  [WARNING] {self.test_id}: Contexto inválido '{new_context}', usando None")
                self.context = None
            else:
                self.context = new_context
        else:
            self.context = None
    
    def _clear_context(self) -> None:
        """Limpia el contexto al cambiar de estado"""
        self.context = None

