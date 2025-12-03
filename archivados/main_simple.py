"""
Main Simple - Demostración Hardware Mock + HMI
==============================================

Script simple que muestra el hardware mock funcionando en la HMI.

Ejecutar:
    python -m src.main_simple
    
Luego abrir navegador en: http://localhost:8000
"""

import time
import threading
import queue
import uvicorn
from typing import Dict, Any
from datetime import datetime

from src.hardware import create_mock_hardware
from src.hmi.app import app, set_hardware_data_queue, set_storage_manager
from src.controllers import create_ramp_controller, TestTimer
from src.utils.ramp_utils import calculate_ramp_valve, custom_depressurize_ramp, presurize_ramp
from src.config import *
from src.persistence.dual_storage import DualStorageManager
from src.persistence.data_manager import DataManager
from src.recovery.blackout_detector import BlackoutDetector
from src.recovery.auto_recovery import AutoRecovery
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData


def get_adaptive_tolerance(setpoint_bar: float) -> float:
    """
    Calcula tolerancia adaptativa según la presión objetivo.
    
    Args:
        setpoint_bar: Presión objetivo en bar
    
    Returns:
        Tolerancia en bar
    """
    if setpoint_bar <= 30:
        return 0.3  # Tolerancia estricta para presiones bajas
    elif setpoint_bar <= 50:
        return 0.5  # Tolerancia media para presiones medias
    else:
        return 0.8  # Tolerancia amplia para presiones altas (>50 bar)


def check_test_duration_completion(test_id: str, test_info: Dict[str, Any]) -> bool:
    """
    Verifica si el test ha alcanzado su tiempo de duración y debe finalizarse.
    
    ✅ CONTROLADOR: El cronómetro ahora es responsabilidad del controlador.
    
    Args:
        test_id: ID del test
        test_info: Información del test
        
    Returns:
        True si el test debe finalizarse por tiempo, False en caso contrario
    """
    # ✅ USAR TIMER DEL CONTROLADOR
    timer = test_info.get('timer')
    if timer is None:
        # Fallback si no hay timer (retrocompatibilidad)
        test_elapsed = test_info.get('test_elapsed_seconds', 0)
        duration_seconds = test_info.get('duration_seconds')
        if duration_seconds and test_elapsed >= duration_seconds:
            test_info['final_test_time'] = test_elapsed
            test_info['final_test_display'] = test_info.get('elapsed_time_display', '--')
            # Solicitar acceso al colector mediante cola FIFO
            colector_manager = test_info.get('colector_manager')
            if colector_manager:
                colector_manager.request_colector(test_id, 'completion')
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'completion'
            test_info['wait_start'] = time.time()
            test_info['completion_reason'] = 'time_completed'
            return True
        return False
    
    duration_seconds = test_info.get('duration_seconds')
    
    # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO USANDO EL TIMER DEL CONTROLADOR
    if timer.should_complete(duration_seconds):
        elapsed = timer.get_elapsed_seconds()
        formatted = timer.get_formatted()
        
        print(f"  [TEST] {test_id}: Test completado por cronómetro ({elapsed:.1f}s/{duration_seconds:.1f}s)")
        
        # ✅ DETENER EL CRONÓMETRO: El controlador detiene el timer
        timer.stop()
        
        # Actualizar test_info con valores finales
        test_info['final_test_time'] = elapsed
        test_info['final_test_display'] = formatted
        
        # ✅ DETENER EL GUARDADO: Marcar que el cronómetro se detuvo
        print(f"  [SYNC] {test_id}: Cronómetro detenido - Guardado de datos desactivado")
        
        # Log de finalización con hora
        from datetime import datetime as dt
        completion_time = dt.now().strftime('%H:%M:%S')
        print(f"  [TEST] {test_id}: ⏰ ENSAYO FINALIZADO A LAS {completion_time} - Duración del ensayo: {formatted}")
        
        # Cambiar estado a finalización a través de la cola del colector
        colector_manager = test_info.get('colector_manager')
        if colector_manager:
            colector_manager.request_colector(test_id, 'completion')
        test_info['state'] = 'waiting_for_colector'
        test_info['wait_purpose'] = 'completion'
        test_info['wait_start'] = time.time()
        test_info['completion_reason'] = 'time_completed'
        
        return True
    
    return False


def map_branch_id_to_hardware(branch_id: str, mode: str) -> str:
    """
    Mapea branch_id a nombre de hardware según el modo.
    
    Args:
        branch_id: ID de rama desde HMI ('1', '2', 'rama_a', etc.)
        mode: 'simulation' o 'normal'
    
    Returns:
        Nombre de rama para hardware ('rama_a', 'rama_b', '1', '2', etc.)
    """
    if mode == 'simulation':
        # En simulación, usar rama_a/rama_b directamente
        if branch_id in ['rama_a', 'rama_b']:
            return branch_id
        # Mapear números a ramas de simulación (escalable)
        branch_mapping = {
            '1': 'rama_a',
            '2': 'rama_b',
            '3': 'rama_a',  # Para futuras expansiones
            '4': 'rama_b',  # Para futuras expansiones
            '5': 'rama_a',  # Para futuras expansiones
            '6': 'rama_b',  # Para futuras expansiones
            '7': 'rama_a',  # Para futuras expansiones
            '8': 'rama_b',  # Para futuras expansiones
        }
        return branch_mapping.get(branch_id, 'rama_a')
    else:
        # En hardware real, usar números directamente
        return branch_id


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
    
    def has_pending_requests(self) -> bool:
        """Verifica si hay tests esperando en la cola."""
        return len(self.queue) > 0


