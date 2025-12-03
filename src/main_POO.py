"""
Main POO - Versión Orientada a Objetos
========================================

Versión POO del control loop usando TestStateMachine.
Mantiene la misma interfaz externa que main_simple.py.

Ejecutar:
    python -m src.main_POO
    
Luego abrir navegador en: http://localhost:8000
"""

import time
import traceback
import threading
import queue
import logging
import uvicorn
from typing import Dict, Any, Optional
from datetime import datetime

from src.hmi.app import app, set_hardware_data_queue, set_storage_manager
from src.controllers import create_ramp_controller, TestTimer
from src.config import *
from src.persistence.dual_storage import DualStorageManager
from src.persistence.data_manager import DataManager
from src.recovery.blackout_detector import BlackoutDetector
from src.recovery.auto_recovery import AutoRecovery
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData
from src.utils.logging_utils import configure_logging, create_print_wrapper

configure_logging(globals().get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
print = create_print_wrapper(logger)

# Importar clases POO
from src.poo import TestStateMachine, ColectorResourceManager, SharedSystemState, SystemStateMachine

# Importar hardware Planta (Arduino/planta real)
try:
    from src.hardware.planta import PlantaHardwareManager
    from src.hardware.planta.planta_hardware_manager import SensorReadError, ValveWriteError
    PLANTA_AVAILABLE = True
except ImportError as e:
    PLANTA_AVAILABLE = False
    SensorReadError = IOError  # fallback para facilitar mocks sin hardware
    ValveWriteError = IOError
    print(f"⚠️ Hardware de planta no disponible: {e}")


def get_valve_physical_percent(valve_ma):
    """
    Convierte mA a porcentaje físico de APERTURA para válvula NO.
    - 4mA = 100% abierta (despresuriza, seguro)
    - 20mA = 0% abierta (cerrada, presuriza)
    """
    return 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0


def normalize_branch_id(branch_id: str) -> str:
    """
    Normaliza el identificador de rama para comparaciones consistentes.
    
    Args:
        branch_id: Identificador recibido (puede variar en formato)
    
    Returns:
        Identificador normalizado ('rama_a', 'rama_b' u original en minúsculas)
    """
    if branch_id is None:
        return ''
    branch_lower = str(branch_id).lower().strip()
    if branch_lower in ['1', 'rama_a', 'rama a', 'a']:
        return 'rama_a'
    if branch_lower in ['2', 'rama_b', 'rama b', 'b']:
        return 'rama_b'
    return branch_lower


def get_default_hardware():
    """
    Obtiene el hardware por defecto según el entorno.
    
    Returns:
        Instancia del hardware manager apropiado
    """
    if not PLANTA_AVAILABLE:
        raise RuntimeError("Hardware de planta no disponible. Verificar dependencias e interconexión.")
    
    hardware = PlantaHardwareManager()
    print("✓ Hardware de planta inicializado")
    return hardware


def create_hardware_manager(mode: str = 'automatico'):
    """
    Factory function para crear el hardware manager según el modo seleccionado.
    
    Args:
        mode: Modo de ejecución ('automatico', 'test', 'manual')
    
    Returns:
        Instancia del hardware manager apropiado
    
    Raises:
        ValueError: Si el modo no es válido o el hardware no está disponible
    """
    mode_lower = mode.lower() if mode else 'automatico'
    
    if mode_lower not in ['automatico', 'manual']:
        print(f"⚠️ Modo '{mode}' no reconocido, utilizando hardware de planta por defecto")
        mode_lower = 'automatico'
    
    if not PLANTA_AVAILABLE:
        raise ValueError(
            "Hardware de planta no está disponible. "
            "Verificar que smbus2 y RPi.GPIO estén instalados y que el Arduino/planta esté conectado."
        )
    return PlantaHardwareManager()


def simple_control_loop_poo(hardware, data_queue: queue.Queue, command_queue: queue.Queue, running_event: threading.Event, storage_manager: DualStorageManager, data_manager: DataManager, system_state_machine: SystemStateMachine):
    """
    Loop de control usando TestStateMachine (versión POO).
    
    Args:
        hardware: PlantaHardwareManager
        data_queue: Queue para enviar datos a HMI
        command_queue: Queue para recibir comandos de HMI
        running_event: Event para detener el loop
        storage_manager: Gestor de almacenamiento dual
        data_manager: Gestor de datos con deadband
        system_state_machine: Máquina de estados global del sistema
    """
    print(f"✓ Control loop POO iniciado ({CONTROL_FREQUENCY_HZ} Hz)")
    
    # Crear controlador de rampa
    ramp_controller = create_ramp_controller(ramp_duration=90.0)
    print("✓ RampController inicializado (rampa=90s, fine-tune cada 3s)")
    
    # Crear gestor de cola del colector
    colector_manager = ColectorResourceManager()
    print("✓ ColectorResourceManager inicializado (cola FIFO)")
    
    # Crear estado compartido del sistema (colector, temperatura, etc.)
    shared_state = SharedSystemState()
    print("✓ SharedSystemState inicializado (atributos compartidos)")

    def rehydrate_running_tests() -> None:
        """
        Reconstruye TestStateMachine para tests persistidos en estado 'running'
        que aún no existen en memoria (ej. tras blackout).
        """
        try:
            persisted_running = storage_manager.get_running_tests(limit=10)
        except Exception as e:
            print(f"[RECOVERY] Error consultando tests 'running' persistidos: {e}")
            return

        if not persisted_running:
            return

        for persisted_test in persisted_running:
            if not persisted_test or persisted_test.status != 'running':
                continue

            if persisted_test.id in active_test_machines:
                continue

            branch_norm = normalize_branch_id(persisted_test.branch)

            # Evitar duplicar control de la misma rama
            if any(normalize_branch_id(tm.branch_id) == branch_norm for tm in active_test_machines.values()):
                continue

            # Reutilizar hardware disponible (fallback al hardware principal)
            test_hardware = hardware
            hardware_type = 'real'
            mode = 'automatico'

            try:
                test_machine = TestStateMachine(
                    test_id=persisted_test.id,
                    branch_id=persisted_test.branch,
                    setpoint_bar=persisted_test.pe_bar,
                    operator=persisted_test.operator,
                    test_type=persisted_test.test_type,
                    unit='bar',
                    pe_bar=persisted_test.pe_bar,
                    pn_bar=persisted_test.pn_bar,
                    planned_duration_seconds=None,
                    mode=mode,
                    hardware_type=hardware_type,
                    hardware=test_hardware,
                    colector_manager=colector_manager,
                    storage_manager=storage_manager,
                    data_manager=data_manager,
                    ramp_controller=ramp_controller,
                    shared_state=shared_state,
                )
            except Exception as e:
                print(f"[RECOVERY] No se pudo rehidratar test {persisted_test.id}: {e}")
                continue

            # Restaurar estado principal
            test_machine.state = TestStateMachine.STATE_TEST_RUNNING
            test_machine.context = None
            test_machine.repress_count = persisted_test.repress_count
            test_machine.blackout_events = persisted_test.blackout_events

            # Restaurar tiempos
            import time as _time
            # ✅ Usar duration_seconds persistido directamente (tiempo real hasta último guardado antes del blackout)
            # ❌ NO recalcular desde start_time después de blackout porque datetime.now() puede estar 
            #    desincronizado si el sistema perdió tiempo durante el apagón (sin RTC/NTP).
            #    Esto causaba que elapsed_seconds fuera mayor de lo real, haciendo que el cronómetro 
            #    marcara más tiempo y el test pasara a "completing" antes de tiempo.
            elapsed_seconds = persisted_test.duration_seconds or 0
            
            if persisted_test.start_time:
                test_machine.start_time = persisted_test.start_time.timestamp()
                test_machine.test_start_time = persisted_test.start_time.timestamp()
            else:
                test_machine.start_time = _time.time()
                test_machine.test_start_time = test_machine.start_time

            elapsed_seconds = max(elapsed_seconds, 0)

            test_machine.timer.reset()
            test_machine.timer.start_time = _time.time() - elapsed_seconds if elapsed_seconds > 0 else _time.time()
            test_machine.timer.paused_time = 0.0
            test_machine.timer.final_time = None
            test_machine.timer.is_paused = False

            # Recuperar última lectura de sensores si existe
            try:
                last_sensor = storage_manager.get_last_sensor_data(persisted_test.id)
            except Exception as e:
                print(f"[RECOVERY] No se pudo obtener último dato de {persisted_test.id}: {e}")
                last_sensor = None

            if last_sensor:
                test_machine.pressure_bar = last_sensor.pressure_bar
                test_machine.temperature = last_sensor.temperature_c

            active_test_machines[persisted_test.id] = test_machine
            print(f"[RECOVERY] Test {persisted_test.id} rehidratado en rama {persisted_test.branch} (elapsed≈{elapsed_seconds}s)")
    
    iteration = 0
    active_test_machines: Dict[str, TestStateMachine] = {}  # {test_id: TestStateMachine}
    hardware_instances: Dict[str, Any] = {
        'automatico': hardware,
        'manual': hardware,
    }  # Cache de hardware por modo: {mode: hardware_manager}
    
    # ✅ Variables globales para modo seguro por pérdida de comunicación
    _sensor_error_start_time: float = None
    _valve_error_start_time: float = None
    COMMUNICATION_ERROR_TIMEOUT_S = 3.0
    _safe_mode_active = False
    _safe_mode_type: str = None  # 'sensor_read' o 'valve_write'
    _safe_mode_depress_ramp_start: float = None
    _safe_mode_valve_start_ma: float = None
    _test_states_before_safe_mode: Dict[str, Dict[str, Any]] = {}  # {test_id: {'state': str, 'context': str, 'wait_purpose': str}}

    # Intentar rehidratar tests activos antes de iniciar el loop
    rehydrate_running_tests()
    
    def get_recovery_purpose(state: str, context: Optional[str], wait_purpose: Optional[str]) -> Optional[str]:
        """
        Determina el propósito de recuperación según el estado previo.
        
        Args:
            state: Estado previo del test
            context: Contexto previo del test (initial, repressurizing, completing, aborting)
            wait_purpose: Propósito previo si estaba en waiting_for_colector
        
        Returns:
            Propósito de recuperación: 'pressurizing', 'repressurizing', 'completing', 'aborting', o None
        """
        # Estados finalizados - no reiniciar
        if state in [
            TestStateMachine.STATE_COMPLETED_CLEANUP,
            TestStateMachine.STATE_ABORTED_CLEANUP,
            TestStateMachine.STATE_ERROR
        ]:
            return None
        
        # Si estaba en waiting_for_colector, usar su propósito
        if state == TestStateMachine.STATE_WAITING_FOR_COLECTOR:
            return wait_purpose or 'pressurizing'
        
        # Estados que siempre reinician desde presurización inicial
        if state in [
            TestStateMachine.STATE_STARTING,
            TestStateMachine.STATE_FINE_TUNING,
            TestStateMachine.STATE_HOLDING,
            TestStateMachine.STATE_EQUILIBRATING,
            TestStateMachine.STATE_TEST_RUNNING
        ]:
            return 'pressurizing'
        
        # Estados que dependen del contexto
        if state == TestStateMachine.STATE_PRESSURIZING_COLECTOR:
            if context == TestStateMachine.CONTEXT_INITIAL:
                return 'pressurizing'
            elif context == TestStateMachine.CONTEXT_REPRESSURIZING:
                return 'repressurizing'
            elif context == TestStateMachine.CONTEXT_COMPLETING:
                return 'completing'
            elif context == TestStateMachine.CONTEXT_ABORTING:
                return 'aborting'
        
        if state == TestStateMachine.STATE_DEPRESSURIZING_COLECTOR:
            if context == TestStateMachine.CONTEXT_INITIAL:
                return 'pressurizing'
            elif context == TestStateMachine.CONTEXT_REPRESSURIZING:
                return 'repressurizing'
            elif context == TestStateMachine.CONTEXT_COMPLETING:
                return 'completing'
            elif context == TestStateMachine.CONTEXT_ABORTING:
                return 'aborting'
        
        if state == TestStateMachine.STATE_REPRESSURIZING:
            return 'repressurizing'
        
        # Fallback: presurización inicial
        return 'pressurizing'
    
    def execute_safe_mode_actions(error_type: str) -> None:
        """
        Ejecuta acciones de modo seguro cuando se pierde comunicación.
        ORDEN: 1) Válvulas de ramas, 2) Motor, 3) Válvula proporcional
        
        Args:
            error_type: 'sensor_read' (pérdida lectura sensores) o 'valve_write' (pérdida escritura válvula)
        """
        nonlocal _safe_mode_depress_ramp_start, _safe_mode_valve_start_ma, _test_states_before_safe_mode
        
        # 1. PRIMERO: Guardar estados, contexto y propósito para recuperación completa
        _test_states_before_safe_mode = {}
        for test_id, test_machine in active_test_machines.items():
            _test_states_before_safe_mode[test_id] = {
                'state': test_machine.state,
                'context': test_machine.context,
                'wait_purpose': test_machine.wait_purpose
            }
            
            # Si está en equilibrating, cerrar válvula de la rama
            if test_machine.state == TestStateMachine.STATE_EQUILIBRATING:
                try:
                    from src.poo.helpers import map_branch_id_to_hardware
                    mapped_branch = map_branch_id_to_hardware(test_machine.branch_id, test_machine.mode)
                    hardware.set_valve_onoff(mapped_branch, False)
                    print(f"🛡️ [SAFE-MODE] Válvula de rama {mapped_branch} cerrada (estado: equilibrating)")
                except Exception as e:
                    print(f"⚠️ [SAFE-MODE] Error cerrando válvula de rama {test_machine.branch_id}: {e}")
            # Para otros estados, mantener válvulas como están (no hacer nada)
        
        # 2. SEGUNDO: Apagar motor
        try:
            hardware.set_motor(False)
            print(f"🛡️ [SAFE-MODE-{error_type.upper()}] Motor apagado")
        except Exception as e:
            print(f"⚠️ [SAFE-MODE] Error apagando motor: {e}")
        
        # 3. TERCERO: Abrir válvula proporcional SOLO si es pérdida de lectura de sensores
        if error_type == 'sensor_read':
            try:
                # Obtener posición actual de válvula proporcional
                actuators = hardware.get_actuator_states()
                current_valve_ma = actuators.valve_prop_ma if actuators.valve_prop_ma is not None else 20.0
                
                _safe_mode_valve_start_ma = current_valve_ma
                _safe_mode_depress_ramp_start = time.time()
                
                print(f"🛡️ [SAFE-MODE] Iniciando rampa de despresurización desde {current_valve_ma:.1f}mA")
            except Exception as e:
                print(f"⚠️ [SAFE-MODE] Error obteniendo posición de válvula: {e}")
                _safe_mode_valve_start_ma = 20.0  # Fallback
                _safe_mode_depress_ramp_start = time.time()
        else:  # valve_write
            print(f"🛡️ [SAFE-MODE] No se puede controlar válvula proporcional (pérdida de escritura)")
            _safe_mode_depress_ramp_start = None
            _safe_mode_valve_start_ma = None
        
        # 4. CUARTO: Guardar evento en DB para cada test activo
        error_type_label = 'lectura de sensores' if error_type == 'sensor_read' else 'escritura de válvula proporcional'
        for test_id, test_machine in active_test_machines.items():
            if storage_manager:
                event_message = (
                    f'Modo seguro activado por pérdida de comunicación con {error_type_label}. '
                    f'Válvulas de ramas ajustadas, motor apagado'
                )
                if error_type == 'sensor_read':
                    event_message += ', válvula proporcional en rampa de despresurización'
                else:
                    event_message += ', válvula proporcional no controlable'
                event_message += f'. Test preservado en estado: {test_machine.state}'
                
                storage_manager.save_event(
                    test_id,
                    'communication_error_safe_mode',
                    event_message,
                    None
                )
        
        print(f"🛡️ [SAFE-MODE-{error_type.upper()}] Modo seguro activado. Tests preservados: {list(active_test_machines.keys())}")
    
    while not running_event.is_set():
        start_time = time.time()
        iteration += 1
        
        # 0. Actualizar máquina de estados global
        system_state_machine.update(iteration, active_test_machines)

        # Rehidratar periódicamente (cada ~10 iteraciones)
        if iteration % 10 == 0:
            rehydrate_running_tests()
        
        # 1. Procesar comandos de la HMI (non-blocking)
        try:
            while True:
                cmd = command_queue.get_nowait()
                if cmd['cmd'] == 'START_TEST':
                    test_id = cmd['test_id']
                    branch_id = cmd['branch_id']
                    print(f"\n[CMD] Iniciando test: {test_id} en {cmd['branch_id']}")

                    branch_normalized = normalize_branch_id(branch_id)
                    # Verificar conflictos en la misma rama (tests activos en memoria)
                    if any(normalize_branch_id(tm.branch_id) == branch_normalized for tm in active_test_machines.values()):
                        print(f"  [WARNING] Rama {branch_id} ya tiene un test activo. Solicitud rechazada.")
                        continue

                    # Verificar conflictos con tests persistidos (por ejemplo, recuperándose)
                    conflict_persisted_id = None
                    try:
                        persisted_running = storage_manager.get_running_tests(limit=10)
                        for persisted in persisted_running:
                            if persisted.id == test_id:
                                continue
                            if persisted.status != 'running':
                                continue
                            if normalize_branch_id(persisted.branch) == branch_normalized:
                                if persisted.id not in active_test_machines:
                                    conflict_persisted_id = persisted.id
                                    break
                    except Exception as e:
                        print(f"  [WARNING] No se pudo verificar tests persistidos: {e}")

                    if conflict_persisted_id:
                        print(f"  [WARNING] Rama {branch_id} reservada por test recuperado {conflict_persisted_id}. Solicitud rechazada.")
                        continue
                    
                    # Verificar si el sistema puede aceptar tests
                    if not system_state_machine.can_accept_tests():
                        print(f"  [WARNING] Sistema no puede aceptar tests (estado: {system_state_machine.state})")
                        # Guardar evento de rechazo
                        storage_manager.save_event(
                            test_id, 
                            'test_rejected', 
                            f'Test rechazado - Sistema en estado: {system_state_machine.state}',
                            0
                        )
                        continue  # Saltar este comando
                    
                    # Obtener duración del comando
                    test_type = cmd.get('test_type', '6m')
                    # ✅ Para custom, obtener duration_seconds del comando; para otros tipos se calcula automáticamente
                    planned_duration_seconds = cmd.get('duration_seconds') if test_type == 'custom' else None
                    
                    # Determinar hardware según mode
                    mode = cmd.get('mode', 'automatico')
                    mode_lower = mode.lower() if mode else 'automatico'
                    if mode_lower == 'simulation':
                        print("  [WARNING] Modo 'simulation' recibido pero no soportado. Usando modo 'automatico'.")
                        mode_lower = 'automatico'
                    
                    # ✅ LOGS DE DIAGNÓSTICO
                    print(f"  [DEBUG-HARDWARE] Modo recibido: '{mode}' -> mode_normalizado: '{mode_lower}'")
                    print(f"  [DEBUG-HARDWARE] hardware_instances.keys(): {list(hardware_instances.keys())}")
                    print(f"  [DEBUG-HARDWARE] ¿Hardware ya existe? {mode_lower in hardware_instances}")
                    
                    # Obtener o crear hardware manager para este modo
                    if mode_lower not in hardware_instances:
                        print(f"  [HARDWARE] Creando hardware manager para modo: {mode_lower}")
                        try:
                            hardware_instances[mode_lower] = create_hardware_manager(mode_lower)
                            print(f"  [HARDWARE] ✓ Hardware manager creado: {type(hardware_instances[mode_lower]).__name__}")
                        except Exception as e:
                            print(f"  [HARDWARE] ❌ Error creando hardware para modo '{mode_lower}': {e}")
                            import traceback
                            traceback.print_exc()
                            print("  [HARDWARE] Solicitud de inicio de test rechazada por error de hardware.")
                            continue
                    else:
                        # ✅ LOG cuando se reutiliza hardware existente
                        print(f"  [HARDWARE] Reutilizando hardware existente para modo '{mode_lower}': {type(hardware_instances[mode_lower]).__name__}")
                    
                    test_hardware = hardware_instances[mode_lower]
                    
                    # ✅ LOGS DE DIAGNÓSTICO
                    print(f"  [DEBUG-HARDWARE] Hardware usado: {type(test_hardware).__name__}")
                    print(f"  [DEBUG-HARDWARE] Hardware ID: {id(test_hardware)}")
                    
                    hardware_type = 'real'
                    
                    # Crear TestStateMachine con todos los atributos del payload
                    test_machine = TestStateMachine(
                        test_id=test_id,
                        branch_id=cmd['branch_id'],
                        setpoint_bar=cmd['setpoint'],
                        operator=cmd.get('operator', 'Unknown'),
                        test_type=test_type,
                        unit=cmd.get('unit', 'bar'),
                        pe_bar=cmd.get('pe_bar', cmd['setpoint']),
                        pn_bar=cmd.get('pn_bar', 0),
                        alpha=cmd.get('alpha'),
                        planned_duration_seconds=planned_duration_seconds,  # ✅ Duración planificada
                        mode=mode_lower,
                        diameter_mm=cmd.get('diameter_mm'),
                        thickness_mm=cmd.get('thickness_mm'),
                        designacion_tubo=cmd.get('designacion_tubo'),
                        nro_lote=cmd.get('nro_lote'),
                        hardware_type=hardware_type,
                        hardware=test_hardware,  # ✅ Usar hardware específico del modo
                        colector_manager=colector_manager,
                        storage_manager=storage_manager,
                        data_manager=data_manager,
                        ramp_controller=ramp_controller,
                        shared_state=shared_state,
                    )
                    
                    active_test_machines[test_id] = test_machine
                    
                    # Debug
                    print(f"[DEBUG] TestStateMachine creado para {test_id}:")
                    print(f"  - test_type: '{test_type}'")
                    print(f"  - operator: '{cmd.get('operator', 'Unknown')}'")
                    print(f"  - pn_bar: {cmd.get('pn_bar', 0)}")
                    print(f"  - pe_bar: {cmd['setpoint']}")
                    print(f"  - planned_duration_seconds: {test_machine.planned_duration_seconds}")
                    print(f"  - hardware_type: '{hardware_type}'")
                    print(f"  - hardware_class: {type(test_hardware).__name__}")
                    print(f"  - hardware_id: {id(test_hardware)}")
                    
                    # Crear y guardar Test en base de datos
                    test = Test(
                        id=test_id,
                        operator=cmd.get('operator', 'Unknown'),
                        test_type=test_type,
                        branch=cmd['branch_id'],
                        pn_bar=cmd.get('pn_bar', 0),
                        pe_bar=cmd['setpoint'],
                        start_time=datetime.now(),
                        status='running',
                        designacion_tubo=cmd.get('designacion_tubo'),
                        nro_lote=cmd.get('nro_lote')
                    )
                    
                    # Guardar test en almacenamiento principal (RPi)
                    rpi_success = storage_manager.save_test(test)
                    if rpi_success:
                        print(f"💾 Test creado: {test_id} - {test_type} en {cmd['branch_id']}")
                    
                    # Guardar evento de inicio
                    storage_manager.save_event(test_id, 'test_init', f'Test iniciado - {test_type}', cmd['setpoint'])
                    
                elif cmd['cmd'] == 'ABORT_TEST':
                    test_id = cmd['test_id']
                    if test_id in active_test_machines:
                        print(f"\n[CMD] Abortando test: {test_id}")
                        # Abortar usando método encapsulado
                        active_test_machines[test_id].abort()
        except queue.Empty:
            pass
        
        # 2. Actualizar estado compartido del sistema (UNA VEZ por iteración)
        # Usar el hardware del test que está controlando el colector, o el hardware por defecto
        hardware_for_shared_state = hardware  # Por defecto
        if colector_manager.current_owner and colector_manager.current_owner in active_test_machines:
            # Si hay un test controlando el colector, usar su hardware
            hardware_for_shared_state = active_test_machines[colector_manager.current_owner].hardware
        # 2.a Robustecer lectura de hardware (reintentos ante error I2C)
        MAX_I2C_RETRIES = 2
        read_success = False
        for attempt in range(MAX_I2C_RETRIES + 1):
            try:
                shared_state.update_from_hardware(hardware_for_shared_state)
                read_success = True
                if attempt > 0:
                    print(f"⚠️ Lectura I2C recuperada en intento {attempt + 1}/{MAX_I2C_RETRIES + 1}")
                break
            except SensorReadError as e:
                print(f"⚠️ Error leyendo sensores (intento {attempt + 1}/{MAX_I2C_RETRIES + 1}): {e}")
                if attempt < MAX_I2C_RETRIES:
                    time.sleep(0.05)
                else:
                    print("❌ Lectura de hardware fallida tras múltiples intentos consecutivos. Manteniendo valores seguros.")
            except Exception as e:
                print(f"❌ Error inesperado leyendo hardware: {e}")
                break
        
        # ✅ Asegurar que hardware_status se actualice correctamente
        if not read_success:
            shared_state.mark_invalid(hardware_for_shared_state)
        
        # ✅ Obtener hardware_status (se actualiza en update_from_hardware() si fue exitoso, o en mark_invalid() si falló)
        hardware_status = shared_state.hardware_health or {}
        
        # ✅ Si la lectura fue exitosa, forzar actualización de hardware_status para asegurar valores actuales
        if read_success and hasattr(hardware_for_shared_state, "get_health_status"):
            hardware_status = hardware_for_shared_state.get_health_status()
            shared_state.hardware_health = hardware_status
        
        # ✅ Detectar estado de comunicación (sensores y válvula) - usando solo hardware_status
        sensors_ok = hardware_status.get('sensors_ok', True)
        valve_ok = hardware_status.get('valve_ok', True)
        
        # ✅ VERIFICACIÓN SIMPLE DE VÁLVULA: Si sensores OK pero válvula NO (en safe mode), intentar escritura de prueba
        if _safe_mode_active and sensors_ok and not valve_ok:
            # Intentar escribir el valor actual de la válvula (escritura de prueba)
            current_valve_ma = shared_state.valve_prop_ma if shared_state.valve_prop_ma is not None else 4.0
            try:
                hardware_for_shared_state.set_valve_proportional(current_valve_ma)
                # Si exitoso, actualizar hardware_status (el contador se resetea automáticamente)
                if hasattr(hardware_for_shared_state, "get_health_status"):
                    hardware_status = hardware_for_shared_state.get_health_status()
                    shared_state.hardware_health = hardware_status
                    valve_ok = hardware_status.get('valve_ok', True)
            except Exception:
                pass  # Silencioso, el contador se incrementa automáticamente
        
        # ✅ DEBUG: Log cuando safe mode está activo para diagnosticar por qué no se desactiva
        if _safe_mode_active:
            sensor_errors = hardware_status.get('sensor_errors', 0)
            valve_errors = hardware_status.get('valve_errors', 0)
            print(f"🔍 [DEBUG-RECOVERY] Safe mode activo. sensors_ok={sensors_ok}, valve_ok={valve_ok}, "
                  f"sensor_errors={sensor_errors}, valve_errors={valve_errors}, "
                  f"read_success={read_success}")
        
        # ✅ VERIFICACIÓN TEMPRANA: Si ambos sistemas están OK y safe mode está activo, desactivarlo inmediatamente
        if _safe_mode_active and sensors_ok and valve_ok:
            print(f"✅ [RECOVERY-COMPLETE] Ambos sistemas recuperados, desactivando modo seguro")
            _safe_mode_active = False
            _safe_mode_type = None
            _safe_mode_depress_ramp_start = None
            _safe_mode_valve_start_ma = None
            # Resetear contadores de error
            _sensor_error_start_time = None
            _valve_error_start_time = None
            # Guardar evento de recuperación completa y reiniciar procesos
            for test_id, test_machine in active_test_machines.items():
                if storage_manager:
                    previous_info = _test_states_before_safe_mode.get(test_id)
                    if previous_info:
                        previous_state = previous_info.get('state')
                        previous_context = previous_info.get('context')
                        previous_wait_purpose = previous_info.get('wait_purpose')
                        
                        # Determinar propósito de recuperación
                        recovery_purpose = get_recovery_purpose(
                            previous_state,
                            previous_context,
                            previous_wait_purpose
                        )
                        
                        if recovery_purpose is None:
                            # Estado finalizado, no reiniciar
                            print(f"  ⏭️ [RESTART] Test {test_id}: Estado finalizado ({previous_state}), no se reinicia")
                            continue
                        
                        # Guardar evento
                        storage_manager.save_event(
                            test_id,
                            'communication_recovery_complete',
                            f'Comunicación completa recuperada. Reiniciando desde waiting_for_colector con propósito: {recovery_purpose}. Estado previo: {previous_state}',
                            None
                        )
                        
                        # Reiniciar proceso según propósito determinado
                        print(f"  🔄 [RESTART] Test {test_id}: Reiniciando desde waiting_for_colector con propósito '{recovery_purpose}' (estado previo: {previous_state})")
                        test_machine._transition_to_waiting_for_colector(recovery_purpose)
                        
                        # Resetear variables de tiempo según el propósito
                        test_machine.ramp_start_time = None
                        if recovery_purpose == 'repressurizing':
                            test_machine.repress_fase2_start = None
            _test_states_before_safe_mode = {}
        
        # ✅ Rastrear tiempo de error de sensores
        if not sensors_ok:
            if _sensor_error_start_time is None:
                _sensor_error_start_time = time.time()
                print(f"⏱️ [SENSOR-ERROR] Iniciando contador de timeout: {_sensor_error_start_time:.2f}")
        else:
            # Comunicación recuperada
            if _sensor_error_start_time is not None:
                recovery_time = time.time() - _sensor_error_start_time
                print(f"✅ [SENSOR-RECOVERY] Comunicación recuperada después de {recovery_time:.2f}s")
                _sensor_error_start_time = None
                # Si estaba en modo seguro por sensores, verificar si se puede resetear
                if _safe_mode_active and _safe_mode_type == 'sensor_read':
                    # Solo resetear si la válvula también está OK
                    if valve_ok:
                        _safe_mode_active = False
                        _safe_mode_type = None
                        _safe_mode_depress_ramp_start = None
                        _safe_mode_valve_start_ma = None
                        # Guardar evento de recuperación y reiniciar procesos
                        for test_id, test_machine in active_test_machines.items():
                            if storage_manager:
                                previous_info = _test_states_before_safe_mode.get(test_id)
                                if previous_info:
                                    previous_state = previous_info.get('state')
                                    previous_context = previous_info.get('context')
                                    previous_wait_purpose = previous_info.get('wait_purpose')
                                    
                                    # Determinar propósito de recuperación
                                    recovery_purpose = get_recovery_purpose(
                                        previous_state,
                                        previous_context,
                                        previous_wait_purpose
                                    )
                                    
                                    if recovery_purpose is not None:
                                        storage_manager.save_event(
                                            test_id,
                                            'sensor_recovery_restart',
                                            f'Comunicación con sensores recuperada. Reiniciando desde waiting_for_colector con propósito: {recovery_purpose}. Estado previo: {previous_state}',
                                            None
                                        )
                                        print(f"  🔄 [RESTART] Test {test_id}: Reiniciando desde waiting_for_colector con propósito '{recovery_purpose}' (estado previo: {previous_state})")
                                        test_machine._transition_to_waiting_for_colector(recovery_purpose)
                                        test_machine.ramp_start_time = None
                                        if recovery_purpose == 'repressurizing':
                                            test_machine.repress_fase2_start = None
                        _test_states_before_safe_mode = {}
                    else:
                        # Válvula todavía tiene error, mantener modo seguro pero cambiar tipo
                        print(f"⚠️ [SENSOR-RECOVERY] Sensores OK pero válvula sigue con error, manteniendo modo seguro")
                        _safe_mode_type = 'valve_write'
                        _safe_mode_depress_ramp_start = None
                        _safe_mode_valve_start_ma = None
        
        # ✅ Rastrear tiempo de error de válvula
        if not valve_ok:
            if _valve_error_start_time is None:
                _valve_error_start_time = time.time()
                print(f"⏱️ [VALVE-ERROR] Iniciando contador de timeout: {_valve_error_start_time:.2f}")
        else:
            # Comunicación recuperada
            if _valve_error_start_time is not None:
                recovery_time = time.time() - _valve_error_start_time
                print(f"✅ [VALVE-RECOVERY] Comunicación recuperada después de {recovery_time:.2f}s")
                _valve_error_start_time = None
                # Si estaba en modo seguro por válvula, verificar si se puede resetear
                if _safe_mode_active and _safe_mode_type == 'valve_write':
                    # Solo resetear si los sensores también están OK
                    if sensors_ok:
                        _safe_mode_active = False
                        _safe_mode_type = None
                        # Guardar evento de recuperación y reiniciar procesos
                        for test_id, test_machine in active_test_machines.items():
                            if storage_manager:
                                previous_info = _test_states_before_safe_mode.get(test_id)
                                if previous_info:
                                    previous_state = previous_info.get('state')
                                    previous_context = previous_info.get('context')
                                    previous_wait_purpose = previous_info.get('wait_purpose')
                                    
                                    # Determinar propósito de recuperación
                                    recovery_purpose = get_recovery_purpose(
                                        previous_state,
                                        previous_context,
                                        previous_wait_purpose
                                    )
                                    
                                    if recovery_purpose is not None:
                                        storage_manager.save_event(
                                            test_id,
                                            'valve_recovery_restart',
                                            f'Comunicación con válvula recuperada. Reiniciando desde waiting_for_colector con propósito: {recovery_purpose}. Estado previo: {previous_state}',
                                            None
                                        )
                                        print(f"  🔄 [RESTART] Test {test_id}: Reiniciando desde waiting_for_colector con propósito '{recovery_purpose}' (estado previo: {previous_state})")
                                        test_machine._transition_to_waiting_for_colector(recovery_purpose)
                                        test_machine.ramp_start_time = None
                                        if recovery_purpose == 'repressurizing':
                                            test_machine.repress_fase2_start = None
                        _test_states_before_safe_mode = {}
                    else:
                        # Sensores todavía tienen error, mantener modo seguro pero cambiar tipo
                        print(f"⚠️ [VALVE-RECOVERY] Válvula OK pero sensores siguen con error, manteniendo modo seguro")
                        _safe_mode_type = 'sensor_read'
                        # Iniciar rampa de despresurización si no estaba activa
                        if _safe_mode_depress_ramp_start is None:
                            try:
                                actuators = hardware.get_actuator_states()
                                current_valve_ma = actuators.valve_prop_ma if actuators.valve_prop_ma is not None else 20.0
                                _safe_mode_valve_start_ma = current_valve_ma
                                _safe_mode_depress_ramp_start = time.time()
                                print(f"🛡️ [SAFE-MODE] Iniciando rampa de despresurización desde {current_valve_ma:.1f}mA (cambio de tipo)")
                            except Exception as e:
                                print(f"⚠️ [SAFE-MODE] Error obteniendo posición de válvula: {e}")
                                _safe_mode_valve_start_ma = 20.0
                                _safe_mode_depress_ramp_start = time.time()
        
        # ✅ Verificar timeout y activar modo seguro para sensores
        if (_sensor_error_start_time is not None and 
            not _safe_mode_active and
            (time.time() - _sensor_error_start_time) >= COMMUNICATION_ERROR_TIMEOUT_S):
            _safe_mode_active = True
            _safe_mode_type = 'sensor_read'
            elapsed_error_time = time.time() - _sensor_error_start_time
            print(f"🚨 [SENSOR-ERROR] TIMEOUT alcanzado: {elapsed_error_time:.2f}s sin comunicación")
            execute_safe_mode_actions('sensor_read')
            hardware_status['safe_mode_active'] = True
            hardware_status['safe_mode_triggered_at'] = datetime.now().isoformat()
        
        # ✅ Verificar timeout y activar modo seguro para válvula (solo si no está activo)
        if (_valve_error_start_time is not None and 
            not _safe_mode_active and
            (time.time() - _valve_error_start_time) >= COMMUNICATION_ERROR_TIMEOUT_S):
            _safe_mode_active = True
            _safe_mode_type = 'valve_write'
            elapsed_error_time = time.time() - _valve_error_start_time
            print(f"🚨 [VALVE-ERROR] TIMEOUT alcanzado: {elapsed_error_time:.2f}s sin comunicación")
            execute_safe_mode_actions('valve_write')
            hardware_status['safe_mode_active'] = True
            hardware_status['safe_mode_triggered_at'] = datetime.now().isoformat()
        
        # ✅ Actualizar hardware_status con estado de modo seguro
        if _safe_mode_active:
            hardware_status['safe_mode_active'] = True
            if 'safe_mode_triggered_at' not in hardware_status:
                hardware_status['safe_mode_triggered_at'] = datetime.now().isoformat()
        else:
            hardware_status['safe_mode_active'] = False
        
        # ✅ Continuar rampa de despresurización si modo seguro está activo y es sensor_read
        if _safe_mode_active and _safe_mode_type == 'sensor_read' and _safe_mode_depress_ramp_start is not None:
            from src.poo.helpers import custom_depressurize_ramp
            from src.config import SAFE_MODE_DEPRESS_RAMP_TIME_S
            
            ramp_elapsed = time.time() - _safe_mode_depress_ramp_start
            
            if ramp_elapsed < SAFE_MODE_DEPRESS_RAMP_TIME_S:
                # Continuar rampa
                valve_ma = custom_depressurize_ramp(
                    _safe_mode_valve_start_ma,
                    ramp_elapsed,
                    SAFE_MODE_DEPRESS_RAMP_TIME_S
                )
                try:
                    hardware.set_valve_proportional(valve_ma)
                except Exception as e:
                    print(f"⚠️ [SAFE-MODE] Error ajustando válvula en rampa: {e}")
            else:
                # Rampa completada, asegurar válvula completamente abierta
                try:
                    hardware.set_valve_proportional(4.0)  # 4mA = 100% abierta
                except Exception as e:
                    print(f"⚠️ [SAFE-MODE] Error abriendo válvula completamente: {e}")

        # ✅ Si sensors_ok es False, preparar payload con valores None
        if not sensors_ok:
            sensors_payload = {
                'p_colector': None,
                'p_rama_a': None,
                'p_rama_b': None,
                'temperatura': None
            }

            try:
                actuators_snapshot = hardware_for_shared_state.get_actuator_states()
                motor_on = actuators_snapshot.motor_on
                valve_prop_ma = actuators_snapshot.valve_prop_ma
                valve_rama_a = getattr(actuators_snapshot, 'valve_rama_a_open', None)
                valve_rama_b = getattr(actuators_snapshot, 'valve_rama_b_open', None)
            except Exception:
                motor_on = shared_state.motor_on
                valve_prop_ma = shared_state.valve_prop_ma
                valve_rama_a = None
                valve_rama_b = None
            
            system_payload = {
                'state': system_state_machine.state,
                'state_info': system_state_machine.get_state_info(),
                'iteration': iteration,
                'active_tests': len(active_test_machines),
                'hardware_status': hardware_status,
                'sensors_ok': shared_state.sensors_valid,
                # ✅ Campos de modo seguro
                'safe_mode_active': _safe_mode_active,
                'safe_mode_type': _safe_mode_type,
                'safe_mode_triggered_at': hardware_status.get('safe_mode_triggered_at'),
            }

            tests_payload = []
            for test_machine in active_test_machines.values():
                test_dict = test_machine.to_dict()
                test_dict['pressure_bar'] = None
                test_dict['temperature'] = None
                test_dict['sensors_ok'] = False
                tests_payload.append(test_dict)

            payload = {
                'system': system_payload,
                'tests': tests_payload,
                'sensors': sensors_payload,
                'actuators': {
                    'motor_on': motor_on,
                    'valve_prop_ma': round(valve_prop_ma, 2) if valve_prop_ma is not None else None,
                    'valve_prop_pct': round(get_valve_physical_percent(valve_prop_ma), 1) if valve_prop_ma is not None else None,
                    'valve_rama_a': valve_rama_a,
                    'valve_rama_b': valve_rama_b
                }
            }
            
            try:
                data_queue.put_nowait(payload)
            except queue.Full:
                pass
            
            iteration += 1
            time.sleep(1.0 / CONTROL_FREQUENCY_HZ)
            continue
        
        # 3. Actualizar todas las máquinas de estados (cada test por separado)
        for test_id, test_machine in list(active_test_machines.items()):
            try:
                # ✅ Ejecutar operaciones seguras incluso en modo seguro
                # 1. Verificar finalización por tiempo
                if test_machine._check_duration_completion():
                    continue  # Test completado, ya transicionó
                
                # 2. Actualizar datos de sensores
                test_machine._update_sensor_data()
                
                # 3. Guardar datos según deadband
                test_machine._save_data_if_needed()
                
                # 4. Ejecutar lógica del estado SOLO si NO está en modo seguro
                if not _safe_mode_active:
                    state_method = getattr(test_machine, f'_handle_{test_machine.state}', None)
                    if state_method:
                        try:
                            state_method(iteration)
                            if test_machine.hardware_fault_count:
                                test_machine.hardware_fault_count = 0
                        except (IOError, OSError) as e:
                            print(f"⚠️ {test_id}: error de hardware en estado {test_machine.state}: {e}")
                            test_machine.handle_hardware_fault(e)
                        except Exception as e:
                            print(f"❌ {test_id}: fallo inesperado en estado {test_machine.state}: {e}")
                            traceback.print_exc()
                            test_machine.handle_unexpected_exception(e)
                    else:
                        print(f"  [ERROR] {test_id}: Estado desconocido '{test_machine.state}'")
                        test_machine._handle_unknown_state()
                else:
                    # Modo seguro activo: solo loggear, no ejecutar acciones de hardware
                    print(f"  [SAFE-MODE] Test {test_id} en estado {test_machine.state} (lógica de estado pausada)")
                    
            except Exception as e:
                print(f"❌ {test_id}: fallo inesperado: {e}")
                traceback.print_exc()
        
        # 4. Marcar tests en cleanup para eliminación (después de enviar payload)
        tests_to_remove = []
        for test_id, test_machine in list(active_test_machines.items()):
            if test_machine.state in [
                TestStateMachine.STATE_ABORTED_CLEANUP,
                TestStateMachine.STATE_COMPLETED_CLEANUP,
            ]:
                print(f"  [CLEANUP] Test {test_machine.state}: {test_id} - Marcado para eliminación después de enviar payload")
                
                # Actualizar test en base de datos
                try:
                    test_start_datetime = datetime.fromtimestamp(test_machine.start_time)
                    end_time = datetime.now()
                    
                    # ✅ duration_seconds ahora es el tiempo transcurrido del cronómetro
                    timer_duration_seconds = int(test_machine.timer.get_elapsed_seconds()) if test_machine.timer else 0
                    
                    test = Test(
                        id=test_id,
                        operator=test_machine.operator,
                        test_type=test_machine.test_type,
                        branch=test_machine.branch_id,
                        pn_bar=test_machine.pn_bar,
                        pe_bar=test_machine.pe_bar,
                        start_time=test_start_datetime,
                        end_time=end_time,
                        duration_seconds=timer_duration_seconds,  # ✅ Tiempo transcurrido del cronómetro
                        status='completed'
                        if test_machine.state == TestStateMachine.STATE_COMPLETED_CLEANUP
                        else 'aborted',
                        final_pressure=test_machine.pressure_bar,
                        repress_count=test_machine.repress_count,
                        blackout_events=test_machine.blackout_events,
                        designacion_tubo=test_machine.designacion_tubo,
                        nro_lote=test_machine.nro_lote
                    )
                    
                    # Guardar en base de datos (RPi)
                    rpi_success = storage_manager.save_test(test)
                    if rpi_success:
                        duration_formatted = f"{timer_duration_seconds // 60}:{timer_duration_seconds % 60:02d}"
                        print(f"  [SAVE] ✅ Test {test_id} marcado como '{test.status}' en BD")
                        print(f"  [SAVE] 📊 Datos guardados: Duración cronómetro={duration_formatted} ({timer_duration_seconds}s), "
                              f"Presión final={test.final_pressure:.2f}bar, "
                              f"Represurizaciones={test.repress_count}")
                    else:
                        print(f"  [SAVE] ❌ Error guardando test {test_id} como '{test.status}'")
                        
                except Exception as e:
                    print(f"  [SAVE] ❌ Error actualizando test {test_id} en BD: {e}")
                
                # Marcar para eliminación después de enviar payload
                tests_to_remove.append(test_id)
        
        # 5. Leer actuadores (para payload completo)
        # ✅ Ya no necesitamos leer sensores aquí: shared_state ya tiene todos los valores
        # Usar el hardware del test que está controlando el colector, o el hardware por defecto
        hardware_for_payload = hardware_for_shared_state  # Usar el mismo hardware que para shared_state
        
        # ✅ Capturar excepciones al leer actuadores (Arduino desconectado)
        try:
            actuators = hardware_for_payload.get_actuator_states()
        except (IOError, RuntimeError, Exception) as e:
            # Si hay error de comunicación (Arduino desconectado), usar valores por defecto
            print(f"⚠️ Error leyendo actuadores: {e}")
            print("  Usando valores por defecto para actuadores")
            
            # Crear objetos con valores por defecto para actuadores
            from dataclasses import dataclass
            
            @dataclass
            class FallbackActuators:
                motor_on: bool = False
                valve_prop_ma: float = 4.0
                valve_rama_a_open: bool = False
                valve_rama_b_open: bool = False
                timestamp: float = None
            
            # Intentar crear PlantaActuators si está disponible
            try:
                from src.hardware.planta.planta_hardware_manager import PlantaActuators
                actuators = PlantaActuators(
                    motor_on=False,
                    valve_prop_ma=4.0,
                    valve_rama_a_open=False,
                    valve_rama_b_open=False,
                    status_light_on=False,
                    status_light_states={
                        'colector': 'off',
                        'rama_a': 'off',
                        'rama_b': 'off',
                    },
                    timestamp=time.time()
                )
            except (ImportError, TypeError):
                # Si PlantaActuators no está disponible, usar fallback
                actuators = FallbackActuators(timestamp=time.time())
        
        # 6. Preparar payload para HMI (convertir máquinas a dict)
        # ✅ IMPORTANTE: Crear payload ANTES de eliminar tests para que la HMI reciba el estado cleanup
        # ✅ Usar shared_state como fuente única de verdad para sensores (misma lectura que los tests)
        system_payload = {
            'state': system_state_machine.state,
            'state_info': system_state_machine.get_state_info(),
            'iteration': iteration,
            'active_tests': len(active_test_machines),
            'hardware_status': hardware_status,
            'sensors_ok': shared_state.sensors_valid,
            # ✅ Campos de modo seguro
            'safe_mode_active': _safe_mode_active,
            'safe_mode_type': _safe_mode_type,  # 'sensor_read' o 'valve_write'
            'safe_mode_triggered_at': hardware_status.get('safe_mode_triggered_at'),
        }

        tests_payload = []
        for test_machine in active_test_machines.values():
            test_dict = test_machine.to_dict()
            test_dict['sensors_ok'] = shared_state.sensors_valid
            tests_payload.append(test_dict)

        payload = {
            'system': system_payload,
            'tests': tests_payload,
            'sensors': {
                'p_colector': round(shared_state.p_colector, 2) if shared_state.p_colector is not None else None,
                'p_rama_a': round(shared_state.p_rama_a, 2) if shared_state.p_rama_a is not None else None,
                'p_rama_b': round(shared_state.p_rama_b, 2) if shared_state.p_rama_b is not None else None,
                'temperatura': round(shared_state.temperatura, 1) if shared_state.temperatura is not None else None,
                'timestamp': shared_state.last_read_timestamp,
            },
            'actuators': {
                'motor_on': actuators.motor_on,
                'valve_prop_ma': round(actuators.valve_prop_ma, 2) if actuators.valve_prop_ma is not None else None,
                'valve_prop_pct': round(get_valve_physical_percent(actuators.valve_prop_ma), 1) if actuators.valve_prop_ma is not None else None,
                'valve_rama_a': actuators.valve_rama_a_open if hasattr(actuators, 'valve_rama_a_open') else None,
                'valve_rama_b': actuators.valve_rama_b_open if hasattr(actuators, 'valve_rama_b_open') else None
            }
        }
        
        # 7. Enviar a HMI (non-blocking) - ANTES de eliminar tests
        try:
            data_queue.put_nowait(payload)
        except queue.Full:
            pass  # Skip si la queue está llena
        
        # 8. Eliminar tests en cleanup DESPUÉS de enviar el payload
        # ✅ Esto asegura que la HMI reciba el estado cleanup al menos una vez
        for test_id in tests_to_remove:
            if test_id in active_test_machines:
                del active_test_machines[test_id]
                print(f"  [CLEANUP] Test {test_id} eliminado de memoria después de enviar payload")
        
        # 9. Log cada 5 segundos
        if iteration % 5 == 0:
            # ✅ Manejar valores None en el log (usar shared_state)
            p_col_str = f"{shared_state.p_colector:5.1f}" if shared_state.p_colector is not None else "  --"
            p_a_str = f"{shared_state.p_rama_a:5.1f}" if shared_state.p_rama_a is not None else "  --"
            p_b_str = f"{shared_state.p_rama_b:5.1f}" if shared_state.p_rama_b is not None else "  --"
            t_str = f"{shared_state.temperatura:4.1f}" if shared_state.temperatura is not None else " --"
            valve_ma_str = f"{actuators.valve_prop_ma:.1f}" if actuators.valve_prop_ma is not None else "--"
            valve_pct_str = f"{get_valve_physical_percent(actuators.valve_prop_ma):.0f}" if actuators.valve_prop_ma is not None else "--"
            
            print(
                f"[{iteration:4d}] "
                f"P_col={p_col_str}bar, "
                f"P_A={p_a_str}bar, "
                f"P_B={p_b_str}bar, "
                f"T={t_str}°C, "
                f"Motor={'ON ' if actuators.motor_on else 'OFF'}, "
                f"Valve={valve_ma_str}mA({valve_pct_str}% abierta)"
            )
        
        # 9. Sleep hasta completar el ciclo (frecuencia dinámica)
        elapsed = time.time() - start_time
        cycle_time = 1.0 / CONTROL_FREQUENCY_HZ
        sleep_time = max(0, cycle_time - elapsed)
        time.sleep(sleep_time)
    
    print("✓ Control loop POO detenido")


def main():
    """Función principal."""
    print("=" * 70)
    print("BANCO DE PRUEBAS HIDRÁULICO - VERSIÓN POO")
    print("=" * 70)
    
    # Inicializar sistema de persistencia
    print("\n1. Iniciando sistema de persistencia...")
    storage_manager = DualStorageManager()
    data_manager = DataManager()
    blackout_detector = BlackoutDetector(storage_manager)
    auto_recovery = AutoRecovery(storage_manager, data_manager)
    print("   ✓ Sistema de persistencia inicializado")
    
    # Crear hardware por defecto según entorno (producción vs desarrollo)
    # Los tests individuales crearán su propio hardware según modo
    print("\n2. Iniciando hardware del sistema...")
    hardware = get_default_hardware()
    print(f"   {hardware}")
    print("   ✓ Modo producción: Hardware real (Arduino/planta)")
    print("   Nota: Los ensayos utilizan exclusivamente hardware real")
    
    # Crear máquina de estados global (maneja blackout detection y recovery)
    print("\n3. Inicializando máquina de estados global...")
    system_state_machine = SystemStateMachine(
        hardware=hardware,
        storage_manager=storage_manager,
        blackout_detector=blackout_detector,
        auto_recovery=auto_recovery
    )
    print("   ✓ Máquina de estados global inicializada")
    
    # Crear queues para comunicación bidireccional
    print("\n4. Conectando HMI...")
    data_queue = queue.Queue(maxsize=10)
    command_queue = queue.Queue(maxsize=10)
    set_hardware_data_queue(data_queue, command_queue)
    
    # Conectar storage manager con HMI
    set_storage_manager(storage_manager)
    
    # Event para controlar threads
    running_event = threading.Event()
    
    # Iniciar control loop POO en thread separado
    print("\n5. Iniciando control loop POO...")
    control_thread = threading.Thread(
        target=simple_control_loop_poo,
        args=(hardware, data_queue, command_queue, running_event, storage_manager, data_manager, system_state_machine),
        daemon=True
    )
    control_thread.start()
    
    # Mensaje para el usuario
    print("\n" + "=" * 70)
    print("✓ Sistema listo - VERSIÓN POO")
    print("=" * 70)
    print("\n🌐 Abre tu navegador en: http://localhost:8000")
    print("\n🛑 Presiona Ctrl+C para detener\n")
    print("=" * 70)
    
    # Iniciar servidor HTTP (bloqueante)
    try:
        uvicorn.run(
            app,
            host='0.0.0.0',
            port=8000,
            log_level='warning'  # Menos verbose
        )
    except KeyboardInterrupt:
        print("\n\n🛑 Deteniendo sistema...")
        running_event.set()
        hardware.stop_simulator()
        print("✓ Sistema detenido")


if __name__ == '__main__':
    main()



