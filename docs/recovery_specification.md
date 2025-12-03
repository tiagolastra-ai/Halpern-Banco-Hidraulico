# Especificación de Recuperación y Persistencia

> **Sistema Hidráulico de Pruebas - Banco Halpern**  
> Fecha: Octubre 2024  
> Versión: 2.0

---

## 1. Resumen Ejecutivo

Este documento especifica el comportamiento del sistema ante apagones inesperados (blackouts), la persistencia de datos en SQLite, los checklists operativos, parámetros críticos de control y reglas de aborto automático.

### Decisiones clave:
- **Persistencia primaria:** SQLite con WAL mode
- **Recuperación post-blackout:** Automática con confirmación del operador
- **Represurización:** Hasta 3 intentos por episodio de caída de presión
- **Banda de control:** ±2% durante el ensayo
- **POST:** 3 intentos antes de declarar FAULT

---

## 2. Arquitectura de Persistencia

### 2.1. Base de datos SQLite

**Archivo:** `banco_pruebas.db`  
**Modo:** WAL (Write-Ahead Logging) para robustez ante cortes de energía  
**Ubicación:** `/var/lib/banco_pruebas/` (o equivalente en Raspberry Pi)

### 2.2. Tabla `system_state`

Registro único que mantiene el estado global del sistema.

```sql
CREATE TABLE system_state (
    id INTEGER PRIMARY KEY CHECK (id = 1), -- Solo una fila
    last_shutdown_type TEXT CHECK (last_shutdown_type IN ('CLEAN', 'BLACKOUT')),
    last_shutdown_timestamp DATETIME,
    boot_count INTEGER DEFAULT 0,
    current_state TEXT, -- BOOT, POST, STANDBY, READY, COLECTOR, SUPV, SAFE, FAULT, RECOVERY
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

**Uso:**
- Al hacer shutdown controlado (desde HMI o systemctl stop), escribir `last_shutdown_type = 'CLEAN'`
- **Al finalizar ensayo OK**, escribir `last_shutdown_type = 'CLEAN'`
- Al bootear, si `last_shutdown_type != 'CLEAN'` y hay tests activos → BLACKOUT detectado
- `boot_count` se incrementa en cada BOOT para debug/estadísticas

**Cuándo escribir flag CLEAN:**
1. Al finalizar ensayo exitosamente (status='OK')
2. Al recibir señal SIGTERM (shutdown controlado)
3. Al presionar botón "Apagar Sistema" en HMI
4. Al entrar en STANDBY tras finalizar todos los ensayos activos

### 2.3. Tabla `tests`

Un registro por ensayo (activo, histórico, o abortado).

```sql
CREATE TABLE tests (
    id TEXT PRIMARY KEY, -- UUID v4
    branch_id TEXT NOT NULL, -- 'RAMA_A' | 'RAMA_B'
    mode TEXT DEFAULT 'auto' CHECK (mode IN ('auto', 'manual')),
    type TEXT NOT NULL CHECK (type IN ('6min', '1h', '1000h', 'custom')),
    
    -- Parámetros del ensayo
    PN REAL NOT NULL, -- Presión nominal (bar)
    alpha REAL NOT NULL, -- Factor de seguridad (4.7, 4.2, 2.9, o custom)
    Pe_set REAL NOT NULL, -- Presión de ensayo calculada: PN * alpha (bar)
    band_pct REAL DEFAULT 2.0, -- Banda de control ±% (por defecto ±2%)
    band_abs REAL, -- Banda absoluta en bar = Pe_set * band_pct / 100
    
    -- Perfil de rampa (JSON)
    ramp_profile TEXT, -- '{"rate_bar_s": 0.5, "T_max_s": 60}'
    
    -- Tiempos
    t_target_sec INTEGER NOT NULL, -- Duración objetivo (ej: 360, 3600, 3600000)
    t_elapsed_sec INTEGER DEFAULT 0, -- Tiempo transcurrido
    t_paused_sec INTEGER DEFAULT 0, -- Tiempo en pausa (durante blackout)
    
    -- Estado del ensayo
    status TEXT DEFAULT 'PLANNED' CHECK (status IN (
        'PLANNED', 'RUNNING', 'OK', 'FAIL', 'ABORTED', 'INVALIDATED'
    )),
    
    -- Timestamps
    started_at DATETIME,
    last_update_at DATETIME,
    completed_at DATETIME,
    
    -- Operador y validaciones
    operator TEXT,
    checklist_ok BOOLEAN DEFAULT FALSE,
    checklist_type TEXT CHECK (checklist_type IN ('normal', 'recovery')),
    purge_done BOOLEAN DEFAULT FALSE,
    
    -- Represurización y fallos
    repress_attempts_total INTEGER DEFAULT 0, -- Total de intentos en todo el ensayo (SIN LÍMITE)
    repress_attempts_episode INTEGER DEFAULT 0, -- Intentos en el episodio actual
    last_repress_at DATETIME,
    repress_log TEXT, -- JSON con historial detallado de represurizaciones
    
    -- Blackout
    blackout_flag BOOLEAN DEFAULT FALSE,
    blackout_count INTEGER DEFAULT 0,              -- Número de blackouts sufridos
    blackout_started_at DATETIME,
    blackout_ended_at DATETIME,
    blackout_duration_sec INTEGER,
    total_blackout_time_sec INTEGER DEFAULT 0,     -- Tiempo acumulado en blackouts
    
    -- Presiones durante blackout
    P_before_blackout REAL,                         -- Última presión antes del blackout
    P_after_blackout REAL,                          -- Presión al recuperar
    delta_after_blackout_pct REAL,                  -- Delta porcentual
    recovery_action TEXT,                           -- AUTO_CONTINUE / AUTO_REPRESS / AUTO_ABORT
    recovery_timestamp DATETIME,
    
    -- Notas y resultados
    notes TEXT,
    abort_reason TEXT, -- Si status = ABORTED o FAIL
    
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_tests_status ON tests(status);
CREATE INDEX idx_tests_branch ON tests(branch_id);
CREATE INDEX idx_tests_started ON tests(started_at);
```

### 2.4. Tabla `samples`

Time-series de mediciones durante el ensayo.

```sql
CREATE TABLE samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_id TEXT NOT NULL,
    ts DATETIME DEFAULT CURRENT_TIMESTAMP,
    
    -- Mediciones
    p_pump REAL, -- Presión bomba/colector (bar)
    p_branch REAL NOT NULL, -- Presión rama bajo ensayo (bar)
    temp_c REAL, -- Temperatura fluido (°C)
    
    -- Estados de actuadores
    valve_branch_state TEXT CHECK (valve_branch_state IN ('OPEN', 'CLOSED')),
    valve_prop_cmd REAL, -- Comando 4-20 mA (mA)
    valve_prop_pct REAL, -- Comando 0-100% equivalente
    motor_state TEXT CHECK (motor_state IN ('ON', 'OFF')),
    
    -- Eventos inline (opcional)
    event TEXT, -- 'REPRESS_START', 'REPRESS_END', 'OVP_WARNING', etc.
    
    FOREIGN KEY (test_id) REFERENCES tests(id)
);