def simple_control_loop(hardware, data_queue: queue.Queue, command_queue: queue.Queue, running_event: threading.Event, storage_manager: DualStorageManager, data_manager: DataManager):
    """
    Loop de control simple que lee hardware, procesa comandos y envía datos a HMI.
    
    Args:
        hardware: MockHardwareManager
        data_queue: Queue para enviar datos a HMI
        command_queue: Queue para recibir comandos de HMI
        running_event: Event para detener el loop
    """
    print(f"✓ Control loop iniciado ({CONTROL_FREQUENCY_HZ} Hz)")
    
    # Crear controlador de rampa para control de presión simple y predecible
    ramp_controller = create_ramp_controller(ramp_duration=90.0)
    print("✓ RampController inicializado (rampa=90s, fine-tune cada 3s)")
    
    # Crear gestor de cola del colector
    colector_manager = ColectorResourceManager()
    print("✓ ColectorResourceManager inicializado (cola FIFO)")
    
    def get_valve_physical_percent(valve_ma):
        """
        Convierte mA a porcentaje físico de APERTURA para válvula NO.
        - 4mA = 100% abierta (despresuriza, seguro)
        - 20mA = 0% abierta (cerrada, presuriza)
        """
        return 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
    
    iteration = 0
    active_tests = {}  # {test_id: {'branch': 'rama_a', 'setpoint': 50.0, 'state': 'pressurizing'}}
    
    while not running_event.is_set():
        start_time = time.time()
        iteration += 1
        
        # Procesar comandos de la HMI (non-blocking)
        try:
            while True:
                cmd = command_queue.get_nowait()
                if cmd['cmd'] == 'START_TEST':
                    test_id = cmd['test_id']
                    print(f"\n[CMD] Iniciando test: {test_id} en {cmd['branch_id']}")
                    
                    # Obtener duración del comando
                    test_type = cmd.get('test_type', '6m')
                    duration_seconds = cmd.get('duration_seconds')
                    
                    # ✅ CREAR TIMER DEL CONTROLADOR: El cronómetro ahora es responsabilidad del controlador
                    timer = TestTimer()
                    
                    active_tests[test_id] = {
                        'test_id': test_id,  # Agregar test_id al dict
                        'branch': cmd['branch_id'],
                        'setpoint': cmd['setpoint'],
                        'state': 'starting',
                        'start_time': time.time(),
                        'test_type': test_type,  # Agregar tipo
                        'duration_seconds': duration_seconds,  # Agregar duración
                        'test_start_time': None,  # Se establecerá cuando entre en test_running (mantener para compatibilidad)
                        'timer': timer,  # ✅ NUEVO: Timer del controlador
                        'operator': cmd.get('operator', 'Unknown'),  # ✅ Agregar operador
                        'pn_bar': cmd.get('pn_bar', 0),  # ✅ Agregar presión nominal
                        'pe_bar': cmd['setpoint'],  # ✅ Agregar presión de ensayo
                        'repress_count': 0,  # ✅ Inicializar contador de represurizaciones
                        'blackout_events': 0,  # ✅ Inicializar contador de apagones
                        'saved_events': set()  # ✅ Inicializar conjunto de eventos guardados
                    }
                    
                    # 🔍 DEBUG: Verificar que el tipo de test se guardó correctamente
                    print(f"[DEBUG] active_tests creado para {test_id}:")
                    print(f"  - test_type: '{test_type}' (from cmd: {cmd.get('test_type', 'NOT_SET')})")
                    print(f"  - operator: '{cmd.get('operator', 'Unknown')}'")
                    print(f"  - pn_bar: {cmd.get('pn_bar', 0)}")
                    print(f"  - pe_bar: {cmd['setpoint']}")
                    print(f"  - duration_seconds: {duration_seconds}")
                    
                    # CREAR Y GUARDAR TEST EN BASE DE DATOS
                    test = Test(
                        id=test_id,
                        operator=cmd.get('operator', 'Unknown'),
                        test_type=test_type,
                        branch=cmd['branch_id'],
                        pn_bar=cmd.get('pn_bar', 0),
                        pe_bar=cmd['setpoint'],
                        start_time=datetime.now(),
                        status='running'
                    )
                    
                    # Guardar test en almacenamiento principal (RPi)
                    if storage_manager.save_test(test):
                        print(f"💾 Test creado: {test_id} - {test_type} en {cmd['branch_id']}")
                    
                    # Guardar evento de inicio
                    storage_manager.save_event(test_id, 'test_start', f'Test iniciado - {test_type}', cmd['setpoint'])
                elif cmd['cmd'] == 'ABORT_TEST':
                    test_id = cmd['test_id']
                    if test_id in active_tests:
                        print(f"\n[CMD] Abortando test: {test_id}")
                        # Solicitar colector para abortar y siempre ir a espera
                        colector_manager.request_colector(test_id, 'aborting')
                        active_tests[test_id]['state'] = 'waiting_for_colector'
                        active_tests[test_id]['wait_purpose'] = 'aborting'
                        active_tests[test_id]['wait_start'] = time.time()
                        print(f"  [ABORT] {test_id}: Solicitando colector para secuencia de aborto...")
                        
                        # ✅ DETENER EL GUARDADO: Marcar que el cronómetro se detuvo por aborto - CONTROLADOR
                        timer = active_tests[test_id].get('timer')
                        if timer is not None:
                            timer.reset()
                            print(f"  [TIMER] {test_id}: Test abortado - Timer reseteado (controlador)")
                        else:
                            # Fallback si no hay timer
                            if active_tests[test_id].get('test_start_time') is not None:
                                active_tests[test_id]['test_start_time'] = None
                        print(f"  [SYNC] {test_id}: Test abortado - Guardado de datos desactivado")
                        
                        # Nota: No remover de la cola aquí; el aborto usará la misma cola FIFO
        except queue.Empty:
            pass
        
        # Controlar hardware según tests activos
        for test_id, test_info in list(active_tests.items()):
            control_test_hardware(hardware, test_info, iteration, ramp_controller, colector_manager, storage_manager, data_manager)
        
        # Limpiar tests abortados y completados
        for test_id, test_info in list(active_tests.items()):
            if test_info.get('state') in ['aborted_cleanup', 'completed_cleanup']:
                print(f"  [CLEANUP] Removiendo test {test_info.get('state')}: {test_id}")
                
                # ✅ ACTUALIZAR TEST EN BASE DE DATOS ANTES DE ELIMINAR
                try:
                    if test_info.get('state') == 'completed_cleanup':
                        # Calcular tiempo real transcurrido desde el inicio del test
                        start_time = datetime.fromtimestamp(test_info.get('start_time', time.time()))
                        end_time = datetime.now()
                        real_duration_seconds = int((end_time - start_time).total_seconds())
                        
                        # Crear objeto Test actualizado con estado completado
                        test = Test(
                            id=test_id,
                            operator=test_info.get('operator', 'Unknown'),
                            test_type=test_info.get('test_type', 'unknown'),
                            branch=test_info.get('branch', 'unknown'),  # ✅ Usar 'branch' en lugar de 'branch_id'
                            pn_bar=test_info.get('pn_bar', 0),
                            pe_bar=test_info.get('pe_bar', 0),
                            start_time=start_time,  # ✅ Convertir timestamp
                            end_time=end_time,
                            duration_seconds=real_duration_seconds,  # ✅ Tiempo real transcurrido
                            status='completed',  # ✅ Estado final correcto
                            final_pressure=test_info.get('pressure_bar', 0),  # ✅ Usar clave correcta
                            repress_count=test_info.get('repress_count', 0),
                            blackout_events=test_info.get('blackout_events', 0)
                        )
                        
                        # Guardar en base de datos
                        if storage_manager.save_test(test):
                            duration_formatted = f"{real_duration_seconds // 60}:{real_duration_seconds % 60:02d}"
                            print(f"  [SAVE] ✅ Test {test_id} marcado como 'completed' en BD")
                            print(f"  [SAVE] 📊 Datos guardados: Duración real={duration_formatted} ({real_duration_seconds}s), "
                                  f"Presión final={test.final_pressure:.2f}bar, "
                                  f"Represurizaciones={test.repress_count}")
                        else:
                            print(f"  [SAVE] ❌ Error guardando test {test_id} como 'completed'")
                            
                    elif test_info.get('state') == 'aborted_cleanup':
                        # Calcular tiempo real transcurrido desde el inicio del test
                        start_time = datetime.fromtimestamp(test_info.get('start_time', time.time()))
                        end_time = datetime.now()
                        real_duration_seconds = int((end_time - start_time).total_seconds())
                        
                        # Crear objeto Test actualizado con estado abortado
                        test = Test(
                            id=test_id,
                            operator=test_info.get('operator', 'Unknown'),
                            test_type=test_info.get('test_type', 'unknown'),
                            branch=test_info.get('branch', 'unknown'),  # ✅ Usar 'branch' en lugar de 'branch_id'
                            pn_bar=test_info.get('pn_bar', 0),
                            pe_bar=test_info.get('pe_bar', 0),
                            start_time=start_time,  # ✅ Convertir timestamp
                            end_time=end_time,
                            duration_seconds=real_duration_seconds,  # ✅ Tiempo real transcurrido
                            status='aborted',  # ✅ Estado final correcto
                            final_pressure=test_info.get('pressure_bar', 0),  # ✅ Usar clave correcta
                            repress_count=test_info.get('repress_count', 0),
                            blackout_events=test_info.get('blackout_events', 0)
                        )
                        
                        # Guardar en base de datos
                        if storage_manager.save_test(test):
                            duration_formatted = f"{real_duration_seconds // 60}:{real_duration_seconds % 60:02d}"
                            print(f"  [SAVE] ✅ Test {test_id} marcado como 'aborted' en BD")
                            print(f"  [SAVE] 📊 Datos guardados: Duración real={duration_formatted} ({real_duration_seconds}s), "
                                  f"Presión final={test.final_pressure:.2f}bar, "
                                  f"Represurizaciones={test.repress_count}")
                        else:
                            print(f"  [SAVE] ❌ Error guardando test {test_id} como 'aborted'")
                            
                except Exception as e:
                    print(f"  [SAVE] ❌ Error actualizando test {test_id} en BD: {e}")
                
                # Eliminar de memoria después de guardar en BD
                del active_tests[test_id]
        
        # Leer sensores
        sensors = hardware.read_all_sensors()
        actuators = hardware.get_actuator_states()
        
        # Crear payload para HMI (datos completos del controlador)
        payload = {
            'system': {
                'state': 'SIMULACION',
                'iteration': iteration,
                'active_tests': len(active_tests)
            },
            'tests': list(active_tests.values()),  # ← Datos del controlador con presión actualizada
            'sensors': {  # ← AGREGAR: Datos de sensores para pestaña sistema
                'p_colector': round(sensors.p_colector, 2),
                'p_rama_a': round(sensors.p_rama_a, 2),
                'p_rama_b': round(sensors.p_rama_b, 2),
                'temperatura': round(sensors.temperatura, 1)
            },
            'actuators': {  # ← AGREGAR: Datos de actuadores para pestaña sistema
                'motor_on': actuators.motor_on,
                'valve_prop_ma': round(actuators.valve_prop_ma, 2),
                'valve_prop_pct': round(get_valve_physical_percent(actuators.valve_prop_ma), 1),
                'valve_rama_a': actuators.valve_rama_a_open,
                'valve_rama_b': actuators.valve_rama_b_open
            }
        }
        
        
        # Enviar a HMI (non-blocking)
        try:
            data_queue.put_nowait(payload)
        except queue.Full:
            pass  # Skip si la queue está llena
        
        # Log cada 5 segundos
        if iteration % 5 == 0:
            print(
                f"[{iteration:4d}] "
                f"P_col={sensors.p_colector:5.1f}bar, "
                f"P_A={sensors.p_rama_a:5.1f}bar, "
                f"P_B={sensors.p_rama_b:5.1f}bar, "
                f"T={sensors.temperatura:4.1f}°C, "
                f"Motor={'ON ' if actuators.motor_on else 'OFF'}, "
                f"Valve={actuators.valve_prop_ma:.1f}mA({get_valve_physical_percent(actuators.valve_prop_ma):.0f}% abierta)"
            )
        
        # Sleep hasta completar el ciclo (frecuencia dinámica)
        elapsed = time.time() - start_time
        cycle_time = 1.0 / CONTROL_FREQUENCY_HZ
        sleep_time = max(0, cycle_time - elapsed)
        time.sleep(sleep_time)
    
    print("✓ Control loop detenido")


