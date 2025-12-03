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
from src.controllers import create_ramp_controller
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
    
    Args:
        test_id: ID del test
        test_info: Información del test
        
    Returns:
        True si el test debe finalizarse por tiempo, False en caso contrario
    """
    # Obtener tiempo transcurrido y duración
    test_elapsed = test_info.get('test_elapsed_seconds', 0)
    duration_seconds = test_info.get('duration_seconds')
    
    # Verificar si se alcanzó el tiempo de duración
    if duration_seconds and test_elapsed >= duration_seconds:
        print(f"  [TEST] {test_id}: Test completado por cronómetro ({test_elapsed:.1f}s/{duration_seconds:.1f}s)")
        
        # ✅ DETENER EL CRONÓMETRO: Guardar tiempo final
        test_info['final_test_time'] = test_elapsed
        test_info['final_test_display'] = test_info.get('elapsed_time_display', '--')
        
        # ✅ DETENER EL GUARDADO: Marcar que el cronómetro se detuvo
        print(f"  [SYNC] {test_id}: Cronómetro detenido - Guardado de datos desactivado")
        
        # Log de finalización con hora
        from datetime import datetime as dt
        completion_time = dt.now().strftime('%H:%M:%S')
        print(f"  [TEST] {test_id}: ⏰ ENSAYO FINALIZADO A LAS {completion_time} - Duración del ensayo: {test_info['final_test_display']}")
        
        # Cambiar estado a finalización
        test_info['state'] = 'completing_phase1'
        test_info['completion_reason'] = 'time_completed'
        test_info['completion_start'] = time.time()
        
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
            purpose: 'pressurizing' o 'repressurizing'
        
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
                    
                    active_tests[test_id] = {
                        'test_id': test_id,  # Agregar test_id al dict
                        'branch': cmd['branch_id'],
                        'setpoint': cmd['setpoint'],
                        'state': 'starting',
                        'start_time': time.time(),
                        'test_type': test_type,  # Agregar tipo
                        'duration_seconds': duration_seconds,  # Agregar duración
                        'test_start_time': None,  # Se establecerá cuando entre en test_running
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
                    
                    # Guardar test en ambos almacenamientos
                    if storage_manager.save_test(test):
                        print(f"💾 Test creado: {test_id} - {test_type} en {cmd['branch_id']}")
                    
                    # Guardar evento de inicio
                    storage_manager.save_event(test_id, 'test_start', f'Test iniciado - {test_type}', cmd['setpoint'])
                elif cmd['cmd'] == 'ABORT_TEST':
                    test_id = cmd['test_id']
                    if test_id in active_tests:
                        print(f"\n[CMD] Abortando test: {test_id}")
                        active_tests[test_id]['state'] = 'aborting_phase1'
                        active_tests[test_id]['abort_start'] = time.time()
                        
                        # ✅ DETENER EL GUARDADO: Marcar que el cronómetro se detuvo por aborto
                        if active_tests[test_id].get('test_start_time') is not None:
                            active_tests[test_id]['test_start_time'] = None
                            print(f"  [SYNC] {test_id}: Test abortado - Guardado de datos desactivado")
                        
                        # Remover de cola del colector si está esperando
                        colector_manager.remove_from_queue(test_id)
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
                        # Crear objeto Test actualizado con estado completado
                        test = Test(
                            id=test_id,
                            operator=test_info.get('operator', 'Unknown'),
                            test_type=test_info.get('test_type', 'unknown'),
                            branch=test_info.get('branch', 'unknown'),  # ✅ Usar 'branch' en lugar de 'branch_id'
                            pn_bar=test_info.get('pn_bar', 0),
                            pe_bar=test_info.get('pe_bar', 0),
                            start_time=datetime.fromtimestamp(test_info.get('start_time', time.time())),  # ✅ Convertir timestamp
                            end_time=datetime.now(),
                            duration_seconds=test_info.get('duration_seconds', 0) or 0,  # ✅ Manejar None
                            status='completed',  # ✅ Estado final correcto
                            final_pressure=test_info.get('pressure_bar', 0),  # ✅ Usar clave correcta
                            repress_count=test_info.get('repress_count', 0),
                            blackout_events=test_info.get('blackout_events', 0)
                        )
                        
                        # Guardar en base de datos
                        if storage_manager.save_test(test):
                            print(f"  [SAVE] ✅ Test {test_id} marcado como 'completed' en BD")
                            print(f"  [SAVE] 📊 Datos guardados: Duración={test.duration_seconds:.1f}s, "
                                  f"Presión final={test.final_pressure:.2f}bar, "
                                  f"Represurizaciones={test.repress_count}")
                        else:
                            print(f"  [SAVE] ❌ Error guardando test {test_id} como 'completed'")
                            
                    elif test_info.get('state') == 'aborted_cleanup':
                        # Crear objeto Test actualizado con estado abortado
                        test = Test(
                            id=test_id,
                            operator=test_info.get('operator', 'Unknown'),
                            test_type=test_info.get('test_type', 'unknown'),
                            branch=test_info.get('branch', 'unknown'),  # ✅ Usar 'branch' en lugar de 'branch_id'
                            pn_bar=test_info.get('pn_bar', 0),
                            pe_bar=test_info.get('pe_bar', 0),
                            start_time=datetime.fromtimestamp(test_info.get('start_time', time.time())),  # ✅ Convertir timestamp
                            end_time=datetime.now(),
                            duration_seconds=test_info.get('duration_seconds', 0) or 0,  # ✅ Manejar None
                            status='aborted',  # ✅ Estado final correcto
                            final_pressure=test_info.get('pressure_bar', 0),  # ✅ Usar clave correcta
                            repress_count=test_info.get('repress_count', 0),
                            blackout_events=test_info.get('blackout_events', 0)
                        )
                        
                        # Guardar en base de datos
                        if storage_manager.save_test(test):
                            print(f"  [SAVE] ✅ Test {test_id} marcado como 'aborted' en BD")
                            print(f"  [SAVE] 📊 Datos guardados: Duración={test.duration_seconds:.1f}s, "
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
        
        # ✅ TIEMPO 2: Tiempo de ensayo (cronómetro para HMI)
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
    if state in ['repressurizing', 'out_of_band', 'test_complete', 'test_aborted']:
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
        # Solicitar acceso al colector
        if colector_manager.request_colector(test_id, 'pressurizing'):
            # Acceso otorgado, proceder
            hardware.set_motor(True)
            mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
            hardware.set_valve_onoff(mapped_branch, True)
            
            test_info['state'] = 'pressurizing_ramp'
            test_info['ramp_start_time'] = time.time()
            test_info['ramp_target'] = setpoint * 1.015  # +1.5% sobre setpoint
            test_info['ramp_valve_ma'] = 4.0  # Ya está en 4mA (abierta)
            test_info['ramp_rate'] = (20.0 - 4.0) / INITIAL_PRESSURIZE_RAMP_TIME_S  # 16mA / 90s = 0.1778 mA/s
            test_info['fine_tune_iterations'] = 0
            test_info['fine_tune_last_adjust'] = None
            test_info['time_in_band_start'] = None
            
            print(f"  [TEST] {test_id}: Motor ON, {branch} ABIERTA, iniciando presurización...")
            print(f"  [RAMP] Target={test_info['ramp_target']:.2f}bar, rampa={INITIAL_PRESSURIZE_RAMP_TIME_S:.0f}s (4→20mA)")
        else:
            # Debe esperar, cambiar a estado de espera
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'pressurizing'
            test_info['wait_start'] = time.time()
    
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
            
            if purpose == 'pressurizing':
                # Iniciar presurización
                hardware.set_motor(True)
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, True)
                
                test_info['state'] = 'pressurizing_ramp'
                test_info['ramp_start_time'] = time.time()
                test_info['ramp_target'] = setpoint * 1.015
                test_info['ramp_valve_ma'] = 4.0
                test_info['ramp_rate'] = (20.0 - 4.0) / 90.0
                test_info['fine_tune_iterations'] = 0
                test_info['fine_tune_last_adjust'] = None
                test_info['time_in_band_start'] = None
                
                print(f"  [TEST] {test_id}: {branch} ABIERTA, iniciando presurización...")
                
            elif purpose == 'repressurizing':
                # ENCENDER MOTOR para represurización
                hardware.set_motor(True)
                print(f"  [REPRESS] {test_id}: Motor ON - Acceso al colector obtenido, iniciando represurización...")
                
                # Iniciar represurización (se inicializa en el estado repressurizing)
                test_info['state'] = 'repressurizing'
                test_info['repress_start'] = time.time()
        else:
            # Seguir esperando, log cada 10s
            wait_time = time.time() - test_info['wait_start']
            if int(wait_time) % 10 == 0 and wait_time > 0:
                position = colector_manager.get_queue_position(test_id)
                print(f"  [WAIT] {test_id}: Esperando colector ({wait_time:.0f}s, posición {position})")
    
    elif state == 'pressurizing_ramp':
        # Verificar que tiene acceso al colector
        if not colector_manager.is_available_for(test_id):
            # Perdió acceso (no debería pasar), volver a espera
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'pressurizing'
            test_info['wait_start'] = time.time()
            print(f"  [ERROR] {test_id}: Perdió acceso al colector, volviendo a cola")
            return
        
        # RAMPA NO BLOQUEANTE: actualizar válvula cada iteración del loop
        ramp_elapsed = time.time() - test_info['ramp_start_time']
        target_p = test_info['ramp_target']
        
        # Calcular comando de válvula según tiempo transcurrido (rampa lineal)
        valve_ma = presurize_ramp(ramp_elapsed, INITIAL_PRESSURIZE_RAMP_TIME_S)
        
        # Actualizar válvula en cada iteración
        test_info['ramp_valve_ma'] = valve_ma
        hardware.set_valve_proportional(valve_ma)
        
        # Usar presión ya actualizada por update_test_sensor_data
        p_branch = test_info['pressure_bar']
        error = target_p - p_branch
        tolerance = get_adaptive_tolerance(setpoint)  # Tolerancia adaptativa según presión objetivo
        
        # Log cada 5 segundos para no saturar
        if int(ramp_elapsed) % 5 == 0 and int(ramp_elapsed) > 0:
            percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            print(
                f"  [RAMP] t={ramp_elapsed:.1f}s, "
                f"P={p_branch:.2f}bar (target={target_p:.2f}), "
                f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
                f"err={error:+.2f}bar"
            )
        
        # Verificar si alcanzó setpoint
        if p_branch >= target_p - tolerance:
            print(f"  [RAMP] ✓ Alcanzó setpoint: P={p_branch:.2f}bar, valve={valve_ma:.1f}mA → FINE_TUNE")
            test_info['state'] = 'fine_tuning'
            test_info['fine_tune_start'] = time.time()
            test_info['fine_tune_last_adjust'] = time.time()
        
        # Verificar timeout de rampa
        elif ramp_elapsed > 95:  # 90s + 5s de margen
            if error > 2.0:  # Error significativo
                print(f"  [RAMP] ✗ Timeout: P={p_branch:.2f}bar < target={target_p:.2f}bar (error={error:.2f}bar)")
                test_info['state'] = 'error'
                test_info['error_msg'] = f'Timeout de rampa: error={error:.2f}bar'
            else:
                # Cerca del target, pasar a ajuste fino
                print(f"  [RAMP] Rampa completa ({ramp_elapsed:.1f}s), pasando a ajuste fino")
                test_info['state'] = 'fine_tuning'
                test_info['fine_tune_start'] = time.time()
                test_info['fine_tune_last_adjust'] = time.time()
    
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
                
                # ✅ CRONÓMETRO SE INICIA AQUÍ (cuando se cierra la rama)
                test_info['test_start_time'] = time.time()
                print(f"  [DEBUG] {test_id}: CRONÓMETRO INICIADO - test_start_time={test_info['test_start_time']}")
                print(f"  [SYNC] {test_id}: Cronómetro iniciado - Guardado de datos activado")
                
                # Inicializar rampa de despresurización de 5s
                test_info['state'] = 'depressurizing_colector'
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
        # Implementar rampa de despresurización de 30s
        depress_ramp_elapsed = time.time() - test_info.get('depress_ramp_start', 0)
        p_col = hardware.read_pressure('colector')
        
        if depress_ramp_elapsed < DEPRESSURIZE_RAMP_TIME_S:
            # Rampa gradual: posición_actual → 4.0mA en 30s
            valve_ma = custom_depressurize_ramp(
                test_info.get('depress_start_valve', 20.0),
                depress_ramp_elapsed,
                DEPRESSURIZE_RAMP_TIME_S
            )
            hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            if int(depress_ramp_elapsed) % 5 == 0 and depress_ramp_elapsed >= 5.0:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                print(f"  [DEPRESS] t={depress_ramp_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        
        # Verificar si completó despresurización (rampa completa Y presión baja)
        if depress_ramp_elapsed >= DEPRESSURIZE_RAMP_TIME_S and p_col < 2.0:
            # Asegurar que la válvula esté completamente abierta (4.0mA = 100% abierta)
            hardware.set_valve_proportional(4.0)
            
            # Motor ya se apagó al inicio de despresurización (salvo tests en cola)
            # Solo apagar si no se apagó antes
            actuators = hardware.get_actuator_states()
            if actuators.motor_on:
                hardware.set_motor(False)
                print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), Motor OFF, ensayo en curso en {branch}")
            else:
                print(f"  [TEST] {test_id}: Colector despresurizado ({p_col:.1f}bar), ensayo en curso en {branch}")
            
            # Colector listo para próximo test
            test_info['state'] = 'test_running'
            # ✅ NO reiniciar cronómetro aquí - ya está iniciado cuando se cerró la rama
            
            # ⭐ LIBERAR COLECTOR - Siguiente test en cola puede proceder
            colector_manager.release_colector(test_id)
            
        elif depress_ramp_elapsed > (DEPRESSURIZE_RAMP_TIME_S + 5):  # Timeout
            # Forzar despresurización completa
            hardware.set_valve_proportional(4.0)
            hardware.set_motor(False)
            
            test_info['state'] = 'test_running'
            # ✅ NO reiniciar cronómetro aquí - ya está iniciado cuando se cerró la rama
            colector_manager.release_colector(test_id)
            
            print(f"  [TEST] {test_id}: Timeout despresurización, forzando 4.0mA, Motor OFF, ensayo en curso en {branch}")
    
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
            
            # Solicitar acceso al colector para represurizar
            if colector_manager.request_colector(test_id, 'repressurizing'):
                # Acceso otorgado, iniciar represurización
                test_info['state'] = 'repressurizing'
                test_info['repress_start'] = time.time()
                print(f"  [REPRESS] {test_id}: Colector obtenido, iniciando represurización...")
            else:
                # Debe esperar en cola
                test_info['state'] = 'waiting_for_colector'
                test_info['wait_purpose'] = 'repressurizing'
                test_info['wait_start'] = time.time()
                print(f"  [REPRESS] {test_id}: Colector ocupado, entrando en cola...")
        
        # Log cada 10s
        if int(test_elapsed) % 10 == 0 and int(test_elapsed) > 0:
            in_band = abs(p_branch - setpoint) <= (setpoint * 0.02)
            status = "✓ EN BANDA" if in_band else "⚠️ FUERA DE BANDA"
            print(f"  [TEST] {test_id}: P={p_branch:.2f}bar (Pe={setpoint:.2f}bar), t={test_elapsed:.0f}s {status}")

    elif state == 'repressurizing':
        # ✅ VERIFICAR FINALIZACIÓN POR TIEMPO (función común)
        if check_test_duration_completion(test_id, test_info):
            return
        
        # Verificar que tiene acceso al colector
        if not colector_manager.is_available_for(test_id):
            # Perdió acceso (no debería pasar), volver a espera
            test_info['state'] = 'waiting_for_colector'
            test_info['wait_purpose'] = 'repressurizing'
            test_info['wait_start'] = time.time()
            print(f"  [ERROR] {test_id}: Perdió acceso al colector durante represurización")
            return
        
        # REPRESURIZACIÓN EN 2 FASES NO BLOQUEANTE
        # Fase 1: Presurizar SOLO colector hasta igualar presión de rama (rama cerrada)
        # Fase 2: Abrir rama y presurizar ambos juntos hasta setpoint final
        
        # Inicializar si es la primera vez en este estado
        if 'repress_ramp_start' not in test_info:
            # ENCENDER MOTOR para represurización
            hardware.set_motor(True)
            print(f"  [REPRESS] {test_id}: Motor ON - Iniciando represurización...")
            
            # Usar presión ya actualizada por update_test_sensor_data
            p_rama_actual = test_info['pressure_bar']
            
            test_info['repress_ramp_start'] = time.time()
            test_info['repress_target_final'] = setpoint * 1.01  # Target final (+1%)
            test_info['repress_target_fase1'] = p_rama_actual  # Igualar rama primero
            test_info['repress_valve_ma'] = test_info.get('ramp_valve_ma', 4.0)
            test_info['repress_rate'] = (20.0 - 4.0) / REPRESSURIZE_RAMP_TIME_S  # 16mA / 90s (igual que inicial)
            test_info['repress_fase'] = 1  # Empezar en fase 1
            test_info['repress_fine_iterations'] = 0
            
            print(f"  [REPRESS] Iniciando represurización en 2 fases")
            print(f"  [REPRESS] Fase 1: Presurizar colector hasta {p_rama_actual:.2f}bar (rama cerrada)")
        
        repress_elapsed = time.time() - test_info['repress_ramp_start']
        
        # ===== FASE 1: PRESURIZAR SOLO COLECTOR =====
        if test_info['repress_fase'] == 1:
            # Rama CERRADA durante fase 1 (ya debería estar cerrada desde test_running)
            
            # Calcular válvula según tiempo (rampa lineal)
            valve_ma = presurize_ramp(repress_elapsed, REPRESSURIZE_RAMP_TIME_S)
            
            test_info['ramp_valve_ma'] = valve_ma
            hardware.set_valve_proportional(valve_ma)
            
            # Leer presiones de colector y rama
            p_colector = hardware.read_pressure('colector')
            p_rama = hardware.read_pressure(branch)
            target_fase1 = test_info['repress_target_fase1']
            error = target_fase1 - p_colector
            tolerance = 0.5  # ±0.5 bar para cambiar de fase
            
            # Log cada 5 segundos
            if int(repress_elapsed) % 5 == 0 and repress_elapsed >= 5.0:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                diferencial = abs(p_colector - p_rama)
                print(
                    f"  [REPRESS-F1] t={repress_elapsed:.1f}s, "
                    f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
                    f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
                    f"Δ={diferencial:.2f}bar"
                )
            
            # Verificar si colector alcanzó presión de rama
            if abs(p_colector - p_rama) <= tolerance:
                # PASAR A FASE 2
                test_info['repress_fase'] = 2
                test_info['repress_fase2_start'] = time.time()
                print(f"  [REPRESS] ✓ Fase 1 completa: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
                print(f"  [REPRESS] Fase 2: Abriendo {branch} y presurizando juntos hasta {test_info['repress_target_final']:.2f}bar")
                
                # Abrir válvula de rama (ecualización sin diferencial de presión)
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, True)
            
            # Timeout de fase 1
            elif repress_elapsed > 95:  # 90s + 5s de margen
                print(f"  [REPRESS] ⚠️ Timeout fase 1: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
                # Intentar fase 2 de todos modos
                test_info['repress_fase'] = 2
                test_info['repress_fase2_start'] = time.time()
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, True)
        
        # ===== FASE 2: PRESURIZAR COLECTOR + RAMA JUNTOS =====
        elif test_info['repress_fase'] == 2:
            fase2_elapsed = time.time() - test_info['repress_fase2_start']
            
            # Usar presión ya actualizada por update_test_sensor_data
            p_rama = test_info['pressure_bar']
            p_colector = hardware.read_pressure('colector')
            target_final = test_info['repress_target_final']
            error = target_final - p_rama
            tolerance = get_adaptive_tolerance(setpoint)  # Tolerancia adaptativa según presión objetivo
            
            # Si todavía necesita más presión, usar control fino (NO rampa continua)
            if p_rama < target_final - tolerance and fase2_elapsed < 30:
                # Inicializar posición de válvula para Fase 2 si es la primera vez
                if 'repress_fase2_valve_start' not in test_info:
                    test_info['repress_fase2_valve_start'] = test_info.get('ramp_valve_ma', 4.0)
                    test_info['repress_fase2_last_adjust'] = time.time()
                
                # Control fino basado en error, no rampa continua
                time_since_adjust = time.time() - test_info['repress_fase2_last_adjust']
                if time_since_adjust >= 2.0:  # Ajustar cada 2 segundos
                    # Factor de ajuste fino más conservador para sistemas conectados
                    fine_factor = 0.3  # Más conservador que rampa continua
                    valve_adjustment = error * fine_factor
                    valve_ma = test_info['repress_fase2_valve_start'] + valve_adjustment
                    valve_ma = max(4.0, min(valve_ma, 20.0))
                    
                    test_info['repress_fase2_valve_start'] = valve_ma
                    test_info['repress_fase2_last_adjust'] = time.time()
                    hardware.set_valve_proportional(valve_ma)
                else:
                    # Usar posición actual
                    valve_ma = test_info['repress_fase2_valve_start']
                
                # Log cada 3 segundos
                if int(fase2_elapsed) % 3 == 0 and fase2_elapsed >= 3.0:
                    percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                    print(
                        f"  [REPRESS-F2-FINE] t={fase2_elapsed:.1f}s, "
                        f"P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, "
                        f"valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), "
                        f"err={error:+.2f}bar (control fino)"
                    )
            
            # Si alcanzó o está cerca del target, hacer ajuste fino
            else:
                # Ajuste fino cada 3 segundos
                if 'repress_fine_last' not in test_info:
                    test_info['repress_fine_last'] = time.time()
                
                time_since_fine = time.time() - test_info['repress_fine_last']
                
                if time_since_fine >= 3.0:
                    if abs(error) <= tolerance or test_info['repress_fine_iterations'] >= 5:
                        # COMPLETADO: Cerrar rama y despresurizar colector con rampa
                        mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                        hardware.set_valve_onoff(mapped_branch, False)
                        
                        # Inicializar rampa de despresurización final
                        test_info['state'] = 'depressurizing_final'
                        test_info['depress_final_start'] = time.time()
                        test_info['depress_final_ramp_start'] = time.time()
                        test_info['depress_final_start_valve'] = test_info.get('ramp_valve_ma', 20.0)
                        
                        # ⭐ LIBERAR COLECTOR - Siguiente test puede proceder
                        colector_manager.release_colector(test_id)
                        
                        # Limpiar flags de represurización
                        for key in list(test_info.keys()):
                            if key.startswith('repress_'):
                                del test_info[key]
                        
                        print(f"  [REPRESS] ✓ Represurización completa: P={p_rama:.2f}bar, {branch} AISLADA → test_running")
                    else:
                        # Ajustar válvula
                        fine_step = test_info['repress_rate'] * 1.0  # 1 segundo de rampa
                        current_valve = test_info['ramp_valve_ma']
                        new_valve = current_valve + fine_step if error > 0 else current_valve - fine_step
                        new_valve = max(4.0, min(new_valve, 20.0))
                        
                        test_info['ramp_valve_ma'] = new_valve
                        hardware.set_valve_proportional(new_valve)
                        test_info['repress_fine_iterations'] += 1
                        test_info['repress_fine_last'] = time.time()
                        
                        print(
                            f"  [REPRESS-FINE] Iter {test_info['repress_fine_iterations']}: "
                            f"P={p_rama:.2f}bar, err={error:+.2f}bar, valve={new_valve:.1f}mA"
                        )

    elif state == 'depressurizing_final':
        # Despresurización final con rampa de 30s tras represurización
        depress_final_elapsed = time.time() - test_info.get('depress_final_ramp_start', 0)
        p_col = hardware.read_pressure('colector')
        
        if depress_final_elapsed < DEPRESSURIZE_RAMP_TIME_S:
            # Rampa gradual: posición_actual → 4.0mA en 30s
            valve_ma = custom_depressurize_ramp(
                test_info.get('depress_final_start_valve', 20.0),
                depress_final_elapsed,
                DEPRESSURIZE_RAMP_TIME_S
            )
            hardware.set_valve_proportional(valve_ma)
            
            # Log cada 5 segundos
            if int(depress_final_elapsed) % 5 == 0 and depress_final_elapsed >= 5.0:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                print(f"  [DEPRESS-FINAL] t={depress_final_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        
        # Verificar si completó despresurización final (rampa completa Y presión baja)
        if depress_final_elapsed >= DEPRESSURIZE_RAMP_TIME_S and p_col < 2.0:
            # Asegurar que la válvula esté completamente abierta (4.0mA = 100% abierta)
            hardware.set_valve_proportional(4.0)
            
            # Apagar motor durante despresurización final
            hardware.set_motor(False)
            
            # Limpiar flags de represurización
            for key in list(test_info.keys()):
                if key.startswith('repress_') or key.startswith('depress_final_'):
                    del test_info[key]
            
            test_info['state'] = 'test_running'
            # ✅ NO reiniciar cronómetro aquí - debe continuar desde el inicio del test
            print(f"  [REPRESS] ✓ Represurización completa: P={p_col:.2f}bar, {branch} AISLADA, Motor OFF → test_running")
        elif depress_final_elapsed > (DEPRESSURIZE_RAMP_TIME_S + 5):  # Timeout
            # Forzar despresurización completa
            hardware.set_valve_proportional(4.0)
            hardware.set_motor(False)
            
            # Limpiar flags de represurización
            for key in list(test_info.keys()):
                if key.startswith('repress_') or key.startswith('depress_final_'):
                    del test_info[key]
            
            test_info['state'] = 'test_running'
            # ✅ NO reiniciar cronómetro aquí - debe continuar desde el inicio del test
            print(f"  [REPRESS] ✓ Timeout despresurización final, forzando 4.0mA, Motor OFF → test_running")

    elif state == 'aborting_phase1':
        # FASE 1: Presurizar colector hasta presión de rama
        p_colector = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch)
        
        # Inicializar si es la primera vez
        if 'abort_phase1_start' not in test_info:
            print(f"  [ABORT-F1] {test_id}: Presurizando colector hasta {p_rama:.2f}bar (rama cerrada)")
            test_info['abort_phase1_start'] = time.time()
            test_info['abort_target_pressure'] = p_rama
            # Encender motor
            hardware.set_motor(True)
        
        abort_phase1_elapsed = time.time() - test_info['abort_phase1_start']
        target_pressure = test_info['abort_target_pressure']
        pressure_diff = abs(p_colector - target_pressure)
        
        # NUEVA LÓGICA: Usar rampa de 60s como en finalización por tiempo
        valve_ma = presurize_ramp(abort_phase1_elapsed, INITIAL_PRESSURIZE_RAMP_TIME_S)
        hardware.set_valve_proportional(valve_ma)
        
        # Log cada 5 segundos
        if int(abort_phase1_elapsed) % 5 == 0 and abort_phase1_elapsed >= 5.0:
            percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            print(f"  [ABORT-F1] t={abort_phase1_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), Δ={pressure_diff:.2f}bar")
        
        # Verificar si alcanzó la presión objetivo
        if pressure_diff <= 0.5:  # ±0.5 bar de tolerancia
            print(f"  [ABORT-F1] ✓ Colector presurizado: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
            
            # CRÍTICO: Capturar posición actual de válvula para Fase 3
            current_valve_ma = hardware.get_actuator_states().valve_prop_ma  # Obtener posición actual
            test_info['abort_phase1_final_valve_ma'] = current_valve_ma
            hardware.set_motor(False)  # Apagar motor
            print(f"  [ABORT-F1] ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
            
            test_info['state'] = 'aborting_phase2'
        elif abort_phase1_elapsed > 65:  # Timeout de 65s (60s + 5s margen)
            print(f"  [ABORT-F1] ⚠️ Timeout: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, procediendo a Fase 2")
            
            # CRÍTICO: Capturar posición actual de válvula para Fase 3
            current_valve_ma = hardware.get_actuator_states().valve_prop_ma  # Obtener posición actual
            test_info['abort_phase1_final_valve_ma'] = current_valve_ma
            hardware.set_motor(False)  # Apagar motor
            print(f"  [ABORT-F1] ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
            
            test_info['state'] = 'aborting_phase2'

    elif state == 'aborting_phase2':
        # FASE 2: Abrir válvula rama (ON/OFF) y equilibrar presiones
        if 'abort_phase2_start' not in test_info:
            print(f"  [ABORT-F2] {test_id}: Abriendo {branch} y equilibrando presiones")
            print(f"  [ABORT-F2] DEBUG: branch original='{branch}' (tipo: {type(branch)})")
            mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
            print(f"  [ABORT-F2] DEBUG: branch='{branch}' → mapped_branch='{mapped_branch}' (tipo: {type(mapped_branch)})")
            
            # Verificar estado antes de abrir
            p_col_before = hardware.read_pressure('colector')
            p_rama_before = hardware.read_pressure(branch)
            print(f"  [ABORT-F2] DEBUG: Antes de abrir - P_col={p_col_before:.2f}bar, P_rama={p_rama_before:.2f}bar")
            
            hardware.set_valve_onoff(mapped_branch, True)  # Abrir válvula ON/OFF
            print(f"  [ABORT-F2] ✓ Válvula ON/OFF {mapped_branch} abierta")
            
            # Verificar estado después de abrir
            p_col_after = hardware.read_pressure('colector')
            p_rama_after = hardware.read_pressure(branch)
            print(f"  [ABORT-F2] DEBUG: Después de abrir - P_col={p_col_after:.2f}bar, P_rama={p_rama_after:.2f}bar")
            
            test_info['abort_phase2_start'] = time.time()
        
        abort_phase2_elapsed = time.time() - test_info['abort_phase2_start']
        p_colector = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch)
        
        # Log cada 2 segundos
        if int(abort_phase2_elapsed) % 2 == 0 and abort_phase2_elapsed >= 2.0:
            print(f"  [ABORT-F2] t={abort_phase2_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
        
        # Esperar 3 segundos para que se equilibren las presiones
        if abort_phase2_elapsed >= 3.0:
            print(f"  [ABORT-F2] ✓ Presiones equilibradas: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
            test_info['state'] = 'aborting_phase3'
            test_info['abort_phase3_start'] = time.time()

    elif state == 'aborting_phase3':
        # FASE 3: Despresurización conjunta con rampa de 5s
        abort_phase3_elapsed = time.time() - test_info.get('abort_phase3_start', 0)
        
        if abort_phase3_elapsed < 5.0:  # Rampa de 5 segundos
            # Rampa gradual: posición_actual → 4mA en 5s
            start_valve_ma = test_info.get('abort_phase1_final_valve_ma', 20.0)
            valve_ma = custom_depressurize_ramp(start_valve_ma, abort_phase3_elapsed, 5.0)
            hardware.set_valve_proportional(valve_ma)
            
            # Log cada segundo
            if int(abort_phase3_elapsed) % 1 == 0 and abort_phase3_elapsed >= 1.0:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                p_col = hardware.read_pressure('colector')
                print(f"  [ABORT-F3] t={abort_phase3_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        else:
            # Asegurar que la válvula esté completamente abierta
            hardware.set_valve_proportional(4.0)
            hardware.set_motor(False)  # Apagar motor
            
            p_col = hardware.read_pressure('colector')
            p_rama = hardware.read_pressure(branch)
            
            # Verificar que el sistema se despresurizó
            # Prioridad 1: Si la rama llegó prácticamente a 0, cerrar inmediatamente
            if p_rama < 0.5:
                print(f"  [ABORT-F3] ✓ Rama despresurizada: P_rama={p_rama:.1f}bar")
                # Cerrar válvula rama
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, False)
                print(f"  [ABORT] ✓ Test {test_id} abortado y limpiado completamente")
                
                # Limpiar test del sistema
                test_info['state'] = 'aborted_cleanup'
                return  # Salir de la función para este test
            # Prioridad 2: Timeout más generoso como respaldo
            elif abort_phase3_elapsed > 40:  # Timeout de 40s
                print(f"  [ABORT-F3] ⚠️ Timeout despresurización, forzando limpieza")
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, False)
                print(f"  [ABORT] ✓ Test {test_id} abortado (timeout)")
                test_info['state'] = 'aborted_cleanup'
                return

    elif state == 'aborted_cleanup':
        # Estado final: test completamente abortado y limpiado
        # Este estado se maneja en el control loop principal
        pass

    elif state == 'completing_phase1':
        # FASE 1: Presurizar colector hasta igualar presión de rama
        p_colector = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch)
        
        # Inicializar si es la primera vez
        if 'completion_phase1_start' not in test_info:
            print(f"  [COMPLETE-F1] {test_id}: Presurizando colector hasta {p_rama:.2f}bar (rama cerrada)")
            test_info['completion_phase1_start'] = time.time()
            test_info['completion_target_pressure'] = p_rama
            # Encender motor
            hardware.set_motor(True)
        
        completion_phase1_elapsed = time.time() - test_info['completion_phase1_start']
        target_pressure = test_info['completion_target_pressure']
        pressure_diff = abs(p_colector - target_pressure)
        
        # NUEVA LÓGICA: Usar rampa de 60s como en presurización inicial
        valve_ma = presurize_ramp(completion_phase1_elapsed, INITIAL_PRESSURIZE_RAMP_TIME_S)
        hardware.set_valve_proportional(valve_ma)
        
        # Log cada 5 segundos
        if int(completion_phase1_elapsed) % 5 == 0 and completion_phase1_elapsed >= 5.0:
            percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
            print(f"  [COMPLETE-F1] t={completion_phase1_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), Δ={pressure_diff:.2f}bar")
        
        # Verificar si alcanzó la presión objetivo
        if pressure_diff <= 0.5:  # ±0.5 bar de tolerancia
            print(f"  [COMPLETE-F1] ✓ Colector presurizado: P_col={p_colector:.2f}bar ≈ P_rama={p_rama:.2f}bar")
            
            # CRÍTICO: Capturar posición actual de válvula para Fase 3
            current_valve_ma = hardware.get_actuator_states().valve_prop_ma  # Obtener posición actual
            test_info['completion_phase1_final_valve_ma'] = current_valve_ma
            hardware.set_motor(False)  # Apagar motor
            print(f"  [COMPLETE-F1] ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
            
            test_info['state'] = 'completing_phase2'
        elif completion_phase1_elapsed > 65:  # Timeout de 65s (60s + 5s margen)
            print(f"  [COMPLETE-F1] ⚠️ Timeout: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar, procediendo a Fase 2")
            
            # CRÍTICO: Capturar posición actual de válvula para Fase 3
            current_valve_ma = hardware.get_actuator_states().valve_prop_ma  # Obtener posición actual
            test_info['completion_phase1_final_valve_ma'] = current_valve_ma
            hardware.set_motor(False)  # Apagar motor
            print(f"  [COMPLETE-F1] ✓ Válvula proporcional mantenida en {current_valve_ma:.1f}mA, Motor OFF")
            
            test_info['state'] = 'completing_phase2'

    elif state == 'completing_phase2':
        # FASE 2: Abrir válvula rama (ON/OFF) y equilibrar presiones
        if 'completion_phase2_start' not in test_info:
            print(f"  [COMPLETE-F2] {test_id}: Abriendo {branch} y equilibrando presiones")
            print(f"  [COMPLETE-F2] DEBUG: branch original='{branch}' (tipo: {type(branch)})")
            mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
            print(f"  [COMPLETE-F2] DEBUG: branch='{branch}' → mapped_branch='{mapped_branch}' (tipo: {type(mapped_branch)})")
            
            # Verificar estado antes de abrir
            p_col_before = hardware.read_pressure('colector')
            p_rama_before = hardware.read_pressure(branch)
            print(f"  [COMPLETE-F2] DEBUG: Antes de abrir - P_col={p_col_before:.2f}bar, P_rama={p_rama_before:.2f}bar")
            
            hardware.set_valve_onoff(mapped_branch, True)  # Abrir válvula ON/OFF
            print(f"  [COMPLETE-F2] ✓ Válvula ON/OFF {mapped_branch} abierta")
            
            # Verificar estado después de abrir
            p_col_after = hardware.read_pressure('colector')
            p_rama_after = hardware.read_pressure(branch)
            print(f"  [COMPLETE-F2] DEBUG: Después de abrir - P_col={p_col_after:.2f}bar, P_rama={p_rama_after:.2f}bar")
            
            test_info['completion_phase2_start'] = time.time()
        
        completion_phase2_elapsed = time.time() - test_info['completion_phase2_start']
        p_colector = hardware.read_pressure('colector')
        p_rama = hardware.read_pressure(branch)
        
        # Log cada 2 segundos
        if int(completion_phase2_elapsed) % 2 == 0 and completion_phase2_elapsed >= 2.0:
            print(f"  [COMPLETE-F2] t={completion_phase2_elapsed:.1f}s, P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
        
        # Esperar 3 segundos para que se equilibren las presiones
        if completion_phase2_elapsed >= 3.0:
            print(f"  [COMPLETE-F2] ✓ Presiones equilibradas: P_col={p_colector:.2f}bar, P_rama={p_rama:.2f}bar")
            test_info['state'] = 'completing_phase3'
            test_info['completion_phase3_start'] = time.time()

    elif state == 'completing_phase3':
        # FASE 3: Despresurización conjunta con rampa de 5s
        completion_phase3_elapsed = time.time() - test_info.get('completion_phase3_start', 0)
        
        if completion_phase3_elapsed < 5.0:  # Rampa de 5 segundos
            # Rampa gradual: posición_actual → 4mA en 5s
            start_valve_ma = test_info.get('completion_phase1_final_valve_ma', 20.0)
            valve_ma = custom_depressurize_ramp(start_valve_ma, completion_phase3_elapsed, 5.0)
            hardware.set_valve_proportional(valve_ma)
            
            # Log cada segundo
            if int(completion_phase3_elapsed) % 1 == 0 and completion_phase3_elapsed >= 1.0:
                percent_open = 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0
                p_col = hardware.read_pressure('colector')
                print(f"  [COMPLETE-F3] t={completion_phase3_elapsed:.1f}s, valve={valve_ma:.1f}mA ({percent_open:.0f}% abierta), P_col={p_col:.1f}bar")
        else:
            # Asegurar que la válvula esté completamente abierta
            hardware.set_valve_proportional(4.0)
            hardware.set_motor(False)  # Apagar motor
            
            p_col = hardware.read_pressure('colector')
            p_rama = hardware.read_pressure(branch)
            
            # Verificar que el sistema se despresurizó
            # Prioridad 1: Si la rama llegó prácticamente a 0, cerrar inmediatamente
            if p_rama < 0.5:
                print(f"  [COMPLETE-F3] ✓ Rama despresurizada: P_rama={p_rama:.1f}bar")
                # Cerrar válvula rama
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, False)
                print(f"  [COMPLETE] ✓ Test {test_id} completado y limpiado completamente")
                print(f"  [COMPLETE] 📊 Resumen final: Tipo={test_info.get('test_type', 'unknown')}, "
                      f"Duración={test_info.get('duration_seconds', 0):.1f}s, "
                      f"Presión final={test_info.get('pressure_bar', 0):.2f}bar, "
                      f"Represurizaciones={test_info.get('repress_count', 0)}")
                
                # Limpiar test del sistema
                test_info['state'] = 'completed_cleanup'
                return
            # Prioridad 2: Timeout más generoso como respaldo
            elif completion_phase3_elapsed > 40:  # Timeout de 40s
                print(f"  [COMPLETE-F3] ⚠️ Timeout despresurización, forzando limpieza")
                mapped_branch = map_branch_id_to_hardware(branch, 'simulation')
                hardware.set_valve_onoff(mapped_branch, False)
                print(f"  [COMPLETE] ✓ Test {test_id} completado (timeout)")
                print(f"  [COMPLETE] 📊 Resumen final: Tipo={test_info.get('test_type', 'unknown')}, "
                      f"Duración={test_info.get('duration_seconds', 0):.1f}s, "
                      f"Presión final={test_info.get('pressure_bar', 0):.2f}bar, "
                      f"Represurizaciones={test_info.get('repress_count', 0)}")
                test_info['state'] = 'completed_cleanup'
                return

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