CREATE INDEX idx_samples_test_ts ON samples(test_id, ts);
```

**Estrategia de muestreo:**
- **6 min:** 1 sample/segundo (360 samples)
- **1 h:** 1 sample/5 segundos (720 samples)
- **1000 h:** 1 sample/60 segundos (60,000 samples) + deadband de ±0.5% para reducir escrituras

### 2.5. Tabla `events`

Auditoría de eventos críticos y operacionales.

```sql
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_id TEXT, -- Nullable para eventos globales del sistema
    ts DATETIME DEFAULT CURRENT_TIMESTAMP,
    level TEXT NOT NULL CHECK (level IN ('DEBUG', 'INFO', 'WARN', 'ERROR', 'CRITICAL')),
    code TEXT NOT NULL, -- 'BLACKOUT_START', 'REPRESS_ATTEMPT_1', 'OVP_ABORT', etc.
    detail TEXT,
    operator TEXT,
    
    FOREIGN KEY (test_id) REFERENCES tests(id)
);

CREATE INDEX idx_events_test ON events(test_id);
CREATE INDEX idx_events_ts ON events(ts);
CREATE INDEX idx_events_level ON events(level);
```

**Códigos de eventos estándar:**
- `BOOT`, `POST_START`, `POST_OK`, `POST_FAIL`, `POST_WARNING` (presión residual detectada)
- `BLACKOUT_DETECTED`, `RECOVERY_START`, `RECOVERY_AUTO_CONTINUE`, `RECOVERY_AUTO_REPRESS`, `RECOVERY_AUTO_REPRESS_OK`, `RECOVERY_AUTO_ABORT_LEAK`
- `TEST_START`, `TEST_COMPLETE`, `TEST_ABORT`, `TEST_FAIL`
- `REPRESS_ATTEMPT_N`, `REPRESS_OK`, `REPRESS_FAIL` (SIN LÍMITE)
- `REPRESS_COLLECTOR_ADJUST`, `REPRESS_COLLECTOR_FAIL`, `REPRESS_BRANCH_OPEN`, `REPRESS_BRANCH_CLOSE`
- `OVP_ALARM` (solo alarma, no aborto)
- `CRITICAL_LEAK_20PCT`, `LEAK_WARNING`, `LEAK_ALERT`, `TIMEOUT_RAMPA`
- `SAFE_MODE`, `FAULT_MODE`
- `REPRESS_LOG_DETAIL` (log detallado de represurización)

---

## 3. Power-On Self Test (POST)

### 3.1. Alcance del POST

El POST verifica la integridad del hardware y sensores antes de entrar en operación.

**Checklist técnico:**
1. **Sensores de presión:**
   - Rama A: lectura válida en rango [0, 65] bar, no NaN/Inf
   - Rama B: lectura válida en rango [0, 65] bar, no NaN/Inf
   - Colector/bomba: lectura válida (si tiene sensor dedicado)

2. **Sensor de temperatura:**
   - Lectura válida en rango [0, 80] °C, no NaN

3. **Estados digitales:**
   - Lectura de GPIOs OK
   - Motor estado conocido (OFF esperado)
   - Válvulas ON/OFF estado conocido (OPEN esperado)
   - E-Stop verificado (si existe circuito dedicado)

4. **Alimentación:**
   - 24V DC presente (si hay monitor de tensión)
   - Corriente I2C/ADC OK

5. **Presión residual:**
   - Si `p_branch > 0.3 bar` → Generar WARNING (POST_WARNING)
   - ⚠️ **NO despresurizar** (puede ser ensayo recuperable de blackout)
   - Guardar valor de presión detectada
   - Continuar a CHECK_PREV (determinar si hay test previo)

### 3.2. Lógica de reintentos

```python
for attempt in range(1, 4):  # 3 intentos
    result = run_POST()
    if result.ok:
        if result.has_residual_pressure:
            log_event('POST_WARNING', f'Residual pressure detected: {result.pressure} bar')
            # ⚠️ NO despresurizar - puede ser ensayo de blackout
            # CHECK_PREV determinará si es ensayo previo o presión anormal
        
        log_event('POST_OK', f'Passed on attempt {attempt}')
        return SUCCESS
    else:
        log_event('POST_FAIL', f'Attempt {attempt}/3 failed: {result.error}')
        time.sleep(2)

# Si llegamos aquí, 3 intentos fallaron
log_event('POST_FAULT', 'POST failed after 3 attempts')
enter_FAULT_state()
```

### 3.3. Acciones según resultado

| Resultado | Acción |
|---|---|
| POST OK + No ensayos previos + P < 0.3 bar | → STANDBY |
| POST OK + No ensayos previos + P > 0.3 bar | → STANDBY (WARNING presión anormal) |
| POST OK + Ensayos previos detectados | → RECOVERY_AUTO |
| POST FAIL + Intento < 3 | → POST_RETRY (delay 2s) |
| POST FAIL + 3 intentos | → FAULT |

---

## 4. Detección y Recuperación de Blackout

### 4.1. Detección en BOOT

```python
# Al bootear
system_state = db.query("SELECT * FROM system_state WHERE id=1")
active_tests = db.query("SELECT * FROM tests WHERE status='RUNNING'")