def custom_depressurize_ramp(start_ma: float, elapsed: float, duration: float) -> float:
    """
    Rampa personalizada para despresurización de aborto.
    
    Args:
        start_ma: Valor inicial en mA (ej: 20.0)
        elapsed: Tiempo transcurrido en segundos
        duration: Duración total de la rampa en segundos
    
    Returns:
        Valor actual en mA
    """
    if elapsed >= duration:
        return 4.0  # Completamente abierta
    
    # Rampa lineal: start_ma → 4.0 mA
    progress = elapsed / duration
    return start_ma - (start_ma - 4.0) * progress


def update_test_sensor_data(hardware, test_info):
    """
    Actualiza los datos de sensores del test de forma centralizada.
    Esta función debe ser llamada en TODOS los estados para mantener datos consistentes.
    
    Args:
        hardware: Instancia del hardware
        test_info: Diccionario con información del test
    """
    try:
        # Leer presión de la rama correspondiente
        branch = test_info['branch']
        p_branch = hardware.read_pressure(branch)
        test_info['pressure_bar'] = p_branch
        
        # Leer temperatura del sistema
        sensors = hardware.read_all_sensors()
        test_info['temperature'] = sensors.temperatura
        
        # Leer estado de actuadores para información adicional
        actuators = hardware.get_actuator_states()
        
        # Actualizar información de la rama específica
        if branch == 'rama_a':
            test_info['valve_rama_a'] = actuators.valve_rama_a_open
        elif branch == 'rama_b':
            test_info['valve_rama_b'] = actuators.valve_rama_b_open
        
        # ✅ TIEMPO 1: Tiempo total del test (para historial)
        test_info['total_elapsed_seconds'] = time.time() - test_info['start_time']
        
        # ✅ TIEMPO 2: Tiempo de ensayo (cronómetro para HMI) - CONTROLADOR
        # El cronómetro ahora es responsabilidad del controlador
        timer = test_info.get('timer')
        if timer is not None:
            # ✅ USAR TIMER DEL CONTROLADOR: Actualizar test_info con valores del timer
            timer.update_test_info(test_info)
        else:
            # Fallback si no hay timer (retrocompatibilidad)
            if test_info.get('test_start_time'):
                # ✅ NO actualizar si el test ya finalizó (durante despresurización)
                if test_info.get('final_test_time') is not None:
                    # Test ya completado, mantener tiempo final
                    test_info['test_elapsed_seconds'] = test_info['final_test_time']
                    test_info['elapsed_time_display'] = test_info.get('final_test_display', '--')
                else:
                    # Test todavía corriendo, actualizar normalmente
                    elapsed_seconds = time.time() - test_info['test_start_time']
                    test_info['test_elapsed_seconds'] = elapsed_seconds
                    
                    # ✅ ENVIAR TIEMPO YA FORMATEADO
                    minutes = int(elapsed_seconds // 60)
                    seconds = int(elapsed_seconds % 60)
                    test_info['elapsed_time_display'] = f"{minutes:02d}:{seconds:02d}"
                
            else:
                test_info['test_elapsed_seconds'] = 0
                test_info['elapsed_time_display'] = '--'
            
        # Log de actualización (solo cada 5 segundos para no saturar)
        if 'last_sensor_update' not in test_info or time.time() - test_info['last_sensor_update'] >= 5:
            print(f"  [SENSORS] {test_info.get('test_id', 'unknown')}: P={p_branch:.2f}bar, T={sensors.temperatura:.1f}°C")
            test_info['last_sensor_update'] = time.time()
            
    except Exception as e:
        print(f"  [ERROR] Error actualizando sensores para test {test_info.get('test_id', 'unknown')}: {e}")


def control_test_hardware(hardware, test_info: dict, iteration: int, ramp_controller, colector_manager: ColectorResourceManager, storage_manager: DualStorageManager, data_manager: DataManager):
    """
    Controla el hardware para un test activo (VERSIÓN NO BLOQUEANTE CON COLA).
    
    Lógica de control por rampa temporal NO bloqueante:
    - Solicitar acceso al colector (cola FIFO)
    - Abrir válvula rama ANTES de presurizar (llenado simultáneo)
    - Control por rampa temporal (4→20mA en 90s) PASO A PASO
    - Auto-detección al alcanzar setpoint
    - Ajuste fino si se pasa de rosca
    - Cerrar rama cuando alcanza setpoint (evita golpe de ariete)
    - Despresurizar colector post-test (preparar para próximo)
    - Liberar colector para siguiente test en cola
    
    IMPORTANTE: Esta versión NO bloqueante actualiza la válvula en cada iteración
    del loop principal (1 Hz), permitiendo que la HMI reciba datos en tiempo real.
    
    Args:
        hardware: MockHardwareManager
        test_info: Información del test activo
        iteration: Número de iteración actual
        ramp_controller: RampController (no usado en versión no bloqueante)
        colector_manager: Gestor de cola del colector
    """
    branch = test_info['branch']
    setpoint = test_info['setpoint']
    state = test_info['state']
    test_id = test_info.get('test_id', 'unknown')
    elapsed = time.time() - test_info['start_time']
    
    # PERSISTENCIA DE DATOS CON DEADBAND
    current_pressure = test_info.get('pressure_bar', 0)
    current_temperature = test_info.get('temperature', 0)
    current_time = time.time()
    # Enlazar colector_manager para rutas que requieren cola (completion/aborting)
    test_info.setdefault('colector_manager', colector_manager)
    
    # Guardar evento cuando entra a waiting_for_colector
    if state == 'waiting_for_colector':
        event_key = f"{test_id}_waiting_enter_{test_info.get('wait_purpose')}"
        if event_key not in test_info.get('saved_events', set()):
            storage_manager.save_event(
                test_id, 
                'waiting_for_colector_enter',
                f"Esperando colector - propósito: {test_info.get('wait_purpose')}, posición: {colector_manager.get_queue_position(test_id)}",
                current_pressure
            )
            test_info.setdefault('saved_events', set()).add(event_key)
    
    # Verificar si debe guardar datos según deadband
    test_type = test_info.get('test_type', '6m')  # ✅ Usar '6m' como valor por defecto más común
    
    # 🔍 DEBUG: Log detallado para identificar problemas
    print(f"[DEBUG] should_save_data check:")
    print(f"  - test_id: {test_id}")
    print(f"  - test_type: '{test_type}' (from test_info: {test_info.get('test_type', 'NOT_SET')})")
    print(f"  - current_pressure: {current_pressure:.3f} bar")
    print(f"  - current_temperature: {current_temperature:.1f} °C")
    print(f"  - current_time: {current_time:.1f}")
    
    should_save = data_manager.should_save_data(
        test_id, test_type, current_pressure, current_time, 
        test_info.get('test_start_time'), 
        test_info.get('state')  # ← Agregar el estado del test
    )
    print(f"  - should_save_data result: {should_save}")
    
    if should_save:
        print(f"[DEBUG] ✅ Guardando datos de sensores (cronómetro activo):")
        print(f"  - Presión: {current_pressure:.3f} bar")
        print(f"  - Temperatura: {current_temperature:.1f} °C")
        print(f"  - Estado válvula: {test_info.get('valve_state', 'None')}")
        print(f"  - Estado motor: {test_info.get('motor_state', 'None')}")
        print(f"  - Cronómetro activo desde: {test_info.get('test_start_time', 'No iniciado')}")
        
        # Crear objeto SensorData
        sensor_data = data_manager.create_sensor_data(
            test_id=test_id,
            pressure_bar=current_pressure,
            temperature_c=current_temperature,
            valve_state=test_info.get('valve_state'),
            motor_state=test_info.get('motor_state'),
            test_start_time=test_info.get('test_start_time')  # ✅ Pasar el tiempo de inicio del cronómetro
        )
        
        # Guardar en almacenamiento principal (RPi)
        if storage_manager.save_sensor_data(sensor_data):
            print(f"💾 Datos guardados: {test_id} - P={current_pressure:.2f}bar, T={current_temperature:.1f}°C")
        else:
            print(f"❌ Error guardando datos de sensores para {test_id}")
    else:
        print(f"[DEBUG] ❌ NO se guardan datos - cronómetro no activo o deadband no activado")
    
    # Guardar eventos críticos inmediatamente (evitar duplicados)
    if state in ['out_of_band', 'test_complete', 'test_aborted']:
        # Solo guardar evento si no se ha guardado ya para este estado
        event_key = f"{test_id}_{state}"
        if event_key not in test_info.get('saved_events', set()):
            event_type = f"test_{state}"
            description = f"Test {state} - P={current_pressure:.2f}bar"
            storage_manager.save_event(test_id, event_type, description, current_pressure)
            
            # Marcar como guardado
            if 'saved_events' not in test_info:
                test_info['saved_events'] = set()
            test_info['saved_events'].add(event_key)
            print(f"📝 Evento guardado: {event_type} para {test_id}")
    
    if state == 'starting':
        # Solicitar acceso al colector y siempre ir a espera
        colector_manager.request_colector(test_id, 'pressurizing')
        test_info['state'] = 'waiting_for_colector'
        test_info['wait_purpose'] = 'pressurizing'
        test_info['wait_start'] = time.time()
        print(f"  [TEST] {test_id}: Solicitando colector para presurización inicial...")
    
    elif state == 'waiting_for_colector':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # ESTADO DE ESPERA: Verificar si ahora tiene acceso
        if colector_manager.is_available_for(test_id):
            # Acceso otorgado, proceder según propósito
            purpose = test_info.get('wait_purpose', 'pressurizing')
            wait_time = time.time() - test_info['wait_start']
            
            print(f"  [TEST] {test_id}: Acceso al colector obtenido después de {wait_time:.1f}s")
            
            # Guardar evento de salida de waiting_for_colector
            event_key = f"{test_id}_waiting_exit_{purpose}"
            if event_key not in test_info.get('saved_events', set()):
                storage_manager.save_event(
                    test_id,
                    'waiting_for_colector_exit',
                    f"Colector obtenido - propósito: {purpose}, tiempo espera: {wait_time:.1f}s",
                    test_info.get('pressure_bar', 0)
                )
                test_info.setdefault('saved_events', set()).add(event_key)
            
            if purpose == 'pressurizing':
                # Iniciar presurización usando estado unificado
                hardware.set_motor(True)
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, True)
                
                test_info['state'] = 'pressurizing'
                test_info['pressurize_context'] = 'initial'
                test_info['ramp_start_time'] = time.time()
                test_info['ramp_target'] = setpoint * 1.015
                test_info['ramp_valve_ma'] = 4.0
                test_info['ramp_rate'] = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
                test_info['fine_tune_iterations'] = 0
                test_info['fine_tune_last_adjust'] = None
                test_info['time_in_band_start'] = None
                
                print(f"  [TEST] {test_id}: {branch} ABIERTA, iniciando presurización...")
                
            elif purpose == 'repressurizing':
                # ENCENDER MOTOR para represurización
                hardware.set_motor(True)
                print(f"  [REPRESS] {test_id}: Motor ON - Acceso al colector obtenido, iniciando represurización...")
                
                # Inicializar variables de represurización
                p_rama_actual = test_info['pressure_bar']
                test_info['repress_target_fase1'] = p_rama_actual
                
                # Iniciar fase 1 de represurización con estado unificado
                test_info['state'] = 'pressurizing'
                test_info['pressurize_context'] = 'repress_phase1'
                test_info['ramp_start_time'] = time.time()
                test_info['ramp_valve_ma'] = 4.0
                print(f"  [REPRESS-F1] {test_id}: Presurizar colector hasta {p_rama_actual:.2f}bar (rama cerrada)")
            elif purpose == 'completion':
                # Iniciar finalización por tiempo
                hardware.set_motor(True)
                test_info['state'] = 'completing_phase1'
                test_info['completion_start'] = time.time()
                test_info.setdefault('completion_reason', 'time_completed')
            elif purpose == 'aborting':
                # Iniciar secuencia de aborto
                hardware.set_motor(True)
                test_info['state'] = 'aborting_phase1'
                test_info['abort_phase1_start'] = time.time()
        else:
            # Seguir esperando, log cada 10s
            wait_time = time.time() - test_info['wait_start']
            if int(wait_time) % 10 == 0 and wait_time > 0:
                position = colector_manager.get_queue_position(test_id)
                print(f"  [WAIT] {test_id}: Esperando colector ({wait_time:.0f}s, posición {position})")
    
    elif state == 'pressurizing':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # Detectar contexto de presurización: 'initial', 'repress_phase1', 'completion_phase1', 'abort_phase1'
        pressurize_context = test_info.get('pressurize_context', 'initial')
        
        # Verificar que tiene acceso al colector
        if not colector_manager.is_available_for(test_id):
            # Perdió acceso (no debería pasar), volver a espera
            test_info['state'] = 'waiting_for_colector'
            wait_purpose_map = {
                'initial': 'pressurizing',
                'repress_phase1': 'repressurizing',
                'completion_phase1': 'completion',
                'abort_phase1': 'aborting'
            }
            test_info['wait_purpose'] = wait_purpose_map.get(pressurize_context, 'pressurizing')
            test_info['wait_start'] = time.time()
            print(f"  [ERROR] {test_id}: Perdió acceso al colector, volviendo a cola")
            return
        
        # Configurar parámetros según contexto
        if pressurize_context == 'initial':
            # Presurización inicial: rama abierta, target setpoint*1.015, siguiente fine_tuning
            branch_open = True
            use_branch_pressure = True
            log_prefix = "[RAMP]"
            ramp_time = INITIAL_PRESSURIZE_RAMP_TIME_S
            
            # Usar presión de rama
            p_measure = test_info['pressure_bar']  # Presión de rama ya actualizada
            target_p = test_info.get('ramp_target', setpoint * 1.015)
            error = target_p - p_measure
            tolerance = get_adaptive_tolerance(setpoint)  # Tolerancia adaptativa
            
            next_state = 'fine_tuning'
            timeout_state = 'error'
        else:
            # Presurización fase 1 (repress/completion/abort): rama cerrada, target igualar rama
            branch_open = False
            use_branch_pressure = False
            ramp_time = INITIAL_PRESSURIZE_RAMP_TIME_S
            
            p_colector = hardware.read_pressure('colector')
            p_rama = hardware.read_pressure(branch)
            
            # Leer presión objetivo según contexto
            if pressurize_context == 'repress_phase1':
                target_p = test_info.get('repress_target_fase1', p_rama)
                log_prefix = "[REPRESS-F1]"
                next_state = None  # Se maneja internamente cambiando fase
                timeout_state = None
            elif pressurize_context == 'completion_phase1':
                target_p = test_info.get('completion_target_pressure', p_rama)
                log_prefix = "[COMPLETE-F1]"
                next_state = 'equilibrating_phase2'
                timeout_state = 'equilibrating_phase2'
            else:  # abort_phase1
                target_p = test_info.get('abort_target_pressure', p_rama)
                log_prefix = "[ABORT-F1]"
                next_state = 'equilibrating_phase2'
                timeout_state = 'equilibrating_phase2'
            
            # Para estos contextos, medimos presión de colector vs target (que es presión de rama)
            p_measure = p_colector
            pressure_diff = abs(p_colector - target_p)
            error = target_p - p_colector
            tolerance = 0.5  # ±0.5 bar de tolerancia
        
        # Inicializar si es la primera vez
        if 'ramp_start_time' not in test_info:
            test_info['ramp_start_time'] = time.time()
            if pressurize_context == 'initial':
                test_info['ramp_target'] = target_p
                test_info['ramp_valve_ma'] = 4.0
            else:
                # Para otros contextos, inicializar variables si no existen
                if 'ramp_valve_ma' not in test_info:
                    test_info['ramp_valve_ma'] = 4.0
                if pressurize_context == 'repress_phase1':
                    test_info['repress_target_fase1'] = target_p
        
        ramp_elapsed = time.time() - test_info['ramp_start_time']
        
        # Calcular comando de válvula según tiempo transcurrido (rampa lineal)
        valve_ma = presurize_ramp(ramp_elapsed, ramp_time)
        
        # Actualizar válvula en cada iteración
        test_info['ramp_valve_ma'] = valve_ma
        hardware.set_valve_proportional(valve_ma)
        
        # Log según contexto
        if int(ramp_elapsed) % 5 == 0 and int(ramp_elapsed) >= 5.0:
            percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            if pressurize_context == 'initial':
                print(
                    f"  {log_prefix} t={ramp_elapsed:.1f}s, "
                    f"P={p_measure:.2f}bar (target={target_p:.2f}), "
                    f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
                    f"err={error:+.2f}bar"
                )
            else:
                print(
                    f"  {log_prefix} t={ramp_elapsed:.1f}s, "
                    f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
                    f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
                    f"Δ={pressure_diff:.2f}bar"
                )
        
        # Verificar completado según contexto
        if pressurize_context == 'initial':
            # Presurización inicial: verificar si alcanzó setpoint
            if p_measure >= target_p - tolerance:
                print(f"  {log_prefix} ✓ Alcanzó setpoint: P={p_measure:.2f}bar, valve={valve_ma:.1f}mA → FINE_TUNE")
                test_info['state'] = next_state
                test_info['fine_tune_start'] = time.time()
                test_info['fine_tune_last_adjust'] = time.time()
                # Limpiar flag de contexto
                if 'pressurize_context' in test_info:
                    del test_info['pressurize_context']
            # Verificar timeout de rampa
            elif ramp_elapsed > (ramp_time + 5):  # +5s de margen
                if error > 2.0:  # Error significativo
                    print(f"  {log_prefix} ✗ Timeout: P={p_measure:.2f}bar < target={target_p:.2f}bar (error={error:.2f}bar)")
                    test_info['state'] = timeout_state
                    test_info['error_msg'] = f'Timeout de rampa: error={error:.2f}bar'
                    if 'pressurize_context' in test_info:
                        del test_info['pressurize_context']
                else:
                    # Cerca del target, pasar a ajuste fino
                    print(f"  {log_prefix} Rampa completa ({ramp_elapsed:.1f}s), pasando a ajuste fino")
                    test_info['state'] = next_state
                    test_info['fine_tune_start'] = time.time()
                    test_info['fine_tune_last_adjust'] = time.time()
                    if 'pressurize_context' in test_info:
                        del test_info['pressurize_context']
        else:
            # Presurización fase 1: verificar si colector alcanzó presión de rama
            if pressure_diff <= 0.5:  # ±0.5 bar de tolerancia
                print(f"  {log_prefix} ✓ Colector presurizado: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
                
                # Capturar posición actual de válvula
                current_valve_ma = hardware.get_actuator_states().valve_prop_ma
                
                if pressurize_context == 'repress_phase1':
                    test_info['ramp_valve_ma'] = current_valve_ma
                    # Pasar a EQUILIBRATING_PHASE2 para fase 2 de represurización
                    test_info['state'] = 'equilibrating_phase2'
                    test_info['equilibrate_context'] = 'repressurizing'
                    print(f"  [REPRESS-F1] ✓ Pasando a EQUILIBRATING (repress)...")
                elif pressurize_context == 'completion_phase1':
                    test_info['completion_phase1_final_valve_ma'] = current_valve_ma
                    hardware.set_motor(False)
                    print(f"  {log_prefix} ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
                    test_info['state'] = next_state
                    test_info['equilibrate_context'] = 'completion'
                else:  # abort_phase1
                    test_info['abort_phase1_final_valve_ma'] = current_valve_ma
                    hardware.set_motor(False)
                    print(f"  {log_prefix} ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
                    test_info['state'] = next_state
                    test_info['equilibrate_context'] = 'abort'
                
                # Limpiar flag de contexto y variables de rampa
                if 'pressurize_context' in test_info:
                    del test_info['pressurize_context']
                if 'ramp_start_time' in test_info:
                    del test_info['ramp_start_time']
            # Verificar timeout
            elif ramp_elapsed > (ramp_time + 5):  # +5s de margen
                print(f"  {log_prefix} ⚠️ Timeout: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, procediendo")
                
                # Capturar posición actual de válvula
                current_valve_ma = hardware.get_actuator_states().valve_prop_ma
                
                if pressurize_context == 'repress_phase1':
                    test_info['ramp_valve_ma'] = current_valve_ma
                    # Pasar a EQUILIBRATING_PHASE2 para fase 2 de represurización
                    test_info['state'] = 'equilibrating_phase2'
                    test_info['equilibrate_context'] = 'repressurizing'
                    print(f"  [REPRESS-F1] ⚠️ Timeout, pasando a EQUILIBRATING (repress)...")
                elif pressurize_context == 'completion_phase1':
                    test_info['completion_phase1_final_valve_ma'] = current_valve_ma
                    hardware.set_motor(False)
                    print(f"  {log_prefix} ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
                    test_info['state'] = next_state
                    test_info['equilibrate_context'] = 'completion'
                else:  # abort_phase1
                    test_info['abort_phase1_final_valve_ma'] = current_valve_ma
                    hardware.set_motor(False)
                    print(f"  {log_prefix} ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
                    test_info['state'] = next_state
                    test_info['equilibrate_context'] = 'abort'
                
                # Limpiar flag de contexto y variables de rampa
                if 'pressurize_context' in test_info:
                    del test_info['pressurize_context']
                if 'ramp_start_time' in test_info:
                    del test_info['ramp_start_time']
    
    elif state == 'fine_tuning':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # AJUSTE FINO NO BLOQUEANTE (chequear cada 1.5 segundos)
        current_time = time.time()
        time_since_last_adjust = current_time - test_info.get('fine_tune_last_adjust', 0)
        
        # Solo ajustar cada 1.5 segundos (para dar tiempo a que se estabilice)
        if time_since_last_adjust >= 1.5:
            # Usar presión ya actualizada por update_test_sensor_data
            p_branch = test_info['pressure_bar']
            target_p = test_info['ramp_target']
            error = target_p - p_branch
            tolerance = get_adaptive_tolerance(setpoint)  # Tolerancia adaptativa según presión objetivo
            
            if abs(error) <= tolerance:
                # Dentro de banda → pasar a holding (estabilización)
                test_info['state'] = 'holding'
                test_info['time_in_band_start'] = current_time
                print(f"  [FINE] ✓ En banda: P={p_branch:.2f}bar (±{tolerance:.2f}bar) → HOLDING")
            
            elif test_info['fine_tune_iterations'] >= 25:  # Aumentado de 10 a 25 iteraciones
                # Máximo intentos alcanzado
                if abs(error) < 1.0:
                    # Aceptar si error < 1 bar
                    test_info['state'] = 'holding'
                    test_info['time_in_band_start'] = current_time
                    print(f"  [FINE] Aceptando presión actual (error={error:.2f}bar < 1 bar)")
                else:
                    print(f"  [FINE] ✗ Máximo intentos alcanzado, error={error:.2f}bar")
                    test_info['state'] = 'error'
                    test_info['error_msg'] = f'Fine-tune: error={error:.2f}bar'
            
            else:
                # Ajustar válvula con paso adaptativo según magnitud del error
                abs_error = abs(error)
                if abs_error > 1.0:
                    # Error grande: paso grande (2.0s de rampa)
                    fine_step = test_info['ramp_rate'] * 2.0
                elif abs_error > 0.5:
                    # Error medio: paso normal (1.0s de rampa)
                    fine_step = test_info['ramp_rate'] * 1.0
                else:
                    # Error pequeño: paso fino (0.5s de rampa)
                    fine_step = test_info['ramp_rate'] * 0.5
                
                current_valve = test_info['ramp_valve_ma']
                
                if error > tolerance:
                    # Presión baja → cerrar válvula más (+mA)
                    new_valve = min(current_valve + fine_step, 20.0)
                    action = "cerrar"
                else:
                    # Presión alta (se pasó) → abrir válvula (-mA)
                    new_valve = max(current_valve - fine_step, 4.0)
                    action = "abrir"
                
                test_info['ramp_valve_ma'] = new_valve
                hardware.set_valve_proportional(new_valve)
                test_info['fine_tune_iterations'] += 1
                test_info['fine_tune_last_adjust'] = current_time
                
                percent_open = 100.0 - ((new_valve - 4.0) / 16.0) * 100.0
                print(
                    f"  [FINE] Iter {test_info['fine_tune_iterations']}: "
                    f"P={p_branch:.2f}bar, err={error:+.2f}bar → {action} {fine_step:.4f}mA "
                    f"(valve: {current_valve:.2f} → {new_valve:.2f}mA, {percent_open:.0f}% abierta)"
                )
    
    elif state == 'holding':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # VERIFICAR ESTABILIDAD (cada iteración)
        # Usar presión ya actualizada por update_test_sensor_data
        p_branch = test_info['pressure_bar']
        target_p = test_info['ramp_target']
        error = target_p - p_branch
        tolerance = get_adaptive_tolerance(setpoint)  # Tolerancia adaptativa según presión objetivo
        
        # Tiempo de estabilización adaptativo
        if setpoint > 50:
            stabilization_time = 2.0  # Menos tiempo para presiones altas
        else:
            stabilization_time = 3.0  # Tiempo normal para presiones bajas/medias
        
        if abs(error) <= tolerance:
            # Mantiene en banda
            time_in_band = time.time() - test_info['time_in_band_start']
            
            # Log cada 1 segundo durante holding
            if int(time_in_band) % 1 == 0:
                print(
                    f"  [HOLD] P={p_branch:.2f}bar estable, "
                    f"t={time_in_band:.1f}s/{stabilization_time:.1f}s"
                )
            
            # Verificar si completó estabilización O si el error es aceptable
            if (time_in_band >= stabilization_time) or (abs(error) <= tolerance * 1.5):
                # PRESURIZACIÓN COMPLETA: cerrar rama y despresurizar colector
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, False)
                
                # Log del motivo de cierre
                if time_in_band >= stabilization_time:
                    print(f"  [HOLD] ✓ Estabilización completa: {time_in_band:.1f}s/{stabilization_time:.1f}s")
                else:
                    print(f"  [HOLD] ✓ Error aceptable: {abs(error):.2f}bar <= {tolerance * 1.5:.2f}bar")
                
                # ✅ CRONÓMETRO SE INICIA AQUÍ (cuando se cierra la rama) - CONTROLADOR
                timer = test_info.get('timer')
                if timer is not None:
                    timer.start()
                    print(f"  [TIMER] {test_id}: CRONÓMETRO INICIADO (controlador)")
                else:
                    # Fallback si no hay timer (retrocompatibilidad)
                    test_info['test_start_time'] = time.time()
                    print(f"  [DEBUG] {test_id}: CRONÓMETRO INICIADO - test_start_time={test_info['test_start_time']}")
                
                # Mantener test_start_time para compatibilidad con código existente
                if timer is not None:
                    test_info['test_start_time'] = timer.start_time if timer.start_time else time.time()
                print(f"  [SYNC] {test_id}: Cronómetro iniciado - Guardado de datos activado")
                
                # Inicializar rampa de despresurización
                test_info['state'] = 'depressurizing_colector'
                
                # Determinar contexto según si viene de represurización
                if test_info.get('from_repressurizing', False):
                    test_info['depress_context'] = 'after_repress'
                    del test_info['from_repressurizing']  # Limpiar flag
                else:
                    test_info['depress_context'] = 'initial'
                
                test_info['depress_start'] = time.time()
                test_info['depress_ramp_start'] = time.time()
                test_info['depress_start_valve'] = test_info.get('ramp_valve_ma', 20.0)  # Posición actual
                
                # APAGAR MOTOR INMEDIATAMENTE (salvo que haya tests en cola)
                if not colector_manager.has_pending_requests():
                    hardware.set_motor(False)
                    print(f"  [TEST] ✓ Presurización completa: P={p_branch:.2f}bar, {branch} AISLADA")
                    print(f"  [TEST] Motor OFF - Despresurización iniciada (rampa {DEPRESSURIZE_RAMP_TIME_S:.0f}s)...")
                else:
                    print(f"  [TEST] ✓ Presurización completa: P={p_branch:.2f}bar, {branch} AISLADA")
                    print(f"  [TEST] Motor mantiene ON - Tests en cola esperando, despresurización iniciada (rampa {DEPRESSURIZE_RAMP_TIME_S:.0f}s)...")
        else:
            # Salió de banda → volver a ajuste fino
            test_info['state'] = 'fine_tuning'
            test_info['fine_tune_iterations'] = 0
            test_info['fine_tune_last_adjust'] = time.time()
            print(f"  [HOLD] Salió de banda: P={p_branch:.2f}bar, err={error:+.2f}bar → FINE_TUNE")
    
    elif state == 'depressurizing_colector':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # Detectar contexto de despresurización: 'initial', 'after_repress', 'completion', 'abort'
        depress_context = test_info.get('depress_context', 'initial')
        
        # Configurar parámetros según contexto
        if depress_context in ['completion', 'abort']:
            # Despresurización final: rama abierta, 5s de rampa
            ramp_time = 5.0
            branch_open = True
            pressure_threshold = 0.5  # Verificar presión de rama
            log_prefix = "[COMPLETE-F3]" if depress_context == 'completion' else "[ABORT-F3]"
            next_state_complete = 'completed_cleanup'
            next_state_abort = 'aborted_cleanup'
        else:
            # Despresurización inicial o después de represurización: rama cerrada, 30s de rampa
            ramp_time = 30.0  # Usar 30s para despresurización inicial del colector
            branch_open = False
            pressure_threshold = 2.0  # Verificar presión de colector
            log_prefix = "[DEPRESS-FINAL]" if depress_context == 'after_repress' else "[DEPRESS]"
            next_state_complete = 'test_running'
            next_state_abort = None  # No aplica para initial/after_repress
        
        # Obtener inicio de rampa según contexto
        if depress_context == 'completion':
            depress_ramp_start = test_info.get('depress_ramp_start')
            depress_start_valve = test_info.get('completion_phase1_final_valve_ma', 20.0)
        elif depress_context == 'abort':
            depress_ramp_start = test_info.get('depress_ramp_start')
            depress_start_valve = test_info.get('abort_phase1_final_valve_ma', 20.0)
        else:
            # 'initial' o 'after_repress': usar variables genéricas
            depress_ramp_start = test_info.get('depress_ramp_start') or test_info.get('depress_final_ramp_start')
            depress_start_valve = test_info.get('depress_start_valve') or test_info.get('depress_final_start_valve', 20.0)
        
        # Inicializar si no está definido
        if not depress_ramp_start:
            depress_ramp_start = time.time()
            test_info['depress_ramp_start'] = depress_ramp_start
            if depress_context in ['completion', 'abort']:
                # Para completion/abort, capturar posición actual de válvula
                current_valve = hardware.get_actuator_states().valve_prop_ma
                depress_start_valve = current_valve
                if depress_context == 'completion':
                    test_info['completion_phase1_final_valve_ma'] = current_valve
                else:
                    test_info['abort_phase1_final_valve_ma'] = current_valve
            else:
                depress_start_valve = test_info.get('ramp_valve_ma', 20.0)
                test_info['depress_start_valve'] = depress_start_valve
        
        depress_ramp_elapsed = time.time() - depress_ramp_start
        p_col = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch) if branch_open else None
        
        # Ejecutar rampa
        if depress_ramp_elapsed < ramp_time:
            valve_ma = custom_depressurize_ramp(depress_start_valve, depress_ramp_elapsed, ramp_time)
            hardware.set_valve_proportional(valve_ma)
            
            # Log según contexto
            log_interval = 1.0 if ramp_time == 5.0 else 5.0  # Cada 1s para 5s, cada 5s para 30s
            if int(depress_ramp_elapsed) % int(log_interval) == 0 and depress_ramp_elapsed >= log_interval:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                if branch_open:
                    print(f"  {log_prefix} t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar, P_rama={p_rama:.1f}bar")
                else:
                    print(f"  {log_prefix} t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        
        # Verificar completado (después de que la rampa terminó)
        if depress_ramp_elapsed >= ramp_time:
            hardware.set_valve_proportional(4.0)  # Asegurar válvula completamente abierta
            
            # Para completion/abort: verificar presión de rama
            if branch_open:
                # Verificar si la rama se despresurizó
                if p_rama < pressure_threshold:
                    # Despresurización completa
                    mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                    hardware.set_valve_onoff(mapped_branch, False)  # Cerrar válvula rama
                    hardware.set_motor(False)  # Apagar motor
                    
                    # Log y resumen según contexto
                    if depress_context == 'completion':
                        print(f"  {log_prefix} ✓ Rama despresurizada: P_rama={p_rama:.1f}bar")
                        print(f"  [COMPLETE] ✓ Test {test_id} completado y limpiado completamente")
                        print(f"  [COMPLETE] 📊 Resumen final: Tipo={test_info.get('test_type', 'unknown')}, "
                              f"Duración={test_info.get('duration_seconds', 0):.1f}s, "
                              f"Presión final={test_info.get('pressure_bar', 0):.2f}bar, "
                              f"Represurizaciones={test_info.get('repress_count', 0)}")
                        test_info['state'] = next_state_complete
                    else:  # abort
                        print(f"  {log_prefix} ✓ Rama despresurizada: P_rama={p_rama:.1f}bar")
                        print(f"  [ABORT] ✓ Test {test_id} abortado y limpiado completamente")
                        test_info['state'] = next_state_abort
                    
                    # Limpiar flags y liberar colector
                    for key in list(test_info.keys()):
                        if key.startswith('completion_') or key.startswith('abort_') or key == 'depress_context':
                            del test_info[key]
                    colector_manager.release_colector(test_id)
                    return
                # Si no se despresurizó pero pasó el timeout, forzar cierre
                elif depress_ramp_elapsed > 40.0:  # Timeout de 40s después del inicio de la rampa
                    # Forzar cierre
                    mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                    hardware.set_valve_onoff(mapped_branch, False)
                    hardware.set_motor(False)
                    
                    if depress_context == 'completion':
                        print(f"  {log_prefix} ⚠️ Timeout despresurización, forzando limpieza")
                        print(f"  [COMPLETE] ✓ Test {test_id} completado (timeout)")
                        print(f"  [COMPLETE] 📊 Resumen final: Tipo={test_info.get('test_type', 'unknown')}, "
                              f"Duración={test_info.get('duration_seconds', 0):.1f}s, "
                              f"Presión final={test_info.get('pressure_bar', 0):.2f}bar, "
                              f"Represurizaciones={test_info.get('repress_count', 0)}")
                        test_info['state'] = next_state_complete
                    else:  # abort
                        print(f"  {log_prefix} ⚠️ Timeout despresurización, forzando limpieza")
                        print(f"  [ABORT] ✓ Test {test_id} abortado (timeout)")
                        test_info['state'] = next_state_abort
                    
                    # Limpiar flags y liberar colector
                    for key in list(test_info.keys()):
                        if key.startswith('completion_') or key.startswith('abort_') or key == 'depress_context':
                            del test_info[key]
                    colector_manager.release_colector(test_id)
                    return
            else:
                # Para initial/after_repress: verificar presión de colector
                if p_col < pressure_threshold:
                    # Control del motor: condicional según cola
                    if depress_context == 'after_repress':
                        if not colector_manager.has_pending_requests():
                            hardware.set_motor(False)
                            print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), Motor OFF, ensayo en curso en {branch}")
                        else:
                            print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), Motor mantiene ON - Tests en cola esperando")
                    else:  # initial
                        actuators = hardware.get_actuator_states()
                        if actuators.motor_on:
                            if not colector_manager.has_pending_requests():
                                hardware.set_motor(False)
                                print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), Motor OFF, ensayo en curso en {branch}")
                            else:
                                print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), Motor mantiene ON - Tests en cola esperando")
                        else:
                            print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), ensayo en curso en {branch}")
                    
                    # Limpiar flags de represurización solo si es después de represurización
                    if depress_context == 'after_repress':
                        for key in list(test_info.keys()):
                            if key.startswith('repress_') or key.startswith('depress_final_') or key == 'depress_after_repress':
                                del test_info[key]
                    
                    test_info['state'] = next_state_complete
                    colector_manager.release_colector(test_id)
                    
                    log_prefix_final = "[REPRESS]" if depress_context == 'after_repress' else "[TEST]"
                    print(f"  {log_prefix_final} ✓ {'Represurización' if depress_context == 'after_repress' else 'Presurización'} completa: P={p_col:.2f}bar, {branch} AISLADA, Motor OFF → test_running")
                    
                    # Limpiar depress_context después de usarlo
                    if 'depress_context' in test_info:
                        del test_info['depress_context']
                    return
        
        # Timeout para initial/after_repress (rama cerrada)
        if not branch_open and depress_ramp_elapsed > (ramp_time + 5):
            hardware.set_valve_proportional(4.0)
            if not colector_manager.has_pending_requests():
                hardware.set_motor(False)
            else:
                print(f"  [WARNING] {test_id}: Motor mantiene ON - Tests en cola esperando")
            
            if depress_context == 'after_repress':
                for key in list(test_info.keys()):
                    if key.startswith('repress_') or key.startswith('depress_final_') or key == 'depress_after_repress' or key == 'depress_context':
                        del test_info[key]
            
            test_info['state'] = next_state_complete
            colector_manager.release_colector(test_id)
            
            log_prefix = "[REPRESS]" if depress_context == 'after_repress' else "[TEST]"
            print(f"  {log_prefix} ✓ Timeout despresurización{' final' if depress_context == 'after_repress' else ''}, forzando 4.0mA, Motor OFF → test_running")
    
    elif state == 'test_running':
        # Test en curso, monitorear rama
        # Usar presión ya actualizada por update_test_sensor_data
        p_branch = test_info['pressure_bar']
        # ✅ Usar tiempo ya calculado por update_test_sensor_data
        test_elapsed = test_info.get('test_elapsed_seconds', 0)
        
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # Calcular si necesita represurización
        pressure_drop_percent = ((setpoint - p_branch) / setpoint) * 100
        
        # Verificar si necesita represurización preventiva (-1.5% según config)
        if pressure_drop_percent > 1.5:  # REPRESS_PREVENTIVE_PERCENT = -1.5%
            print(f"  [REPRESS] {test_id}: Caída detectada {pressure_drop_percent:.1f}%, solicitando colector...")
            test_info['repress_count'] = test_info.get('repress_count', 0) + 1
            
            # Solicitar acceso y siempre ir a espera
            colector_manager.request_colector(test_id, 'repressurizing')
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'repressurizing'
            test_info['wait_start'] = time.time()
            print(f"  [REPRESS] {test_id}: Entrando en cola para represurización...")
        
        # Log cada 10s
        if int(test_elapsed) % 10 == 0 and int(test_elapsed) > 0:
            in_band = abs(p_branch - setpoint) <= (setpoint * 0.02)
            status = "✓ EN BANDA" if in_band else "⚠️ FUERA DE BANDA"
            print(f"  [TEST] {test_id}: P={p_branch:.2f}bar (Pe={setpoint:.2f}bar), t={test_elapsed:.0f}s {status}")

    elif state == 'aborting_phase1':
        # Cambiar a estado unificado de presurización
        p_rama = hardware.read_pressure(branch)
        
        # Verificar acceso al colector (si se perdió, volver a cola)
        if not colector_manager.is_available_for(test_id):
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'aborting'
            test_info['wait_start'] = time.time()
            print(f"  [ABORT-F1] {test_id}: Colector no disponible, volviendo a cola")
            return
        
        # Inicializar para estado unificado
        if 'abort_target_pressure' not in test_info:
            print(f"  [ABORT-F1] {test_id}: Presurizando colector hasta {p_rama:.2f}bar (rama cerrada)")
            test_info['abort_target_pressure'] = p_rama
            hardware.set_motor(True)  # Encender motor
        
        # Cambiar a estado unificado
        test_info['state'] = 'pressurizing'
        test_info['pressurize_context'] = 'abort_phase1'
        if 'ramp_start_time' not in test_info:
            test_info['ramp_start_time'] = time.time()
        if 'ramp_valve_ma' not in test_info:
            test_info['ramp_valve_ma'] = 4.0

    elif state == 'equilibrating_phase2':
        # ESTADO UNIFICADO: FASE 2 - Abrir válvula rama (ON/OFF) y equilibrar presiones
        # Contextos: 'completion', 'abort', o 'repressurizing'
        equilibrizing_context = test_info.get('equilibrate_context', 'completion')
        
        if 'equilibrating_phase2_start' not in test_info:
            # Inicialización: solo guardar timestamp, aún no abrir válvula
            if equilibrizing_context == 'completion':
                log_prefix = "[COMPLETE-F2]"
            elif equilibrizing_context == 'repressurizing':
                log_prefix = "[REPRESS-F2]"
            else:  # abort
                log_prefix = "[ABORT-F2]"
            
            print(f"  {log_prefix} {test_id}: Esperando estabilización antes de abrir {branch}")
            p_col_start = hardware.read_pressure('colector')
            p_rama_start = hardware.read_pressure(branch)
            print(f"  {log_prefix} DEBUG: P_col={p_col_start:.2f}bar, P_rama={p_rama_start:.2f}bar")
            
            test_info['equilibrating_phase2_start'] = time.time()
            test_info['valve_opened'] = False  # Flag para saber si ya abrimos válvula
        
        equilibrating_elapsed = time.time() - test_info['equilibrating_phase2_start']
        p_colector = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch)
        
        # Determinar prefix de log según contexto
        if equilibrizing_context == 'completion':
            log_prefix = "[COMPLETE-F2]"
        elif equilibrizing_context == 'repressurizing':
            log_prefix = "[REPRESS-F2]"
        else:  # abort
            log_prefix = "[ABORT-F2]"
        
        # Fase 1: Esperar 4 segundos de estabilización (válvula proporcional fija)
        if equilibrating_elapsed < 4.0:
            # Log cada segundo durante la espera
            if int(equilibrating_elapsed) % 1 == 0:
                print(f"  {log_prefix} t={equilibrating_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar (estabilizando...)")
        
        # Transición: Abrir válvula ON/OFF después de 4 segundos
        elif not test_info.get('valve_opened', False):
            mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
            hardware.set_valve_onoff(mapped_branch, True)  # Abrir válvula ON/OFF
            test_info['valve_opened'] = True
            
            print(f"  {log_prefix} ✓ Válvula ON/OFF {mapped_branch} abierta tras {equilibrating_elapsed:.1f}s de estabilización")
            print(f"  {log_prefix} DEBUG: Después de abrir - P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
        
        # Fase 2: Esperar 3 segundos adicionales para que se equilibren las presiones
        elif equilibrating_elapsed >= 4.0 and equilibrating_elapsed < 7.0:
            # Log cada 2 segundos durante el equilibrio
            if int(equilibrating_elapsed) % 2 == 0:
                print(f"  {log_prefix} t={equilibrating_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar (equilibrando...)")
        
        # Completar después de 7 segundos totales (4s espera + 3s equilibrio)
        elif equilibrating_elapsed >= 7.0:
            print(f"  {log_prefix} ✓ Presiones equilibradas: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
            
            # Transición según contexto
            if equilibrizing_context == 'repressurizing':
                # Para represurización: ir a FINE_TUNING (equilibrar ya ocurrió, ahora ajustar fino)
                # Leer posición actual de la válvula para inicializar correctamente FINE_TUNING
                current_valve_ma = hardware.get_actuator_states().valve_prop_ma
                test_info['ramp_valve_ma'] = current_valve_ma
                
                test_info['state'] = 'fine_tuning'
                test_info['ramp_target'] = setpoint * 1.01  # Target para represurización (+1%)
                test_info['ramp_rate'] = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S
                test_info['fine_tune_iterations'] = 0
                test_info['fine_tune_last_adjust'] = time.time()
                test_info['time_in_band_start'] = None
                test_info['from_repressurizing'] = True  # Marcar que viene de represurización
                print(f"  {log_prefix} → FINE_TUNING para ajustar fino hasta {setpoint * 1.01:.2f}bar (valve actual: {current_valve_ma:.1f}mA)")
            else:
                # Para completion/abort: ir a despresurización
                test_info['state'] = 'depressurizing_colector'
                test_info['depress_context'] = equilibrizing_context
                test_info['depress_ramp_start'] = time.time()
            
            # Limpiar variables del estado unificado
            if 'equilibrating_phase2_start' in test_info:
                del test_info['equilibrating_phase2_start']
            if 'equilibrate_context' in test_info:
                del test_info['equilibrate_context']
            if 'valve_opened' in test_info:
                del test_info['valve_opened']

    elif state == 'aborted_cleanup':
        # Estado final: test completamente abortado y limpiado
        # Este estado se maneja en el control loop principal
        pass

    elif state == 'completing_phase1':
        # Cambiar a estado unificado de presurización
        p_rama = hardware.read_pressure(branch)
        
        # Verificar acceso al colector (si se perdió, volver a cola)
        if not colector_manager.is_available_for(test_id):
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'completion'
            test_info['wait_start'] = time.time()
            print(f"  [COMPLETE-F1] {test_id}: Colector no disponible, volviendo a cola (completion)")
            return
        
        # Inicializar para estado unificado
        if 'completion_target_pressure' not in test_info:
            print(f"  [COMPLETE-F1] {test_id}: Presurizando colector hasta {p_rama:.2f}bar (rama cerrada)")
            test_info['completion_target_pressure'] = p_rama
            hardware.set_motor(True)  # Encender motor
        
        # Cambiar a estado unificado
        test_info['state'] = 'pressurizing'
        test_info['pressurize_context'] = 'completion_phase1'
        if 'ramp_start_time' not in test_info:
            test_info['ramp_start_time'] = time.time()
        if 'ramp_valve_ma' not in test_info:
            test_info['ramp_valve_ma'] = 4.0

    elif state == 'completed_cleanup':
        # Estado final: test completamente completado y limpiado
        # Este estado se maneja en el control loop principal
        pass
    
    # ✅ ACTUALIZAR DATOS DE SENSORES DESPUÉS DE PROCESAR ESTADOS
    # Esto asegura que el estado se haya actualizado antes de decidir si guardar datos
    update_test_sensor_data(hardware, test_info)


def demo_sequence(hardware, running_event: threading.Event):
    """
    Muestra instrucciones para modo interactivo.
    
    Args:
        hardware: MockHardwareManager
        running_event: Event para detener la demo
    """
    # Solo mostrar instrucciones y esperar
    while not running_event.is_set():
        time.sleep(1)


def main():
    """Función principal."""
    print("=" * 70)
    print("BANCO DE PRUEBAS HIDRÁULICO - DEMOSTRACIÓN HARDWARE MOCK")
    print("=" * 70)
    
    # Inicializar sistema de persistencia
    print("\n1. Iniciando sistema de persistencia...")
    storage_manager = DualStorageManager()
    data_manager = DataManager()
    blackout_detector = BlackoutDetector(storage_manager)
    auto_recovery = AutoRecovery(storage_manager, data_manager)
    print("   ✓ Sistema de persistencia inicializado")
    
    # Verificar blackout al iniciar
    print("\n2. Verificando tests interrumpidos por blackout...")
    blackout_tests = blackout_detector.detect_blackout_interruption()
    if blackout_tests and len(blackout_tests) > 0:
        print(f"   ⚠️ BLACKOUT DETECTADO: {len(blackout_tests)} test(s) interrumpido(s)")
        # Procesar todos los tests con blackout
        all_success = True
        for blackout_info in blackout_tests:
            print(f"   Test: {blackout_info['interrupted_test'].id} (rama: {blackout_info['interrupted_test'].branch})")
            print(f"   Razón: {blackout_info['reason']}")
            print(f"   Duración: {blackout_info['blackout_duration']:.1f}s")
            print("   🔄 Iniciando recovery automático...")
            success = auto_recovery.handle_blackout_recovery_auto(blackout_info)
            if success:
                print("   ✅ Recovery exitoso")
            else:
                print("   ❌ Fallo en recovery")
                all_success = False
        if all_success:
            print("   ✅ Todos los recoveries exitosos")
        else:
            print("   ⚠️ Algunos recoveries fallaron")
    else:
        print("   ✅ No hay tests interrumpidos")
    
    # Crear hardware mock con simulador físico
    print("\n3. Iniciando hardware mock...")
    hardware = create_mock_hardware(start_simulator=True)
    print(f"   {hardware}")
    
    # Crear queues para comunicación bidireccional
    print("\n4. Conectando HMI...")
    data_queue = queue.Queue(maxsize=10)
    command_queue = queue.Queue(maxsize=10)
    set_hardware_data_queue(data_queue, command_queue)
    
    # Conectar storage manager con HMI
    set_storage_manager(storage_manager)
    
    # Event para controlar threads
    running_event = threading.Event()
    
    # Iniciar control loop en thread separado
    print("\n5. Iniciando control loop...")
    control_thread = threading.Thread(
        target=simple_control_loop,
        args=(hardware, data_queue, command_queue, running_event, storage_manager, data_manager),
        daemon=True
    )
    control_thread.start()
    
    # Iniciar secuencia de demo en thread separado
    print("\n6. Modo interactivo activado...")
    demo_thread = threading.Thread(
        target=demo_sequence,
        args=(hardware, running_event),
        daemon=True
    )
    demo_thread.start()
    
    # Mensaje para el usuario
    print("\n" + "=" * 70)
    print("✓ Sistema listo - MODO INTERACTIVO")
    print("=" * 70)
    print("\n🌐 Abre tu navegador en: http://localhost:8000")
    print("\n📋 INSTRUCCIONES:")
    print("   1. Verás 3 pestañas:")
    print("      • 🖥️ Sistema - Estado del hardware completo")
    print("      • (Sin tests inicialmente)")
    print("\n   2. Haz clic en 'Nuevo Test'")
    print("\n   3. Completa el formulario:")
    print("      • Operario: Tu nombre")
    print("      • Modo: Selecciona 'Simulación'")
    print("      • Rama: Elige 'Rama A' o 'Rama B' (solo visibles en modo simulación)")
    print("      • Tipo: 6 minutos, 1 hora, etc.")
    print("      • PN: Ej. 10 bar")
    print("      • Checklist: Marca las 4 opciones")
    print("\n   4. Haz clic en 'Iniciar Test'")
    print("\n   5. Observa en tiempo real:")
    print("      ✓ Motor cambia de OFF → ON")
    print("      ✓ Colector sube de 0 → 50 bar")
    print("      ✓ Rama elegida se llena (transferencia)")
    print("      ✓ Gráfica muestra presión en tiempo real")
    print("      ✓ Temperatura del fluido sube")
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

