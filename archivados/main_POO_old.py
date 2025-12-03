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
import threading
import queue
import uvicorn
from typing import Dict, Any
from datetime import datetime

from src.hardware import create_mock_hardware
from src.hmi.app import app, set_hardware_data_queue, set_storage_manager
from src.controllers import create_ramp_controller, TestTimer
from src.config import *
from src.persistence.dual_storage import DualStorageManager
from src.persistence.data_manager import DataManager
from src.recovery.blackout_detector import BlackoutDetector
from src.recovery.auto_recovery import AutoRecovery
from src.models.test_model import Test
from src.models.sensor_data_model import SensorData

# Importar clases POO
from src.poo import TestStateMachine, ColectorResourceManager, SharedSystemState


def get_valve_physical_percent(valve_ma):
    """
    Convierte mA a porcentaje físico de APERTURA para válvula NO.
    - 4mA = 100% abierta (despresuriza, seguro)
    - 20mA = 0% abierta (cerrada, presuriza)
    """
    return 100.0 - ((valve_ma - 4.0) / 16.0) * 100.0


def simple_control_loop_poo(hardware, data_queue: queue.Queue, command_queue: queue.Queue, running_event: threading.Event, storage_manager: DualStorageManager, data_manager: DataManager):
    """
    Loop de control usando TestStateMachine (versión POO).
    
    Args:
        hardware: MockHardwareManager
        data_queue: Queue para enviar datos a HMI
        command_queue: Queue para recibir comandos de HMI
        running_event: Event para detener el loop
        storage_manager: Gestor de almacenamiento dual
        data_manager: Gestor de datos con deadband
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
    
    iteration = 0
    active_test_machines: Dict[str, TestStateMachine] = {}  # {test_id: TestStateMachine}
    
    while not running_event.is_set():
        start_time = time.time()
        iteration += 1
        
        # 1. Procesar comandos de la HMI (non-blocking)
        try:
            while True:
                cmd = command_queue.get_nowait()
                if cmd['cmd'] == 'START_TEST':
                    test_id = cmd['test_id']
                    print(f"\n[CMD] Iniciando test: {test_id} en {cmd['branch_id']}")
                    
                    # Obtener duración del comando
                    test_type = cmd.get('test_type', '6m')
                    # ✅ Para custom, obtener duration_seconds del comando; para otros tipos se calcula automáticamente
                    planned_duration_seconds = cmd.get('duration_seconds') if test_type == 'custom' else None
                    
                    # Determinar hardware_type según mode
                    mode = cmd.get('mode', 'simulation')
                    hardware_type = 'simulated' if mode == 'simulation' else 'real'
                    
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
                        mode=mode,
                        diameter_mm=cmd.get('diameter_mm'),
                        thickness_mm=cmd.get('thickness_mm'),
                        designacion_tubo=cmd.get('designacion_tubo'),
                        nro_lote=cmd.get('nro_lote'),
                        hardware_type=hardware_type,
                        hardware=hardware,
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
                    if storage_manager.save_test(test):
                        print(f"💾 Test creado: {test_id} - {test_type} en {cmd['branch_id']}")
                    
                    # Guardar evento de inicio
                    storage_manager.save_event(test_id, 'test_start', f'Test iniciado - {test_type}', cmd['setpoint'])
                    
                elif cmd['cmd'] == 'ABORT_TEST':
                    test_id = cmd['test_id']
                    if test_id in active_test_machines:
                        print(f"\n[CMD] Abortando test: {test_id}")
                        # Abortar usando método encapsulado
                        active_test_machines[test_id].abort()
        except queue.Empty:
            pass
        
        # 2. Actualizar estado compartido del sistema (UNA VEZ por iteración)
        shared_state.update_from_hardware(hardware)
        
        # 3. Actualizar todas las máquinas de estados (cada test por separado)
        for test_id, test_machine in list(active_test_machines.items()):
            test_machine.update(iteration)
        
        # 4. Marcar tests en cleanup para eliminación (después de enviar payload)
        tests_to_remove = []
        for test_id, test_machine in list(active_test_machines.items()):
            if test_machine.state in ['aborted_cleanup', 'completed_cleanup']:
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
                        status='completed' if test_machine.state == 'completed_cleanup' else 'aborted',
                        final_pressure=test_machine.pressure_bar,
                        repress_count=test_machine.repress_count,
                        blackout_events=test_machine.blackout_events,
                        designacion_tubo=test_machine.designacion_tubo,
                        nro_lote=test_machine.nro_lote
                    )
                    
                    # Guardar en base de datos
                    if storage_manager.save_test(test):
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
        
        # 5. Leer sensores (para payload completo)
        sensors = hardware.read_all_sensors()
        actuators = hardware.get_actuator_states()
        
        # 6. Preparar payload para HMI (convertir máquinas a dict)
        # ✅ IMPORTANTE: Crear payload ANTES de eliminar tests para que la HMI reciba el estado cleanup
        payload = {
            'system': {
                'state': 'SIMULACION',
                'iteration': iteration,
                'active_tests': len(active_test_machines)
            },
            'tests': [test_machine.to_dict() for test_machine in active_test_machines.values()],
            'sensors': {
                'p_colector': round(sensors.p_colector, 2),
                'p_rama_a': round(sensors.p_rama_a, 2),
                'p_rama_b': round(sensors.p_rama_b, 2),
                'temperatura': round(sensors.temperatura, 1)
            },
            'actuators': {
                'motor_on': actuators.motor_on,
                'valve_prop_ma': round(actuators.valve_prop_ma, 2),
                'valve_prop_pct': round(get_valve_physical_percent(actuators.valve_prop_ma), 1),
                'valve_rama_a': actuators.valve_rama_a_open,
                'valve_rama_b': actuators.valve_rama_b_open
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
            print(
                f"[{iteration:4d}] "
                f"P_col={sensors.p_colector:5.1f}bar, "
                f"P_A={sensors.p_rama_a:5.1f}bar, "
                f"P_B={sensors.p_rama_b:5.1f}bar, "
                f"T={sensors.temperatura:4.1f}°C, "
                f"Motor={'ON ' if actuators.motor_on else 'OFF'}, "
                f"Valve={actuators.valve_prop_ma:.1f}mA({get_valve_physical_percent(actuators.valve_prop_ma):.0f}% abierta)"
            )
        
        # 9. Sleep hasta completar el ciclo (frecuencia dinámica)
        elapsed = time.time() - start_time
        cycle_time = 1.0 / CONTROL_FREQUENCY_HZ
        sleep_time = max(0, cycle_time - elapsed)
        time.sleep(sleep_time)
    
    print("✓ Control loop POO detenido")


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
    print("BANCO DE PRUEBAS HIDRÁULICO - VERSIÓN POO")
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
    blackout_info = blackout_detector.detect_blackout_interruption()
    if blackout_info:
        print(f"   ⚠️ BLACKOUT DETECTADO: {blackout_info['reason']}")
        print(f"   Test: {blackout_info['interrupted_test'].id}")
        print(f"   Duración: {blackout_info['blackout_duration']:.1f}s")
        print("   🔄 Iniciando recovery automático...")
        success = auto_recovery.handle_blackout_recovery_auto(blackout_info)
        if success:
            print("   ✅ Recovery exitoso")
        else:
            print("   ❌ Fallo en recovery")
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
    
    # Iniciar control loop POO en thread separado
    print("\n5. Iniciando control loop POO...")
    control_thread = threading.Thread(
        target=simple_control_loop_poo,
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
    print("✓ Sistema listo - VERSIÓN POO")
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
    print("      • Rama: Elige 'Rama A' o 'Rama B'")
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