if active_tests:
    if system_state.last_shutdown_type == 'CLEAN':
        # Apagado deliberado con ensayos corriendo
        log_event('WARN', 'System was shut down with active tests')
        # Ofrecer recuperación o invalidación
    else:
        # Blackout detectado
        log_event('CRITICAL', f'BLACKOUT detected. {len(active_tests)} tests were active.')
        for test in active_tests:
            test.blackout_flag = True
            test.blackout_started_at = system_state.last_shutdown_timestamp
            test.blackout_ended_at = datetime.now()
            test.blackout_duration_sec = (test.blackout_ended_at - test.blackout_started_at).total_seconds()
            db.update(test)
        enter_RECOVERY_mode(active_tests)
```

### 4.2. Flujo de RECOVERY AUTOMÁTICO

**Filosofía:** Recuperación 100% automática sin intervención del operador (puede ocurrir de noche).

**Por cada rama con ensayo activo:**

1. **Leer presión actual (SIN despresurizar):**
   - Leer `P_current` del sensor de la rama
   - Obtener `Pe_set` del ensayo desde SQLite
   - ⚠️ **NO tocar válvulas** (preservar presión)
   - ⚠️ **NO despresurizar** (puede arruinar ensayo recuperable)

2. **Evaluar viabilidad de recuperación:**
   ```python
   delta_pct = ((P_current - Pe_set) / Pe_set) * 100
   
   if abs(delta_pct) <= 2.0:
       viability = 'RECOVERABLE_OK'       # En banda
       action = 'AUTO_CONTINUE_DIRECT'
   elif -2.0 > delta_pct >= -20.0:
       viability = 'RECOVERABLE_WARNING'  # Fuera banda, recuperable
       action = 'AUTO_REPRESS_THEN_CONTINUE'
   else:  # delta_pct < -20.0
       viability = 'NOT_RECOVERABLE'      # Fuga crítica
       action = 'AUTO_ABORT_CRITICAL_LEAK'
   ```

3. **Guardar datos en SQLite:**
   ```python
   test.P_before_blackout = last_sample.p_branch  # Del último sample antes blackout
   test.P_after_blackout = P_current
   test.delta_after_blackout_pct = delta_pct
   test.recovery_action = action
   test.recovery_timestamp = datetime.now()
   test.blackout_count += 1
   test.total_blackout_time_sec += test.blackout_duration_sec
   db.update(test)
   ```

4. **Decisión AUTOMÁTICA (sin operador):**

   **Caso A: Presión en banda (delta < ±2%)**
   ```python
   log_event('INFO', 'RECOVERY_AUTO_CONTINUE', 
             f'P={P_current:.2f}bar, delta={delta_pct:.2f}%')
   
   # Continuar ensayo directo (NO represurizar)
   test.status = 'RUNNING'  # Mantener
   state_transition('RECOVERY → SUPV')
   resume_timer(test.t_elapsed_sec)
   
   # Notificar HMI para cuando operario llegue
   queue_notification({
       'level': 'INFO',
       'message': f'✅ Ensayo {test.id} continuó automáticamente tras blackout',
       'details': f'Presión mantenida: {P_current:.2f}bar (delta {delta_pct:.2f}%)'
   })
   ```

   **Caso B: Presión fuera de banda (-2% a -20%)**
   ```python
   log_event('WARN', 'RECOVERY_AUTO_REPRESS',
             f'P={P_current:.2f}bar, delta={delta_pct:.2f}%')
   
   # Represurizar automáticamente (hasta 10 intentos durante recovery)
   state_transition('RECOVERY → COLECTOR')
   
   max_attempts_recovery = 10
   for attempt in range(1, max_attempts_recovery + 1):
       success = repressurize_branch(branch_id, Pe_set)
       
       if success and is_pressure_in_band(Pe_set):
           # Represurización exitosa
           state_transition('COLECTOR → SUPV')
           resume_timer(test.t_elapsed_sec)
           log_event('INFO', 'RECOVERY_AUTO_REPRESS_OK', 
                     f'Exitoso en intento {attempt}/{max_attempts_recovery}')
           
           queue_notification({
               'level': 'WARNING',
               'message': f'⚠️ Ensayo {test.id} represurizado automáticamente',
               'details': f'Presión cayó a {P_current:.2f}bar, repr. en {attempt} intentos'
           })
           break
       else:
           log_event('WARN', 'RECOVERY_REPRESS_RETRY', f'Intento {attempt}/{max_attempts_recovery}')
           time.sleep(5)  # Esperar entre intentos
   else:
       # Agotados 10 intentos sin éxito
       test.status = 'INVALIDATED'
       test.abort_reason = f'RECOVERY_REPRESS_FAILED ({max_attempts_recovery} intentos)'
       log_event('ERROR', 'RECOVERY_AUTO_ABORT_REPRESS_FAIL')
       
       queue_notification({
           'level': 'CRITICAL',
           'message': f'❌ Ensayo {test.id} abortado - Represurización fallida',
           'details': f'No alcanzó banda tras {max_attempts_recovery} intentos'
       })
   ```

   **Caso C: Fuga crítica (≥20%)**
   ```python
   log_event('CRITICAL', 'RECOVERY_AUTO_ABORT_LEAK',
             f'P={P_current:.2f}bar, delta={delta_pct:.2f}%')
   
   # Abortar y despresurizar (rama con fuga, no segura)
   test.status = 'INVALIDATED'
   test.abort_reason = f'CRITICAL_LEAK_AFTER_BLACKOUT (delta {delta_pct:.1f}%)'
   db.update(test)
   
   # Despresurizar rama (probablemente fuga grave)
   state_transition('RECOVERY → SAFE')
   depressurize_branch(branch_id)  # ON/OFF abierta temporal, luego cerrar
   
   state_transition('SAFE → STANDBY')
   
   queue_notification({
       'level': 'CRITICAL',
       'message': f'❌ Ensayo {test.id} ABORTADO - Fuga crítica post-blackout',
       'details': f'Presión cayó de {test.Pe_set:.1f} a {P_current:.1f}bar ({delta_pct:.1f}%)',
       'action': 'Sistema despresurizado automáticamente por seguridad'
   })
   ```

5. **Generar log detallado para operario:**
   - Todos los eventos guardados en tabla `events`
   - Dashboard muestra timeline de blackout
   - Operario puede revisar y validar ensayo basado en logs

### 4.4. Finalización de Ensayos (SUPV → STANDBY)

**Secuencia cuando todas las ramas finalizan:**

```python
def finalize_tests():
    """Finalización completa de ensayos y transición a STANDBY."""
    
    # 1. Verificar que todas las ramas finalizaron
    all_tests_done = all(
        test.status in ['OK', 'FAIL', 'ABORTED', 'INVALIDATED']
        for test in active_tests
    )
    
    if not all_tests_done:
        return  # Todavía hay ensayos activos
    
    # 2. Guardar logs finales y flags
    for test in completed_tests:
        if test.status == 'OK':
            # Log final
            log_event('INFO', 'TEST_COMPLETE', 
                      f'Ensayo finalizado OK en {test.t_elapsed_sec}s',
                      test_id=test.id)
            
            # Escribir flag CLEAN (shutdown ordenado)
            db.execute("""
                UPDATE system_state 
                SET last_shutdown_type = 'CLEAN',
                    last_shutdown_timestamp = ?
                WHERE id = 1
            """, datetime.now())
    
    # 3. Despresurizar ramas (secuencia controlada)
    depressurize_all_branches()
    
    # 4. Apagar motor
    set_motor('OFF')
    
    # 5. Transición a STANDBY
    state_transition('SUPV → STANDBY')
    
    log_event('INFO', 'SYSTEM_STANDBY', 'Todos los ensayos finalizados')


