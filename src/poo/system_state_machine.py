"""
Máquina de Estados Global del Sistema
======================================

Gestiona el estado operativo del banco de pruebas con protección post-blackout.
Garantiza que el BOOT no manipule hardware si hay tests previos.
"""

import time
from typing import Dict, Any, Optional, List
from datetime import datetime

from src.recovery.blackout_detector import BlackoutDetector
from src.recovery.auto_recovery import AutoRecovery
from src.persistence.dual_storage import DualStorageManager


class SystemStateMachine:
    """
    Máquina de estados global del sistema con protección post-blackout.
    
    Garantiza que BOOT no manipule hardware si hay tests previos.
    Solo manipula actuadores (válvulas, motor) cuando está seguro de que no hay tests activos.
    """
    
    # Estados del sistema
    STATE_INIT = 'init'
    STATE_BOOT = 'boot'
    STATE_CHECK_PREV = 'check_prev'
    STATE_RECOVERY = 'recovery'  # Proceso interno, no estado permanente
    STATE_STANDBY = 'standby'
    STATE_OPERATING = 'operating'
    STATE_FAULT = 'fault'
    
    def __init__(
        self,
        hardware,
        storage_manager: DualStorageManager,
        blackout_detector: BlackoutDetector,
        auto_recovery: AutoRecovery
    ):
        """
        Inicializa la máquina de estados global.
        
        Args:
            hardware: Instancia del hardware manager
            storage_manager: Gestor de almacenamiento dual
            blackout_detector: Detector de blackouts
            auto_recovery: Sistema de recovery automático
        """
        self.hardware = hardware
        self.storage_manager = storage_manager
        self.blackout_detector = blackout_detector
        self.auto_recovery = auto_recovery
        
        # Estado actual
        self.state = self.STATE_INIT
        
        # Flags de protección
        self.hardware_initialized = False
        self.hardware_safe_mode = True  # Modo seguro: solo lectura
        self.tests_previos_detectados = False
        self.recovery_completed = False
        self.boot_completed = False
        self.check_prev_completed = False
        
        # Información de recovery
        self.recovery_info: Optional[Dict[str, Any]] = None
        
        # Timestamps para logging
        self.state_start_time = time.time()
        self.last_state_change = time.time()
    
    def update(self, iteration: int, active_tests: Dict[str, Any]) -> None:
        """
        Actualiza la máquina de estados global.
        
        Args:
            iteration: Número de iteración actual
            active_tests: Diccionario de tests activos {test_id: TestStateMachine}
        """
        # Verificación de seguridad (transversal)
        if self._check_safety_conditions():
            if self.state != self.STATE_FAULT:
                self._transition_to(self.STATE_FAULT, "Condición de seguridad crítica")
            return
        
        # Manejar estados
        if self.state == self.STATE_INIT:
            self._handle_init()
        elif self.state == self.STATE_BOOT:
            self._handle_boot()
        elif self.state == self.STATE_CHECK_PREV:
            self._handle_check_prev()
        elif self.state == self.STATE_RECOVERY:
            self._handle_recovery()
        elif self.state == self.STATE_STANDBY:
            self._handle_standby(active_tests)
        elif self.state == self.STATE_OPERATING:
            self._handle_operating(active_tests)
        elif self.state == self.STATE_FAULT:
            self._handle_fault()
    
    def can_accept_tests(self) -> bool:
        """
        Verifica si el sistema puede aceptar nuevos tests.
        
        Returns:
            True si puede aceptar tests, False si no
        """
        # Solo aceptar tests si estamos en STANDBY u OPERATING
        # Y si no estamos en modo seguro (recovery en curso)
        return (self.state in [self.STATE_STANDBY, self.STATE_OPERATING] 
                and not self.hardware_safe_mode)
    
    def get_state_info(self) -> Dict[str, Any]:
        """
        Obtiene información del estado actual del sistema.
        
        Returns:
            Diccionario con información del estado
        """
        return {
            'state': self.state,
            'hardware_safe_mode': self.hardware_safe_mode,
            'tests_previos_detectados': self.tests_previos_detectados,
            'recovery_completed': self.recovery_completed,
            'time_in_state': time.time() - self.state_start_time,
            'can_accept_tests': self.can_accept_tests()
        }
    
    # ========== MÉTODOS DE ESTADOS ==========
    
    def _handle_init(self) -> None:
        """INIT: Solo crear objetos, no tocar hardware."""
        if not self.hardware_initialized:
            print("[SYSTEM] Estado: INIT - Creando objetos del sistema...")
            self.hardware_initialized = True
            self._transition_to(self.STATE_BOOT)
            print("[SYSTEM] → BOOT (modo seguro: solo lectura)")
    
    def _handle_boot(self) -> None:
        """
        BOOT: POST básico - SOLO LECTURA, NO ESCRITURA.
        
        Crítico: No tocar válvulas/motor aquí porque podría haber tests previos.
        """
        if not self.boot_completed:
            print("[SYSTEM] Estado: BOOT - Verificando hardware (solo lectura)...")
            
            # ✅ SOLO LECTURA - Verificar que los sensores responden
            try:
                # Leer sensores (no modifica hardware)
                sensors = self.hardware.read_all_sensors()
                p_colector = self.hardware.read_pressure('colector')
                
                # Verificar que los valores son razonables (no None, no NaN)
                if sensors is None:
                    raise ValueError("Sensores no responden")
                
                # Verificar que los valores son numéricos
                if p_colector is None or (isinstance(p_colector, float) and (p_colector != p_colector)):  # NaN check
                    raise ValueError("Presión del colector inválida")
                
                print(f"  ✓ Sensores OK: P_col={p_colector:.2f}bar, T={sensors.temperatura:.1f}°C")
                
                # ✅ NO ESCRIBIR EN ACTUADORES AQUÍ
                # Las válvulas y motor quedan en su estado actual (del blackout)
                
                self.hardware_safe_mode = True  # Mantener modo seguro
                self.boot_completed = True
                self._transition_to(self.STATE_CHECK_PREV)
                print("[SYSTEM] → CHECK_PREV (hardware verificado, modo seguro activo)")
                
            except Exception as e:
                print(f"  ✗ Error en POST: {e}")
                import traceback
                traceback.print_exc()
                self._transition_to(self.STATE_FAULT, f"POST fallido: {e}")
                print("[SYSTEM] → FAULT (POST fallido)")
    
    def _handle_check_prev(self) -> None:
        """
        CHECK_PREV: Verificar tests previos ANTES de manipular hardware.
        
        Crítico: Esta es la última oportunidad de leer estado sin modificar.
        """
        if not self.check_prev_completed:
            print("[SYSTEM] Estado: CHECK_PREV - Verificando tests previos...")
            
            # Verificar tests interrumpidos (retorna lista: último test de cada rama con blackout)
            blackout_tests = self.blackout_detector.detect_blackout_interruption()
            
            if blackout_tests and len(blackout_tests) > 0:
                self.tests_previos_detectados = True
                print(f"  ⚠️ {len(blackout_tests)} test(s) previo(s) detectado(s) con blackout (uno por rama)")
                print(f"  ⚠️ NO se manipularán válvulas hasta completar recovery")
                
                # Leer estado actual del hardware para cada test (solo lectura, no modificar)
                for blackout_info in blackout_tests:
                    self._read_current_hardware_state(blackout_info)
                
                # Guardar información de recovery (lista de tests)
                self.recovery_info = blackout_tests
                
                # Transicionar a recovery
                self.check_prev_completed = True
                self._transition_to(self.STATE_RECOVERY)
                print("[SYSTEM] → RECOVERY (proceso interno)")
            else:
                self.tests_previos_detectados = False
                print("  ✓ No hay tests previos")
                self.check_prev_completed = True
                self._transition_to(self.STATE_STANDBY)
                print("[SYSTEM] → STANDBY (inicializar hardware a estado seguro)")
    
    def _read_current_hardware_state(self, blackout_info: Dict[str, Any]) -> None:
        """
        Lee el estado actual del hardware SIN MODIFICAR.
        
        Esto es crítico para recovery: necesitamos saber el estado real
        antes de decidir qué hacer.
        
        Args:
            blackout_info: Información del blackout detectado
        """
        print("  📖 Leyendo estado actual del hardware (solo lectura)...")
        
        try:
            # Leer presiones actuales
            p_colector = self.hardware.read_pressure('colector')
            p_rama_a = self.hardware.read_pressure('rama_a')
            p_rama_b = self.hardware.read_pressure('rama_b')
            
            # Leer estado de actuadores (sin modificar)
            actuators = self.hardware.get_actuator_states()
            
            print(f"    P_colector: {p_colector:.2f} bar")
            print(f"    P_rama_a: {p_rama_a:.2f} bar")
            print(f"    P_rama_b: {p_rama_b:.2f} bar")
            print(f"    Motor: {'ON' if actuators.motor_on else 'OFF'}")
            print(f"    Válvula prop: {actuators.valve_prop_ma:.1f} mA")
            print(f"    Válvula rama_a: {'Abierta' if actuators.valve_rama_a_open else 'Cerrada'}")
            print(f"    Válvula rama_b: {'Abierta' if actuators.valve_rama_b_open else 'Cerrada'}")
            
            # Guardar en blackout_info para recovery
            blackout_info['current_hardware_state'] = {
                'p_colector': p_colector,
                'p_rama_a': p_rama_a,
                'p_rama_b': p_rama_b,
                'motor_on': actuators.motor_on,
                'valve_prop_ma': actuators.valve_prop_ma,
                'valve_rama_a_open': actuators.valve_rama_a_open,
                'valve_rama_b_open': actuators.valve_rama_b_open,
            }
        except Exception as e:
            print(f"  ⚠️ Error leyendo estado del hardware: {e}")
            # Continuar de todas formas, recovery puede usar valores por defecto
    
    def _normalize_branch_id(self, branch: str) -> str:
        """
        Normaliza un branch_id para comparación consistente.
        
        Args:
            branch: Branch ID a normalizar
            
        Returns:
            Branch ID normalizado ('rama_a', 'rama_b', o el valor original)
        """
        branch_lower = str(branch).lower().strip()
        if branch_lower in ['1', 'rama_a', 'rama a', 'a']:
            return 'rama_a'
        elif branch_lower in ['2', 'rama_b', 'rama b', 'b']:
            return 'rama_b'
        else:
            return branch_lower
    
    def _handle_recovery(self) -> None:
        """
        RECOVERY: Proceso de recuperación de tests interrumpidos.
        
        Ejecuta recovery automático para todos los tests detectados (último test de cada rama).
        Después del recovery, limpia cualquier test 'running' más antiguo que los procesados (por rama).
        """
        if not self.recovery_completed and self.recovery_info:
            print("[SYSTEM] Estado: RECOVERY - Ejecutando recovery automático...")
            
            # recovery_info es una lista de blackout_info (último test de cada rama con blackout)
            if isinstance(self.recovery_info, list):
                # Procesar todos los tests con blackout (uno por rama)
                all_success = True
                processed_tests_by_branch = {}  # Diccionario para limpieza por rama
                
                for blackout_info in self.recovery_info:
                    test = blackout_info['interrupted_test']
                    test_id = test.id
                    branch = test.branch
                    branch_normalized = self._normalize_branch_id(branch)
                    
                    print(f"  🔄 Procesando recovery para test {test_id} (rama: {branch})...")
                    success = self.auto_recovery.handle_blackout_recovery_auto(blackout_info)
                    
                    # Guardar el test procesado para usar como referencia en la limpieza
                    processed_tests_by_branch[branch_normalized] = test
                    
                    if not success:
                        all_success = False
                        print(f"  ⚠️ Recovery falló para test {test_id}")
                    else:
                        print(f"  ✅ Recovery exitoso para test {test_id}")
                
                self.recovery_completed = True
                
                # Después del recovery, limpiar tests 'running' más antiguos que los procesados (por rama)
                print("[SYSTEM] Limpiando tests 'running' restantes después del recovery...")
                self.storage_manager.cleanup_stale_running_tests(older_than_tests_by_branch=processed_tests_by_branch)
                
                if all_success:
                    # Después de recovery, ir a OPERATING con tests existentes
                    self.hardware_safe_mode = False  # Ya no estamos en modo seguro
                    self._transition_to(self.STATE_OPERATING)
                    print("[SYSTEM] → OPERATING (tests recuperados)")
                else:
                    # Si algún recovery falla, ir a STANDBY (sistema seguro)
                    self.hardware_safe_mode = False
                    self._transition_to(self.STATE_STANDBY)
                    print("[SYSTEM] → STANDBY (algunos recoveries fallaron)")
            else:
                # Compatibilidad con formato anterior (un solo test)
                test = self.recovery_info['interrupted_test']
                branch_normalized = self._normalize_branch_id(test.branch)
                
                success = self.auto_recovery.handle_blackout_recovery_auto(self.recovery_info)
                self.recovery_completed = True
                
                # Después del recovery, limpiar tests 'running' más antiguos que el procesado (por rama)
                print("[SYSTEM] Limpiando tests 'running' restantes después del recovery...")
                processed_tests_by_branch = {branch_normalized: test}
                self.storage_manager.cleanup_stale_running_tests(older_than_tests_by_branch=processed_tests_by_branch)
                
                if success:
                    self.hardware_safe_mode = False
                    self._transition_to(self.STATE_OPERATING)
                    print("[SYSTEM] → OPERATING (tests recuperados)")
                else:
                    self.hardware_safe_mode = False
                    self._transition_to(self.STATE_STANDBY)
                    print("[SYSTEM] → STANDBY (recovery falló)")
        elif self.recovery_completed:
            # Recovery ya completado, no debería estar aquí
            self._transition_to(self.STATE_OPERATING)
    
    def _handle_standby(self, active_tests: Dict[str, Any]) -> None:
        """
        STANDBY: Inicializar hardware a estado seguro.
        
        Solo se ejecuta si NO hay tests previos.
        Aquí SÍ podemos manipular válvulas porque sabemos que no hay tests activos.
        
        Args:
            active_tests: Diccionario de tests activos
        """
        # Solo inicializar hardware una vez
        if self.hardware_safe_mode:
            print("[SYSTEM] Estado: STANDBY - Inicializando hardware a estado seguro...")
            
            # ✅ AHORA SÍ podemos manipular hardware porque no hay tests previos
            try:
                # Motor OFF
                self.hardware.set_motor(False)
                
                # Válvula proporcional: 4mA (abierta, despresuriza)
                self.hardware.set_valve_proportional(4.0)
                
                # Válvulas ON/OFF: cerradas (NC, ramas aisladas)
                self.hardware.set_valve_onoff('rama_a', False)
                self.hardware.set_valve_onoff('rama_b', False)
                
                print("  ✓ Hardware inicializado a estado seguro:")
                print("    - Motor: OFF")
                print("    - Válvula proporcional: 4mA (abierta)")
                print("    - Válvulas ON/OFF: Cerradas")
                
                self.hardware_safe_mode = False  # Ya no estamos en modo seguro
                
            except Exception as e:
                print(f"  ✗ Error inicializando hardware: {e}")
                import traceback
                traceback.print_exc()
                self._transition_to(self.STATE_FAULT, f"Error inicializando hardware: {e}")
                return
        
        # Si hay tests activos, ir a OPERATING
        if active_tests:
            self._transition_to(self.STATE_OPERATING)
            print("[SYSTEM] → OPERATING (tests activos detectados)")
    
    def _handle_operating(self, active_tests: Dict[str, Any]) -> None:
        """
        OPERATING: Sistema operativo normal.
        
        Tests pueden usar colector según cola.
        
        Args:
            active_tests: Diccionario de tests activos
        """
        # Si no hay tests activos, volver a STANDBY
        if not active_tests:
            self._transition_to(self.STATE_STANDBY)
            print("[SYSTEM] → STANDBY (todos los tests finalizados)")
    
    def _handle_fault(self) -> None:
        """FAULT: Falla crítica, requiere intervención."""
        # En estado de falla, mantener hardware en modo seguro
        if not self.hardware_safe_mode:
            print("[SYSTEM] Estado: FAULT - Aplicando modo seguro...")
            try:
                # Aplicar modo seguro
                self.hardware.set_motor(False)
                self.hardware.set_valve_proportional(4.0)  # Abierta
                self.hardware.set_valve_onoff('rama_a', False)
                self.hardware.set_valve_onoff('rama_b', False)
                self.hardware_safe_mode = True
                print("  ✓ Hardware en modo seguro")
            except Exception as e:
                print(f"  ⚠️ Error aplicando modo seguro: {e}")
    
    # ========== HELPERS ==========
    
    def _check_safety_conditions(self) -> bool:
        """
        Verifica condiciones de seguridad críticas.
        
        Returns:
            True si hay condición crítica, False si está seguro
        """
        # TODO: Implementar verificaciones de seguridad
        # - Sobrepresión crítica
        # - Sensor crítico inválido
        # - I2C bus error persistente
        # - Watchdog timeout
        
        # Por ahora, siempre retorna False (no hay condiciones críticas)
        return False
    
    def _transition_to(self, new_state: str, reason: Optional[str] = None) -> None:
        """
        Transiciona a un nuevo estado.
        
        Args:
            new_state: Nuevo estado
            reason: Razón de la transición (opcional)
        """
        if self.state != new_state:
            old_state = self.state
            self.state = new_state
            self.state_start_time = time.time()
            self.last_state_change = time.time()
            
            if reason:
                print(f"[SYSTEM] Transición: {old_state} → {new_state} ({reason})")
            else:
                print(f"[SYSTEM] Transición: {old_state} → {new_state}")