def depressurize_all_branches():
    """Despresuriza todas las ramas al finalizar ensayos."""
    
    # 1. Motor OFF, proporcional 0% (colector drena a tanque)
    set_motor('OFF')
    set_proportional_valve(0)  # 4 mA, abierta
    
    # 2. Abrir ON/OFF temporalmente (conectar ramas a colector)
    set_valve_onoff('RAMA_A', 'OPEN')  # pin=1
    set_valve_onoff('RAMA_B', 'OPEN')  # pin=1
    
    # 3. Esperar despresurización
    wait_for_pressure(target=0.3, timeout=60)
    
    # 4. Cerrar ON/OFF (estado seguro)
    set_valve_onoff('RAMA_A', 'CLOSED')  # pin=0
    set_valve_onoff('RAMA_B', 'CLOSED')  # pin=0
    
    log_event('INFO', 'DEPRESSURIZATION_COMPLETE', 'Sistema depresurizado')
```

### 4.5. Cronómetro durante Blackout y Recovery

**Filosofía:** El cronómetro del ensayo **NUNCA se pausa**, ni durante blackout ni durante recovery.

**Cálculo del tiempo transcurrido:**
```python
t_elapsed = time.time() - test.started_at

# El cronómetro mide tiempo REAL transcurrido:
# - Tiempo de ensayo normal ✅
# - Tiempo de represurizaciones ✅
# - Tiempo de blackout ✅
# - Tiempo de recovery ✅
```

**Ejemplo:**
```
Ensayo 1 hora (3600s):
├─ 00:00 - Inicio (started_at)
├─ 23:45 - Blackout ocurre
├─ 23:50 - Sistema reinicia (5 min blackout)
├─ 23:51 - Recovery completa (1 min recovery)
├─ 23:51 - Ensayo continúa
├─ 60:00 - Fin ensayo (completed_at)

Tiempo total: 60:00 minutos
Incluye: 5 min blackout + 1 min recovery

Cálculo:
t_elapsed = completed_at - started_at = 3600s ✅
```

**Justificación:**
- El ensayo simula **condiciones reales** de operación
- Blackouts/represurizaciones son **parte del ensayo**
- Tiempo = `tiempo_final - tiempo_inicial` (simple y exacto)
- No requiere pausar/resumir cronómetro (menos complejidad)

### 4.3. Recuperación AUTOMÁTICA de múltiples ramas

Si ambas ramas tenían ensayos activos, el sistema las evalúa **secuencialmente**:

**Proceso:**
```python
def recover_multiple_branches(active_tests):
    """Recuperación automática de múltiples ramas."""
    
    for test in active_tests:
        # 1. Leer presión actual (SIN tocar hardware)
        P_current = read_sensor(test.branch_id)
        delta_pct = ((P_current - test.Pe_set) / test.Pe_set) * 100
        
        # 2. Guardar datos
        test.P_after_blackout = P_current
        test.delta_after_blackout_pct = delta_pct
        
        # 3. Decisión automática
        if abs(delta_pct) <= 2.0:
            # Continuar directo
            test.recovery_action = 'AUTO_CONTINUE_DIRECT'
            log_event('INFO', f'{test.branch_id}: Continuando directo')
        
        elif -2.0 > delta_pct >= -20.0:
            # Represurizar
            test.recovery_action = 'AUTO_REPRESS_THEN_CONTINUE'
            repressurize_branch(test.branch_id, test.Pe_set)
            log_event('WARN', f'{test.branch_id}: Represurizado automáticamente')
        
        else:
            # Abortar (fuga crítica)
            test.status = 'INVALIDATED'
            test.recovery_action = 'AUTO_ABORT_CRITICAL_LEAK'
            log_event('CRITICAL', f'{test.branch_id}: Abortado por fuga crítica')
        
        db.update(test)
    
    # Transición según resultado
    tests_running = [t for t in active_tests if t.status == 'RUNNING']
    if tests_running:
        return 'SUPV'  # Al menos una sigue
    else:
        return 'STANDBY'  # Todas abortadas
```

**Escenarios posibles:**
- **Ambas OK:** → SUPV (control paralelo normal, automático)
- **Una OK, otra necesita repr.:** → COLECTOR (repr. secuencial) → SUPV
- **Una OK, otra abortada:** → SUPV (solo la OK continúa)
- **Ambas abortadas:** → STANDBY (ramas con presión residual, requiere intervención manual)

---

## 5. Checklists Operativos

### 5.1. Checklist Normal (Nuevo Ensayo)

**Obligatorio antes de iniciar cualquier ensayo nuevo.**

```yaml
Checklist de Inicio de Ensayo:
  Fluido y Purgado:
    - [ ] Sistema purgado correctamente (sin aire residual)
    - [ ] Nivel de aceite suficiente en tanque
  
  Probeta:
    - [ ] Probeta montada correctamente en la rama
    - [ ] Conexiones hidráulicas apretadas (sin fugas visibles)
    - [ ] Válvulas de la rama en posición correcta
  
  Seguridad:
    - [ ] EPP colocado (gafas, guantes si aplica)
    - [ ] Área de prueba despejada de personal no autorizado
    - [ ] Tanque de contención posicionado
    - [ ] E-Stop funcional (si existe)
  
  Parámetros:
    - [ ] PN y tipo de ensayo verificados
    - [ ] Presión objetivo (Pe) correcta
    - [ ] Duración configurada
  
  Operador:
    - Nombre: __________________
    - Fecha: ___________________
    - Firma: __________________
```

**Implementación en HMI:**
- Checkboxes interactivos
- Obligatorio marcar TODOS antes de habilitar botón "INICIAR ENSAYO"
- Guardar `tests.checklist_ok = TRUE` y `checklist_type = 'normal'`

### 5.2. Checklist de Recuperación (Post-Blackout)

**Obligatorio al reanudar un ensayo tras un blackout.**

```yaml
Checklist de Recuperación Post-Blackout:
  Inspección Visual:
    - [ ] Probeta inspeccionada visualmente (sin deformación aparente)
    - [ ] NO hay fugas de aceite en conexiones o probeta
    - [ ] Válvulas ON/OFF en estado seguro (cerradas NC, pin=0)
  
  Seguridad Aumentada:
    - [ ] Área evacuada (NO hay personal cerca de la probeta)
    - [ ] Tanque de contención verificado
    - [ ] E-Stop funcional
  
  Condiciones del Sistema:
    - [ ] Sistema completamente despresurizado (P ≈ 0 bar)
    - [ ] Alimentación eléctrica estable (no fluctuaciones)
    - [ ] Sensores respondiendo correctamente
  
  Recuperación Específica:
    - [ ] Ensayo previo revisado (parámetros y tiempo transcurrido)
    - [ ] Operador confirma que es seguro continuar
    - [ ] (Nota: El purgado original sigue siendo válido)
  
  Operador:
    - Nombre: __________________
    - Fecha: ___________________
    - Notas adicionales: ______________________
    - Firma: __________________
```

**Checklist unificado para 2 ramas:**

Si ambas ramas están en recuperación, primero mostrar un checklist común:

```yaml
Checklist de Recuperación del Sistema (Ambas Ramas):
  Sistema General:
    - [ ] Inspección visual de TODO el banco completada
    - [ ] Alimentación eléctrica estable
    - [ ] Sensores de presión de ambas ramas OK
    - [ ] Sensor de temperatura OK
    - [ ] Área completamente evacuada
    - [ ] Operador autorizado presente
  
  Condiciones Iniciales:
    - [ ] Ambas ramas despresorizadas (P ≈ 0)
    - [ ] Motor OFF
    - [ ] Válvula proporcional en 0%
  
  Decisión de Recuperación:
    - Se procederá a evaluar cada rama individualmente
    - Rama A primero, luego Rama B (orden secuencial)
```

Luego, checklist específico por rama (enfoque en probeta de esa rama).

### 5.3. Validación en Software

```python
def validate_checklist(checklist_data: dict, checklist_type: str) -> bool:
    """Valida que todos los ítems del checklist estén marcados."""
    if checklist_type == 'normal':
        required_items = [
            'purge_done', 'specimen_mounted', 'connections_tight',
            'valves_correct', 'epp_on', 'area_clear', 'tank_ok',
            'params_verified', 'operator_signed'
        ]
    elif checklist_type == 'recovery':
        required_items = [
            'visual_inspection', 'no_leaks', 'valves_position',
            'area_evacuated', 'tank_ok', 'system_depressurized',
            'power_stable', 'sensors_ok', 'operator_confirms',
            'operator_signed'
        ]
    else:
        raise ValueError(f"Unknown checklist type: {checklist_type}")
    
    return all(checklist_data.get(item, False) for item in required_items)
```

---

## 6. Parámetros de Control y Timeouts

### 6.1. Timeouts de Rampa por Tipo de Ensayo

| Tipo Ensayo | PN típico | Pe típico | T_rampa_max | Justificación |
|-------------|-----------|-----------|-------------|---------------|
| 6 min (α=4.7) | 10-30 bar | 47-141 bar | **60 s** | Ensayo corto, rampa rápida |
| 1 h (α=4.2) | 10-40 bar | 42-168 bar | **90 s** | Presiones altas, rampa moderada |
| 1000 h (α=2.9) | 10-50 bar | 29-145 bar | **120 s** | Ensayo largo, rampa conservadora |
| Custom | Variable | Variable | **120 s** | Configurable, default conservador |

**Implementación:**
```python
RAMP_TIMEOUTS = {
    '6min': 60,
    '1h': 90,
    '1000h': 120,
    'custom': 120
}

def get_ramp_timeout(test_type: str, Pe_set: float) -> int:
    """Retorna timeout de rampa en segundos."""
    base_timeout = RAMP_TIMEOUTS.get(test_type, 120)
    
    # Ajuste opcional por presión objetivo
    if Pe_set > 150:  # Presiones muy altas
        return base_timeout + 30
    
    return base_timeout
```

### 6.2. Banda de Control de Presión

**Banda nominal:** **±2%** de Pe_set

```python
band_pct = 2.0  # %
band_abs = Pe_set * band_pct / 100  # bar

P_min = Pe_set - band_abs
P_max = Pe_set + band_abs

# Ejemplo: Pe = 100 bar, banda = ±2%
# P_min = 98 bar
# P_max = 102 bar
```

**Para ensayos Custom:** El operador puede especificar banda diferente (ej: ±1%, ±3%, ±ΔP absoluto).

### 6.3. Histéresis de Caída de Presión

Evita repesurización por ruido/fluctuaciones.

```python
T_hys = 5  # segundos
counter_below_band = 0

if P_branch < P_min:
    counter_below_band += 1
    if counter_below_band >= T_hys:
        trigger_repressurization()
else:
    counter_below_band = 0  # Reset
```

### 6.4. Detección de Fuga por Frecuencia de Represurizaciones

**Nueva lógica:** Analizar patrones de represurización para detectar fugas.

```python
# Configuración de detección de fuga
LEAK_DETECTION = {
    'window_minutes': 60,  # Ventana de análisis: 1 hora
    'max_repress_per_window': 3,  # Límite para considerar fuga
    'warning_threshold': 2,  # Advertencia temprana
}

def check_leak_by_frequency(test_id: str):
    """Detecta fuga analizando frecuencia de represurizaciones."""
    window_start = datetime.now() - timedelta(minutes=LEAK_DETECTION['window_minutes'])
    
    # Contar represurizaciones en la ventana
    repress_count = db.query("""
        SELECT COUNT(*) FROM events 
        WHERE test_id = ? AND code LIKE 'REPRESS_ATTEMPT_%' 
        AND ts >= ?
    """, test_id, window_start).fetchone()[0]
    
    if repress_count >= LEAK_DETECTION['max_repress_per_window']:
        log_event('LEAK_WARNING', f'{repress_count} represurizaciones en {LEAK_DETECTION["window_minutes"]} min')
        notify_hmi('⚠️ POSIBLE FUGA DETECTADA - Revisar conexiones')
        return True
    elif repress_count >= LEAK_DETECTION['warning_threshold']:
        log_event('LEAK_ALERT', f'{repress_count} represurizaciones - Monitorear')
        return False
    
    return False
```

### 6.5. Detección de Sobrepresión (OVP) - SOLO ALARMA

**Umbral:** `P_branch > Pe_set + 2%` sostenido por **2 segundos**

```python
OVP_threshold = Pe_set * 1.02  # +2% (nueva banda)
OVP_duration = 2  # segundos
counter_ovp = 0

if P_branch > OVP_threshold:
    counter_ovp += 1
    if counter_ovp >= OVP_duration:
        log_event('OVP_ALARM', f'P = {P_branch:.2f} bar > {OVP_threshold:.2f} bar')
        notify_hmi('⚠️ SOBREPRESIÓN DETECTADA - Revisar hardware')
        # NO abortar - solo alarma y log
        # Continuar monitoreo normal
else:
    counter_ovp = 0
```

**Nota:** OVP es solo ALARMA + LOG. No se aborta el ensayo (muy improbable que ocurra).

### 6.6. Parámetros de Represurización

```python
REPRESS_CONFIG = {
    'max_attempts_per_episode': None,  # SIN LÍMITE - represurizar las veces necesarias
    'stability_time_s': 10,  # Tiempo en banda tras repr. para considerar OK
    'episode_reset_time_s': 300,  # 5 min en banda → reset contador episodio
    'overpressure_margin': 0.015,  # +1.5% sobre Pe durante repr.
    'preventive_threshold': 0.015,  # Represurizar en -1.5% (preventivo)
    'critical_leak_threshold': 0.20,  # Fuga crítica ≥20% → ABORTAR
}

def repressurize_branch(branch_id: str, Pe_set: float):
    """
    Secuencia de represurización MEJORADA v2.0 con llenado simultáneo.
    
    MEJORA CLAVE: Abrir rama ANTES de presurizar para evitar golpe de ariete.
    """
    attempt = get_current_episode_attempts(branch_id)
    
    # Verificar fuga crítica (≥20%)
    if P_branch < Pe_set * (1 - REPRESS_CONFIG['critical_leak_threshold']):
        log_event('CRITICAL_LEAK_20PCT', f'P = {P_branch:.2f} bar < {Pe_set * 0.8:.2f} bar')
        abort_test('CRITICAL_LEAK')
        return
    
    log_event('REPRESS_ATTEMPT', f'Attempt {attempt + 1} (SIN LÍMITE)')
    
    # Verificar detección de fuga por frecuencia
    if check_leak_by_frequency(test_id):
        log_event('LEAK_WARNING', 'Fuga detectada por frecuencia de represurizaciones')
        # NO abortar - solo alertar al operario
    
    # 1. Calcular presión objetivo (target reducido a +1% para quedar dentro de banda ±2%)
    target_branch_pressure = Pe_set * 1.01  # +1.0% sobre Pe (antes era 1.015)
    
    # 2. ABRIR rama ANTES de presurizar (CLAVE: evita golpe de ariete)
    set_valve_onoff(branch_id, 'OPEN')
    log_event('REPRESS_BRANCH_OPEN', 'Rama abierta para llenado simultáneo')
    
    # 3. Ajustar colector para presurizar (rama ya abierta)
    set_proportional_valve(target_branch_pressure)
    log_event('REPRESS_COLLECTOR_ADJUST', f'Colector + Rama presurizando juntos a {target_branch_pressure:.2f} bar')
    
    # 4. Esperar a que RAMA alcance presión objetivo (monitorear rama, no colector)
    if not wait_for_branch_pressure(branch_id, target_branch_pressure, timeout=30):
        log_event('REPRESS_FAIL', 'Rama no alcanzó presión objetivo')
        set_valve_onoff(branch_id, 'CLOSED')  # Cerrar de todas formas
        increment_episode_attempts(branch_id)
        return False
    
    # 5. Cerrar ON/OFF de rama (aislar)
    set_valve_onoff(branch_id, 'CLOSED')
    log_event('REPRESS_BRANCH_CLOSE', f'Rama cerrada en {get_branch_pressure(branch_id):.2f} bar')
    
    # 6. Despresurizar colector para próximo uso
    set_proportional_valve(0)  # Abrir proporcional (despresuriza)
    log_event('REPRESS_COLECTOR_DEPRESS', 'Colector despresurizado para próximo test')
    
    # 7. Verificar presión resultante en banda
    if is_pressure_in_band(Pe_set):
        log_event('REPRESS_OK', f'Represurización exitosa - P = {get_branch_pressure(branch_id):.2f} bar')
        increment_episode_attempts(branch_id)
        return True
    else:
        log_event('REPRESS_UNSTABLE', f'Presión no estable: {get_branch_pressure(branch_id):.2f} bar')
        increment_episode_attempts(branch_id)
        return False
```

**Reset del contador de episodio:**
```python
def check_episode_reset(branch_id: str):
    """Si la presión lleva 5 min en banda, resetear contador de episodio."""
    if time_in_band_seconds(branch_id) >= REPRESS_CONFIG['episode_reset_time_s']:
        reset_episode_attempts(branch_id)
        log_event('REPRESS_EPISODE_RESET', 'Episode counter reset after 5 min stability')
```

### 6.7. Log Detallado de Represurizaciones

**Estructura del log JSON:**
```json
{
  "repress_log": [
    {
      "timestamp": "2024-10-17T14:30:15Z",
      "attempt": 1,
      "p_before": 98.5,
      "p_after": 100.2,
      "p_drop_level": -1.5,
      "duration_s": 12.3,
      "success": true,
      "trigger": "preventive_threshold"
    },
    {
      "timestamp": "2024-10-17T15:45:22Z", 
      "attempt": 2,
      "p_before": 98.8,
      "p_after": 100.1,
      "p_drop_level": -1.2,
      "duration_s": 8.7,
      "success": true,
      "trigger": "band_below_min"
    }
  ]
}
```

**Campos del log:**
- `timestamp`: Momento exacto de la represurización
- `attempt`: Número de intento (sin límite)
- `p_before`: Presión antes de represurizar
- `p_after`: Presión después de represurizar
- `p_drop_level`: Nivel de caída detectado (% de Pe)
- `duration_s`: Duración del proceso de represurización
- `success`: Si la represurización fue exitosa
- `trigger`: Causa que activó la represurización

---

## 7. Reglas de Aborto Automático

### 7.1. Matriz de Condiciones de Aborto

| Condición | Umbral | Duración | Acción | Estado Final |
|-----------|--------|----------|--------|--------------|
| **Sobrepresión (OVP)** | P > Pe + 5% | > 2 s | ABORT rama, SAFE sistema | SAFE |
| **Fuga persistente** | 3 intentos repr. fallidos | - | FAIL rama, dejar con presión residual | SUPV (sigue) |
| **Timeout rampa** | T_rampa > T_max | - | ABORT rama | SAFE |
| **E-Stop** | Hardware trigger | Inmediato | ABORT global | SAFE |
| **Falla sensor crítico** | NaN, Inf, fuera de rango | > 3 s | ABORT rama/global | SAFE o FAULT |
| **Operador ABORT** | Botón HMI | Inmediato | ABORT rama o global | SAFE |

### 7.2. Aborto de Rama vs Aborto Global

**Aborto de Rama (solo afecta una rama):**
- Fuga persistente (max intentos repr.)
- Timeout rampa de esa rama específica
- Operador aborta ensayo de esa rama

**Acción:**
- Rama → status = 'FAIL' o 'ABORTED'
- Despresurizar solo esa rama (abrir ON/OFF)
- La otra rama continúa si está activa
- Sistema permanece en SUPV

**Aborto Global (afecta todo el sistema):**
- Sobrepresión (OVP) en cualquier rama
- E-Stop activado
- Falla crítica de sensor (bomba/colector)
- Falla de comunicación I2C persistente
- Operador aborta sistema completo

**Acción:**
- Todas las ramas → status = 'ABORTED'
- Motor OFF inmediato
- Válvula proporcional → 0% (4 mA, abierta a tanque)
- Todas las válvulas ON/OFF → ABRIR temporalmente (pin=1)
- Esperar despresurización colector + ramas (P < 0.3 bar)
- Cerrar válvulas ON/OFF (pin=0, estado seguro)
- Sistema → SAFE
- Generar eventos en log
- Requiere ACK de operador y POST para volver a STANDBY

### 7.3. Flujo de Aborto Global

```python
def abort_global(reason: str):
    """Aborto global del sistema con despresurización completa."""
    log_event('CRITICAL', f'GLOBAL ABORT: {reason}')
    
    # 1. Hardware a estado seguro (inmediato)
    set_motor('OFF')
    set_proportional_valve(0)  # 0% = 4 mA (abierta a tanque)
    
    # 2. Despresurizar ramas (secuencia controlada)
    set_valve_onoff('RAMA_A', 'OPEN')  # pin=1, conecta a colector
    set_valve_onoff('RAMA_B', 'OPEN')  # pin=1, conecta a colector
    
    # 3. Esperar despresurización (colector drena a tanque vía proporcional)
    wait_for_pressure(target=0.3, timeout=60)  # Esperar P < 0.3 bar
    
    # 4. Cerrar válvulas ON/OFF (estado seguro)
    set_valve_onoff('RAMA_A', 'CLOSED')  # pin=0, estado default
    set_valve_onoff('RAMA_B', 'CLOSED')  # pin=0, estado default
    
    # 5. Actualizar tests activos
    active_tests = db.query("SELECT * FROM tests WHERE status='RUNNING'")
    for test in active_tests:
        test.status = 'ABORTED'
        test.abort_reason = reason
        test.completed_at = datetime.now()
        db.update(test)
        log_event('TEST_ABORT', f'Test {test.id} aborted: {reason}', test_id=test.id)
    
    # 6. Transición a SAFE
    enter_SAFE_state()
    
    # 7. Notificar HMI
    notify_hmi({
        'event': 'GLOBAL_ABORT',
        'reason': reason,
        'requires_acknowledgment': True
    })
```

### 7.4. Recuperación desde SAFE

Después de un ABORT y estado SAFE:

1. **Operador ACK:** Confirma que revisó el problema y es seguro continuar
2. **POST completo:** Verifica hardware (hasta 3 intentos)
3. **Si POST OK:** Transición SAFE → STANDBY
4. **Si POST FAIL:** Permanece en SAFE (o → FAULT tras 3 intentos)

---

## 8. Exportación de Datos

### 8.1. CSV por Ensayo

Al finalizar un ensayo (OK, FAIL, ABORTED), exportar automáticamente:

**Archivo:** `test_{test_id}_{timestamp}.csv`

**Contenido:**
```csv
# Test Report
# Test ID: 550e8400-e29b-41d4-a716-446655440000
# Branch: RAMA_A
# Type: 1h (alpha=4.2)
# PN: 25 bar, Pe: 105 bar, Band: ±2.0% (±2.1 bar)
# Operator: Juan Pérez
# Started: 2024-10-17 10:30:00
# Completed: 2024-10-17 11:30:00
# Status: OK
# Blackout: No
# Repress attempts: 1
# Notes: Test completed successfully
#
timestamp,p_pump_bar,p_branch_bar,temp_c,valve_branch,valve_prop_ma,motor,event
2024-10-17 10:30:05,0.5,0.3,25.1,CLOSED,8.5,ON,
2024-10-17 10:30:10,10.2,10.0,25.2,CLOSED,10.2,ON,
...
2024-10-17 11:15:30,102.3,104.8,26.5,CLOSED,15.8,ON,REPRESS_ATTEMPT_1
...
2024-10-17 11:30:00,103.1,105.0,26.8,CLOSED,15.9,ON,TEST_COMPLETE
```

### 8.2. Reporte PDF (Futuro)

Incluir:
- Parámetros del ensayo
- Gráfica de presión vs tiempo
- Eventos críticos
- Estadísticas (tiempo en banda, desviación estándar, max/min presión)
- Firma digital del operador

---

## 9. Configuración del Sistema

### 9.1. Archivo `config.yaml`

```yaml
system:
  name: "Banco de Pruebas Hidráulico Halpern"
  version: "2.0"
  location: "Planta Principal"

hardware:
  pressure_sensors:
    rama_a:
      type: "ADS1115"
      i2c_address: 0x48
      channel: 0
      range_bar: [0, 65]
      calibration_offset: 0.0
      calibration_scale: 1.0
    rama_b:
      type: "ADS1115"
      i2c_address: 0x48
      channel: 1
      range_bar: [0, 65]
      calibration_offset: 0.0
      calibration_scale: 1.0
    pump:
      type: "ADS1115"
      i2c_address: 0x48
      channel: 2
      range_bar: [0, 65]
  
  temperature_sensor:
    type: "ADS1115"
    i2c_address: 0x48
    channel: 3
    range_c: [0, 80]
  
  proportional_valve:
    type: "MCP4725"
    i2c_address: 0x60
    output_range_ma: [4, 20]
    output_range_bar: [0, 60]
    ramp_rate_ma_s: 0.5  # mA/s
  
  valves_onoff:
    rama_a:
      gpio_pin: 17
      default_state: "OPEN"
    rama_b:
      gpio_pin: 27
      default_state: "OPEN"
  
  motor:
    gpio_pin: 22
    default_state: "OFF"

control:
  band_default_pct: 2.0
  hysteresis_time_s: 5
  stability_time_s: 10
  ovp_threshold_pct: 5
  ovp_duration_s: 2
  leak_threshold_pct: -5
  leak_duration_s: 5
  
  repressurization:
    max_attempts_per_episode: 3
    episode_reset_time_s: 300
    overpressure_margin_pct: 3
  
  ramp_timeouts:
    '6min': 60
    '1h': 90
    '1000h': 120
    'custom': 120

post:
  max_attempts: 3
  retry_delay_s: 2
  residual_pressure_threshold_bar: 0.3
  depressurization_timeout_s: 60

sampling:
  rates:
    '6min': 1.0    # Hz
    '1h': 0.2      # Hz (1 cada 5s)
    '1000h': 0.017 # Hz (1 cada 60s)
  deadband_pct: 0.5  # Para ensayos largos

database:
  path: "/var/lib/banco_pruebas/banco_pruebas.db"
  wal_mode: true
  backup_path: "/var/lib/banco_pruebas/backups/"

export:
  csv_auto_export: true
  csv_path: "/var/lib/banco_pruebas/exports/"
  pdf_enabled: false

logging:
  level: "INFO"
  file: "/var/log/banco_pruebas.log"
  max_size_mb: 100
  backup_count: 5
```

---

## 10. Glosario

| Término | Definición |
|---------|------------|
| **POST** | Power-On Self Test - Verificación de hardware al iniciar |
| **Blackout** | Apagón inesperado del sistema (pérdida de energía) |
| **Recovery** | Proceso de recuperación de ensayos tras un blackout |
| **OVP** | Over-Pressure - Sobrepresión más allá del umbral seguro |
| **Represurización** | Proceso automático de recuperar presión tras caída |
| **Episodio** | Secuencia de intentos de represurización para una caída de presión |
| **Banda** | Rango de presión aceptable alrededor de Pe (±% o ±ΔP) |
| **Histéresis** | Retardo antes de actuar, evita oscilaciones por ruido |
| **Pe** | Presión de ensayo = PN × α |
| **PN** | Presión nominal de la probeta |
| **α (alpha)** | Factor de seguridad (4.7, 4.2, 2.9 según norma) |
| **Rama** | Línea hidráulica independiente con probeta, válvula ON/OFF y sensor |
| **Colector** | Línea común de la bomba + válvula proporcional |
| **SAFE** | Estado seguro: despresurizado, motor OFF, listo para intervención |
| **FAULT** | Estado de falla crítica que requiere revisión técnica |

---

## 11. Referencias

- Norma IRAM-IAS U500-2325 (ensayos hidráulicos)
- SQLite WAL mode: https://www.sqlite.org/wal.html
- Raspberry Pi GPIO: https://pinout.xyz
- MCP4725 DAC datasheet
- ADS1115 ADC datasheet

---

**Documento elaborado por:** Sistema de Ingeniería  
**Última actualización:** 2024-10-17  
**Próxima revisión:** Post-implementación (feedback operativo)

