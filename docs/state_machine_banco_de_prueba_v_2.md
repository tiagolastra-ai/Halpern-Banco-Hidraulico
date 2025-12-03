# Máquina de Estados – Banco de Prueba Hidráulico (v4)

> **Alcance:** Control en Raspberry Pi Zero 2 de **motor ON/OFF**, **válvula proporcional 4–20 mA** (0–60 bar), **válvulas ON/OFF por rama** (abiertas por defecto), **válvula de despresurización a tanque**. Soporta **múltiples ramas en paralelo** con ensayos independientes (6 min, 1 h, 1000 h o Custom). Incluye **rampa de presurización**, **represurización ILIMITADA**, **POST con reintentos**, y **recuperación post-blackout**.

**Versión:** 4.0  
**Fecha:** Octubre 2024  
**Cambios principales vs v3:** 
- **Represurización SIN LÍMITE** de intentos (eliminado límite de 3)
- **Fuga crítica ≥20%** → ABORTAR inmediatamente
- **Sobrepresión** → Solo ALARMA + LOG (no aborto)
- **Represurización preventiva** en -1.5% (antes de llegar a -2%)
- **Detección inteligente de fugas** por frecuencia de represurizaciones
- **Prioridad** represurización > inicio de nuevos ensayos
- **Log detallado** de todas las represurizaciones
- **Comportamiento especial** para ensayos 1000h

---

## Índice

1. [Arquitectura de Threads](#1-arquitectura-de-threads)
2. [Diagrama de Flujo del Banco](#2-diagrama-de-flujo-del-banco)
3. [Diagrama de Flujo de Rama](#3-diagrama-de-flujo-de-rama)
4. [Estados del Sistema](#4-estados-del-sistema)
5. [POST (Power-On Self Test)](#5-post-power-on-self-test)
6. [Recuperación Post-Blackout](#6-recuperación-post-blackout)
7. [Parámetros de Control](#7-parámetros-de-control)
8. [Represurización Automática](#8-represurización-automática)
9. [Reglas de Aborto](#9-reglas-de-aborto)
10. [Eventos y Acciones](#10-eventos-y-acciones)
11. [Persistencia (SQLite)](#11-persistencia-sqlite)
12. [Matriz de Transiciones](#12-matriz-de-transiciones)

---

## 1) Arquitectura de Threads

### 1.1. Visión General

El sistema se ejecuta en **Raspberry Pi Zero 2** con una arquitectura de **3 threads independientes** más una región de seguridad transversal:

```
┌─────────────────────────────────────────────────────────────┐
│              Raspberry Pi Zero 2 W (512 MB RAM)             │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────────────┐  ┌──────────────────┐               │
│  │   Thread 1       │  │   Thread 2       │               │
│  │   CONTROL        │  │   HTTP Server    │               │
│  │   (Prioridad     │  │   (Prioridad     │               │
│  │   ALTA)          │  │   NORMAL)        │               │
│  │                  │  │                  │               │
│  │  Loop 1 Hz       │  │  FastAPI/Uvicorn │               │
│  │  Sensores I2C    │  │  Async requests  │               │
│  │  Actuadores      │  │  SSE streaming   │               │
│  │  Máquina Estados │  │  HMI WebUI       │               │
│  └────────┬─────────┘  └────────┬─────────┘               │
│           │                     │                          │
│           │  sensor_data_queue  │                          │
│           ├────────────────────>│                          │
│           │                     │                          │
│           │  command_queue      │                          │
│           │<────────────────────┤                          │
│           │                     │                          │
│           │  sample_queue       │                          │
│           ├─────────────────────┼─────────┐                │
│           │                     │         │                │
│           │                     │         ▼                │
│           │                     │    ┌──────────────────┐  │
│           │                     │    │   Thread 3       │  │
│           │                     │    │   PERSISTENCIA   │  │
│           │                     │    │   (Prioridad     │  │
│           │                     │    │   BAJA)          │  │
│           │                     │    │                  │  │
│           │                     │    │  Batch writes    │  │
│           │                     │    │  SQLite (WAL)    │  │
│           │                     │    │  Buffer 100      │  │
│           │                     │    │  Timeout 10s     │  │
│           │                     │    └──────────────────┘  │
│           │                     │                          │
│           └─────────────────────┴──────────────────────────┤
│                     Shared State (threading.Lock)          │
│           system_state, tests{}, sensors{}, actuators{}    │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │        Región Transversal: SEGURIDAD                │   │
│  │        (Puede interrumpir cualquier thread)         │   │
│  │  - E-Stop hardware                                  │   │
│  │  - Fuga crítica ≥20%                                │   │
│  │  - Sensor fail crítico                              │   │
│  │  → Forzar SAFE mode en Thread 1                    │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### 1.2. Thread 1: Control del Banco

**Responsabilidad:** Control crítico del sistema hidráulico

**Características:**
- **Frecuencia:** 1 Hz (ciclo exacto de 1000 ms)
- **Prioridad:** ALTA (puede usar `nice -10` en Linux)
- **No bloqueante:** Solo operaciones rápidas (< 50 ms)

**Tareas por ciclo (1 Hz):**
```python
def control_loop():
    while running:
        t_start = time.time()
        
        # 1. Leer sensores (I2C/ADC) - 10-20 ms
        sensors = read_sensors()  # P_rama_a, P_rama_b, P_col, T
        
        # 2. Ejecutar máquina de estados - 5-10 ms
        state_machine.update(sensors)
        
        # 3. Actualizar actuadores (DAC/GPIO) - 5-10 ms
        write_actuators(state_machine.outputs)
        
        # 4. Enviar datos a HTTP (non-blocking) - < 1 ms
        sensor_data_queue.put(current_state)
        
        # 5. Procesar comandos de HMI (non-blocking) - < 1 ms
        process_commands(command_queue)
        
        # 6. Enviar samples a persistencia (non-blocking) - < 1 ms
        sample_queue.put(current_sample)
        
        # 7. Watchdog reset
        reset_watchdog()
        
        # 8. Sleep hasta completar 1000 ms
        elapsed = time.time() - t_start
        time.sleep(max(0, 1.0 - elapsed))
```

**Estados manejados:**
- BOOT → POST → CHECK_PREV → STANDBY → READY → COLECTOR → SUPV
- Ver [`state_machine.mmd`](state_machine.mmd) para diagrama completo

### 1.3. Thread 2: HTTP Server

**Responsabilidad:** Interfaz HMI y API REST

**Características:**
- **Framework:** FastAPI con Uvicorn
- **Modo:** AsyncIO (async/await)
- **Prioridad:** NORMAL
- **Puerto:** 8000

**Funcionalidades:**
- **Endpoints REST:**
  - `POST /api/test/start` - Iniciar ensayo
  - `POST /api/test/abort` - Abortar ensayo
  - `GET /api/history/tests` - Consultar históricos
  - Ver [`api_reference.md`](api_reference.md) completo

- **Streaming SSE:**
  - `GET /stream/pressure` - Datos en tiempo real (1 Hz)
  - Formato: `data: {t, tests[], sensors{}}\n\n`

- **Archivos estáticos:**
  - Dashboard HTML/CSS/JS
  - Charts (uPlot)
  - Históricos

**Comunicación:**
```python
# Leer datos del controlador (non-blocking)
async def stream_pressure():
    while True:
        data = sensor_data_queue.get(timeout=0.1)
        yield f"data: {json.dumps(data)}\n\n"
        await asyncio.sleep(1)

# Enviar comandos al controlador
async def start_test(payload):
    command_queue.put({
        'cmd': 'START_TEST',
        'branch_id': payload['branch_id'],
        'params': {...}
    })
```

### 1.4. Thread 3: Persistencia

**Responsabilidad:** Guardado eficiente de datos

**Características:**
- **Frecuencia:** Variable (batch writes)
- **Prioridad:** BAJA (puede usar `nice +10`)
- **Base de datos:** SQLite con WAL mode

**Máquina de estados:**
```
IDLE → BUFFERING → WRITING → SYNCING → IDLE
```

**Lógica de buffering:**
```python
def persistence_loop():
    buffer = []
    last_write_time = time.time()
    
    while running:
        # Acumular samples
        try:
            sample = sample_queue.get(timeout=0.1)
            buffer.append(sample)
        except queue.Empty:
            pass
        
        # Escribir por lotes
        buffer_full = len(buffer) >= 100
        timeout_reached = (time.time() - last_write_time) >= 10
        
        if buffer_full or (timeout_reached and buffer):
            # WRITING
            db.executemany("INSERT INTO samples ...", buffer)
            db.commit()
            
            # SYNCING
            db.execute("PRAGMA wal_checkpoint(PASSIVE)")
            os.fsync(db_file.fileno())
            
            buffer.clear()
            last_write_time = time.time()
```

**Ventajas:**
- ✅ Thread de control nunca bloquea
- ✅ 99% menos escrituras a SD (menos desgaste)
- ✅ Batch writes más eficientes
- ✅ Puede sincronizar forzadamente en eventos críticos

**Pérdida máxima ante blackout:**
- Sin force_sync: 0-100 samples (0-100 segundos)
- Con force_sync en eventos críticos: 0-10 samples

### 1.5. Región de Seguridad (Transversal)

**Responsabilidad:** Garantizar operación segura

**Características:**
- **Máxima prioridad:** Puede interrumpir cualquier thread
- **Monitoreo continuo:** Evaluado en cada ciclo del Thread 1
- **Acción inmediata:** < 100 ms desde detección hasta modo seguro

**Condiciones que activan SAFE mode:**
```python
# En Thread 1 (Control)
def check_safety():
    # E-Stop hardware
    if gpio.read(PIN_ESTOP) == LOW:
        enter_safe_mode('E_STOP')
    
    # Fuga crítica ≥20%
    if P_branch < Pe_set * 0.8:
        enter_safe_mode('CRITICAL_LEAK')
    
    # Sensor inválido
    if not is_sensor_valid(P_branch):
        enter_safe_mode('SENSOR_FAIL')
    
    # I2C bus error
    if i2c_errors > 3:
        enter_safe_mode('I2C_FAIL')

def enter_safe_mode(reason):
    # Acción inmediata (< 100 ms)
    motor.off()
    proportional_valve.set(0)
    all_onoff_valves.open()
    
    # Notificar
    log_event('SAFE_MODE', reason)
    notify_hmi({'event': 'SAFE_MODE', 'reason': reason})
    
    # Cambiar estado
    system_state = 'SAFE'
```

### 1.6. Comunicación entre Threads

**Mecanismos:**

1. **Queues (thread-safe, non-blocking):**
   ```python
   sensor_data_queue = queue.Queue(maxsize=100)
   command_queue = queue.Queue(maxsize=10)
   sample_queue = queue.Queue(maxsize=1000)
   ```

2. **Shared State (con lock):**
   ```python
   shared_state = {
       'system_state': 'BOOT',
       'tests': {},      # {test_id: test_data}
       'sensors': {},    # {sensor_name: value}
       'actuators': {},  # {actuator_name: state}
   }
   state_lock = threading.Lock()
   
   # Escritura (Thread 1)
   with state_lock:
       shared_state['sensors']['P_rama_a'] = 42.3
   
   # Lectura (Thread 2)
   with state_lock:
       current_state = dict(shared_state)
   ```

3. **Event Flags (para shutdown):**
   ```python
   shutdown_event = threading.Event()
   
   # Desde main
   def signal_handler(sig, frame):
       shutdown_event.set()
   
   # En threads
   while not shutdown_event.is_set():
       # work...
   ```

### 1.7. Inicialización y Shutdown

**Secuencia de inicio (`main.py`):**
```python
def main():
    # 1. Crear queues y shared state
    sensor_data_queue = queue.Queue(maxsize=100)
    command_queue = queue.Queue(maxsize=10)
    sample_queue = queue.Queue(maxsize=1000)
    shared_state = {'system_state': 'BOOT', ...}
    state_lock = threading.Lock()
    
    # 2. Iniciar Thread 3 (Persistencia) primero
    persistence = PersistenceThread(sample_queue, ...)
    persistence.start()
    
    # 3. Iniciar Thread 1 (Control) - el más crítico
    controller = ControllerThread(
        sensor_data_queue, command_queue, sample_queue, ...
    )
    controller.start()
    
    # 4. Iniciar Thread 2 (HTTP Server) último
    http_server = HTTPServerThread(
        sensor_data_queue, command_queue, ...
    )
    http_server.start()
    
    # 5. Esperar señal de terminación
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    while not shutdown_event.is_set():
        time.sleep(1)
    
    # 6. Shutdown limpio
    controller.stop()
    persistence.stop()
    http_server.stop()
```

**Secuencia de shutdown limpio:**
1. Señal recibida (SIGTERM/SIGINT)
2. Thread 1: Detener ensayos activos, despresurizar, motor OFF
3. Thread 3: Flush buffer restante, sync a disco
4. Thread 2: Cerrar conexiones HTTP
5. Join threads (timeout 10s cada uno)
6. Exit

### 1.8. Ventajas de esta Arquitectura

| Aspecto | Ventaja |
|---------|---------|
| **Separación de responsabilidades** | Control crítico aislado de HTTP/Persistencia |
| **Robustez** | Crash en HTTP no afecta control del banco |
| **Timing preciso** | Loop 1 Hz no se bloquea por I/O lento |
| **Eficiencia** | Batch writes reducen desgaste de SD card |
| **Prioridades** | Control tiene prioridad sobre HTTP y persistencia |
| **Debugging** | Fácil identificar qué thread tiene problemas |
| **Escalabilidad** | Agregar threads adicionales sin afectar existentes |

---

## 2) Diagrama de Flujo del Banco

Ver máquina de estados formal completa: [`state_machine.mmd`](state_machine.mmd)

Ver diagrama de flujo detallado: [`estado_banco.mmd`](estado_banco.mmd)

### Flujo resumido:

```
BOOT 
  ↓
POST (3 intentos)
  ↓
CHECK_PREV (detección ensayos previos)
  ├─ No hay previos → STANDBY
  └─ Hay previos → RECOVERY
      ↓
RECOVERY (despresurizar + checklist + confirmación)
  ├─ Reanudar → READY → COLECTOR (con recovery_mode=true)
  └─ Invalidar → STANDBY
      ↓
STANDBY (depresurizado, motor OFF)
  ↓
READY (checklist OK, sin presión)
  ├─ Purgado requerido → PURGA → COLECTOR
  └─ Purgado OK → COLECTOR
      ↓
COLECTOR (presurizar a max Pe de ramas activas)
  ↓
SUPV (supervisión paralela de ramas)
  ├─ Ajuste presión → COLECTOR
  └─ Todas finalizadas → STANDBY

[Cualquier estado] → E-Stop / OVP / Falla crítica → SAFE → (ACK + POST) → STANDBY
```

### Estados críticos:

- **SAFE:** Motor OFF, proporcional 0%, todas ON/OFF abiertas, despresurizado. Requiere ACK operador + POST OK para salir.
- **FAULT:** Falla de hardware no recuperable (POST fallido 3 veces). Requiere intervención técnica.
- **RECOVERY:** Modo especial post-blackout con checklist específico y confirmación por rama.

---

## 2) Diagrama de Flujo de Rama

Ver archivo detallado: [`rama_estado.mmd`](rama_estado.mmd)

### Flujo resumido por rama:

```
ESPERA (ON/OFF abierta, sin ensayo)
  ↓
PLAN (asignar parámetros: PN, α, Pe, banda, duración)
  ↓
WAITP (esperar colector suficiente)
  ↓
RAMP (alcanzar Pe_set, T < T_rampa_max)
  ↓
CIERRE (aislar rama, iniciar cronómetro)
  ↓
ENSAYO (mantener presión en banda ±2%)
  ├─ OVP (P > Pe+5% > 2s) → ABORT
  ├─ Fuga rápida (ΔP < -5% en 5s) → DROP → REPR (hasta 3 intentos)
  ├─ Caída banda (T_hys > 5s) → DROP → REPR
  ├─ T >= T_objetivo & P en banda → OK
  └─ Operador ABORT → ABORT
      ↓
OK / NOK / ABORT / INVALID
  ↓
ENDSTATE (abrir ON/OFF, despresurizar, generar reporte)
  ↓
ESPERA
```

### Lógica de represurización:

- **Trigger:** P < banda_min sostenido > T_hys (5 s) o fuga rápida (-5% en 5s)
- **Intentos:** Hasta 3 por episodio
- **Episodio:** Se resetea tras 5 min de estabilidad en banda
- **Secuencia:** Abrir ON/OFF → ajustar proporcional → cerrar ON/OFF → verificar 10s
- **Fallo:** Si 3 intentos agotados → NOK (rama queda con presión residual, requiere inspección)

---

## 3) Estados del Sistema

### Estados Globales

| Estado | Descripción | Hardware | Transiciones |
|--------|-------------|----------|--------------|
| **BOOT** | Arranque inicial | N/A | → POST |
| **POST** | Verificación hardware | Lectura sensores, GPIOs | → CHECK_PREV (OK) / POST_RETRY / FAULT |
| **POST_RETRY** | Reintento POST | Delay 2s | → POST (intento < 3) |
| **CHECK_PREV** | Detección blackout | Query SQLite | → STANDBY / RECOVERY |
| **RECOVERY** | Recuperación post-blackout | Despresurizar ramas | → READY / STANDBY |
| **STANDBY** | Sistema seguro, disponible | Motor OFF, prop 0%, ON/OFF abiertas | → READY / SAFE |
| **READY** | Listo para operar | Sin presión, checklist OK | → PURGA / COLECTOR |
| **PURGA** | Ciclo de purgado | Motor ON, prop baja, abiertas | → COLECTOR |
| **COLECTOR** | Presurización común | Motor ON, rampa proporcional | → SUPV / SAFE |
| **SUPV** | Supervisión ramas activas | Control 1 Hz por rama | → COLECTOR / STANDBY / SAFE |
| **SAFE** | Modo seguro tras falla | Motor OFF, depresurizado | → STANDBY (ACK + POST) |
| **FAULT** | Falla crítica | Todas salidas OFF | → STANDBY (técnico + POST) |

### Estados por Rama

| Estado | Descripción | Válvula ON/OFF | Cronómetro |
|--------|-------------|----------------|------------|
| **ESPERA** | Disponible | OPEN | - |
| **PLAN** | Parámetros asignados | OPEN | - |
| **WAITP** | Espera colector | OPEN | - |
| **RAMP** | Alcanzando Pe | OPEN | - |
| **CIERRE** | Aislamiento | CLOSED | STOP |
| **ENSAYO** | Mantenimiento presión | CLOSED | RUNNING |
| **DROP** | Caída presión detectada | CLOSED | PAUSED |
| **REPR** | Represurización | OPEN → CLOSED | PAUSED |
| **OK** | Ensayo exitoso | CLOSED | DONE |
| **NOK** | Ensayo fallido | CLOSED (residual) | DONE |
| **ABORT** | Abortado | CLOSED | DONE |
| **INVALID** | Invalidado (post-blackout) | OPEN | - |
| **ENDSTATE** | Finalización | OPEN (despres.) | - |

---

## 4) POST (Power-On Self Test)

### 4.1. Alcance

Verificación de hardware al iniciar (o tras salir de SAFE/FAULT).

**Checklist técnico:**
1. Sensores de presión (Rama A, Rama B, colector): lectura válida [0, 65] bar
2. Sensor de temperatura: lectura válida [0, 80] °C
3. Estados digitales: GPIOs OK, motor OFF, válvulas OPEN
4. Alimentación 24V OK (si monitoreado)
5. Presión residual: Si `P > 0.3 bar` → WARNING + despresurizar

### 4.2. Lógica de Reintentos

```python
for attempt in range(1, 4):
    result = run_POST()
    if result.ok:
        log_event('POST_OK', f'Attempt {attempt}')
        return SUCCESS
    elif result.residual_pressure:
        log_event('POST_WARNING', 'Residual pressure detected')
        enter_SAFE_state()
        depressurize_system()
        time.sleep(5)
        continue
    else:
        log_event('POST_FAIL', f'Attempt {attempt}/3: {result.error}')
        time.sleep(2)

enter_FAULT_state()
```

### 4.3. Resultados

| Resultado | Próximo Estado | Notas |
|-----------|----------------|-------|
| POST OK + No ensayos previos + P < 0.3 bar | STANDBY | Flujo normal |
| POST OK + No ensayos previos + P > 0.3 bar | STANDBY | WARNING presión anormal (sin ensayo) |
| POST OK + Ensayos previos detectados | RECOVERY_AUTO | Blackout → Recuperación automática |
| POST FAIL (intento < 3) | POST_RETRY | Delay 2s |
| POST FAIL (3 intentos) | FAULT | Requiere técnico |

---

## 5) Recuperación Post-Blackout

### 5.1. Detección

Al completar POST exitoso, se consulta SQLite:

```sql
SELECT * FROM tests WHERE status='RUNNING';
```

Si hay resultados:
- Verificar `system_state.last_shutdown_type`
  - `'CLEAN'` → Apagado deliberado (WARNING)
  - `'BLACKOUT'` o NULL → Blackout confirmado
- Actualizar tests: `blackout_flag = TRUE`, calcular `blackout_duration_sec`
- Transición: → RECOVERY

### 5.2. Flujo de Recuperación AUTOMÁTICA

**Filosofía:** Recuperación 100% automática (puede ocurrir de noche sin operarios).

**Por cada rama con ensayo activo:**

1. **Leer presión actual (SIN despresurizar):**
   - Leer `P_current` del sensor
   - Obtener `Pe_set` del ensayo (SQLite)
   - ⚠️ **NO tocar válvulas** (preservar presión del ensayo)

2. **Evaluar automáticamente:**
   ```python
   delta_pct = ((P_current - Pe_set) / Pe_set) * 100
   
   if abs(delta_pct) <= 2.0:
       action = 'AUTO_CONTINUE_DIRECT'     # Continuar directo
   elif -2.0 > delta_pct >= -20.0:
       action = 'AUTO_REPRESS_THEN_CONTINUE'  # Represurizar y continuar
   else:
       action = 'AUTO_ABORT_CRITICAL_LEAK'   # Abortar, NO despresurizar
   ```

3. **Guardar datos:**
   ```python
   test.P_after_blackout = P_current
   test.delta_after_blackout_pct = delta_pct
   test.recovery_action = action
   test.recovery_timestamp = datetime.now()
   db.update(test)
   ```

4. **Ejecutar acción AUTOMÁTICA:**

   **Caso A: Presión en banda (continuar directo)**
   - Transición: RECOVERY → SUPV
   - Cronómetro resume desde `t_elapsed_sec`
   - Log: `RECOVERY_AUTO_CONTINUE`
   - Notificación para operario: "✅ Ensayo continuó automáticamente"

   **Caso B: Presión fuera de banda (represurizar)**
   - Transición: RECOVERY → COLECTOR
   - Represurizar automáticamente
   - Si exitoso → SUPV, cronómetro resume
   - Log: `RECOVERY_AUTO_REPRESS_OK`
   - Notificación: "⚠️ Represurizado automáticamente"

   **Caso C: Fuga crítica (abortar sin despresurizar)**
   - Test: `status = 'INVALIDATED'`
   - Transición: RECOVERY → STANDBY
   - ⚠️ **NO despresurizar** (rama queda con presión residual)
   - Log: `RECOVERY_AUTO_ABORT_LEAK`
   - Notificación: "❌ Abortado por fuga crítica - Presión residual"

### 5.3. Múltiples Ramas

Si ambas ramas tenían ensayos activos, se evalúan **secuencialmente y automáticamente**:

1. Rama A: Evaluar presión, decidir acción automática
2. Rama B: Evaluar presión, decidir acción automática
3. Ejecutar acciones en orden (primero A, luego B si ambas necesitan repr.)
4. Transición según resultado:
   - Ambas OK → SUPV
   - Al menos una OK → SUPV
   - Ambas abortadas → STANDBY

**Sin intervención del operador** - todo automático para permitir recuperación nocturna.

---

## 6) Parámetros de Control

### 6.1. Banda de Control de Presión

**Banda nominal:** **±2%** de Pe_set

```python
band_pct = 2.0  # %
band_abs = Pe_set * (band_pct / 100)  # bar

P_min = Pe_set - band_abs
P_max = Pe_set + band_abs

# Represurización preventiva
preventive_threshold = Pe_set * 0.985  # -1.5% (antes de llegar a -2%)
```

**Ejemplo:** Pe = 100 bar → banda = ±2.0 bar → [98, 102] bar  
**Preventivo:** Represurizar cuando P < 98.5 bar (evitar llegar a 98 bar)

### 6.2. Timeouts de Rampa por Tipo de Ensayo

| Tipo | PN típico | Pe típico | **T_rampa_max** | Razón |
|------|-----------|-----------|-----------------|-------|
| **6 min** (α=4.7) | 10-30 bar | 47-141 bar | **60 s** | Ensayo corto, rampa rápida |
| **1 h** (α=4.2) | 10-40 bar | 42-168 bar | **90 s** | Presiones altas, moderado |
| **1000 h** (α=2.9) | 10-50 bar | 29-145 bar | **120 s** | Ensayo largo, conservador |
| **Custom** | Variable | Variable | **120 s** | Configurable |

**Implementación:**
```python
RAMP_TIMEOUTS = {'6min': 60, '1h': 90, '1000h': 120, 'custom': 120}

if elapsed_time > RAMP_TIMEOUTS[test_type]:
    log_event('TIMEOUT_RAMPA', f'T={elapsed_time}s > max={RAMP_TIMEOUTS[test_type]}s')
    abort_test('TIMEOUT_RAMPA')
```

### 6.3. Histéresis de Caída de Presión

Evita represurización por ruido.

```python
T_hys = 5  # segundos
counter_below_band = 0

if P_branch < P_min:
    counter_below_band += 1
    if counter_below_band >= T_hys:
        trigger_repressurization()
else:
    counter_below_band = 0
```

### 6.4. Detección Inteligente de Fugas

**Nueva lógica:** Analizar frecuencia de represurizaciones para detectar fugas.

```python
LEAK_DETECTION = {
    'window_minutes': 60,  # Ventana de análisis: 1 hora
    'max_repress_per_window': 3,  # Límite para considerar fuga
    'warning_threshold': 2,  # Advertencia temprana
}

def check_leak_by_frequency(test_id: str):
    """Detecta fuga analizando frecuencia de represurizaciones."""
    window_start = datetime.now() - timedelta(minutes=60)
    repress_count = count_repressurizations_in_window(test_id, window_start)
    
    if repress_count >= 3:
        log_event('LEAK_WARNING', f'{repress_count} represurizaciones en 1h')
        notify_hmi('⚠️ POSIBLE FUGA DETECTADA - Revisar conexiones')
        return True
    elif repress_count >= 2:
        log_event('LEAK_ALERT', f'{repress_count} represurizaciones - Monitorear')
        return False
    
    return False
```

**Ventajas:**
- ✅ Detecta fugas graduales en ensayos largos
- ✅ No interrumpe ensayos innecesariamente
- ✅ Alerta temprana al operario
- ✅ Basado en patrones reales, no umbrales fijos

### 6.5. Detección de Sobrepresión (OVP) - SOLO ALARMA

```python
OVP_threshold = Pe_set * 1.02  # +2% (nueva banda)
OVP_duration = 2  # segundos
counter_ovp = 0

if P_branch > OVP_threshold:
    counter_ovp += 1
    if counter_ovp >= OVP_duration:
        log_event('OVP_ALARM', f'P={P_branch:.2f}bar > {OVP_threshold:.2f}bar')
        notify_hmi('⚠️ SOBREPRESIÓN DETECTADA - Revisar hardware')
        # NO abortar - solo alarma y log
        # Continuar monitoreo normal
else:
    counter_ovp = 0
```

**Nota:** OVP es solo ALARMA + LOG. No se aborta el ensayo (muy improbable que ocurra).

---

## 7) Represurización Automática

### 7.1. Configuración

```python
REPRESS_CONFIG = {
    'max_attempts_per_episode': None,  # SIN LÍMITE - represurizar las veces necesarias
    'stability_time_s': 10,  # Tiempo en banda tras repr.
    'episode_reset_time_s': 300,  # 5 min → reset contador
    'overpressure_margin_pct': 1.0,  # +1.0% sobre Pe durante repr. (dentro de banda ±2%)
    'preventive_threshold_pct': 1.5,  # Represurizar en -1.5% (preventivo)
    'critical_leak_threshold_pct': 20,  # Fuga crítica ≥20% → ABORTAR
}
```

### 7.2. Lógica de Episodios

- **Episodio:** Desde que sale de banda hasta que se estabiliza (o falla)
- **Contador:** SIN LÍMITE de intentos por episodio
- **Reset:** Si presión estable en banda por ≥ 5 min → contador = 0
- **Fuga crítica:** Si P < Pe × 0.8 (≥20% caída) → ABORTAR inmediatamente
- **Filosofía:** Sistema debe intentar continuar siempre (especialmente ensayos 1000h)

### 7.3. Secuencia de Represurización MEJORADA v2.0

**MEJORA PRINCIPAL:** Llenado simultáneo (colector + rama) para evitar golpe de ariete.

```python
def repressurize_branch(branch_id, Pe_set):
    """
    Secuencia MEJORADA v2.0 con llenado simultáneo.
    
    CAMBIO CLAVE: Abrir rama ANTES de presurizar (evita golpe de ariete).
    """
    attempt = get_episode_attempts(branch_id)
    
    # Verificar fuga crítica (≥20%)
    if P_branch < Pe_set * 0.8:
        log_event('CRITICAL_LEAK_20PCT', f'P={P_branch:.2f}bar < {Pe_set*0.8:.2f}bar')
        abort_test('CRITICAL_LEAK')
        return FAIL
    
    log_event('REPRESS_ATTEMPT', f'Attempt {attempt+1} (SIN LÍMITE)')
    
    # 1. Calcular presión objetivo (reducido a +1% para quedar dentro de banda ±2%)
    target_branch_pressure = Pe_set * 1.01  # +1.0% sobre Pe
    
    # 2. ABRIR rama ANTES de presurizar (CLAVE: evita golpe de ariete)
    set_valve_onoff(branch_id, 'OPEN')
    log_event('REPRESS_BRANCH_OPEN', 'Rama abierta - llenado simultáneo')
    
    # 3. Ajustar colector para presurizar (rama ya abierta)
    set_proportional_valve(target_branch_pressure)
    log_event('REPRESS_SIMULTANEOUS', f'Colector + Rama → {target_branch_pressure:.2f}bar')
    
    # 4. Esperar a que RAMA alcance presión objetivo (monitorear rama, no colector)
    if not wait_for_branch_pressure(branch_id, target_branch_pressure, timeout=30):
        log_event('REPRESS_FAIL', 'Rama no alcanzó presión objetivo')
        set_valve_onoff(branch_id, 'CLOSED')
        increment_episode_attempts(branch_id)
        return FAIL
    
    # 5. Cerrar ON/OFF de rama (aislar)
    set_valve_onoff(branch_id, 'CLOSED')
    log_event('REPRESS_BRANCH_CLOSE', f'Rama aislada en {get_branch_pressure(branch_id):.2f}bar')
    
    # 6. Despresurizar colector para próximo uso
    set_proportional_valve(0)  # Abrir proporcional → despresuriza
    log_event('REPRESS_COLECTOR_DEPRESS', 'Colector despresurizado')
    
    # 7. Verificar presión resultante en banda
    if is_pressure_in_band(Pe_set):
        log_event('REPRESS_OK', f'Represurización exitosa - P={get_branch_pressure(branch_id):.2f}bar')
        increment_episode_attempts(branch_id)
        return SUCCESS
    else:
        log_event('REPRESS_UNSTABLE', f'Presión no estable: {get_branch_pressure(branch_id):.2f}bar')
        increment_episode_attempts(branch_id)
        return FAIL
```

**Ventajas de la secuencia v2.0:**
- ✅ **Sin golpe de ariete:** Llenado simultáneo suave
- ✅ **Más rápida:** ~25s vs 40s (secuencia anterior)
- ✅ **Colector listo:** Despresurizado para próximo test
- ✅ **Dentro de banda:** Target +1% garantiza P < Pe+2%
- ✅ **Multi-rama:** Colector se despresuriza entre tests

---

## 8) Reglas de Aborto

### 8.1. Matriz de Condiciones

| Condición | Umbral | Duración | Alcance | Estado Final |
|-----------|--------|----------|---------|--------------|
| **OVP** | P > Pe + 5% | > 2 s | Rama → Global | SAFE |
| **Fuga persistente** | 3 intentos repr. | - | Rama | SUPV (continúa) |
| **Timeout rampa** | T > T_rampa_max | - | Rama | SAFE |
| **E-Stop** | Hardware | Inmediato | Global | SAFE |
| **Sensor crítico** | NaN, fuera rango | > 3 s | Rama/Global | SAFE o FAULT |
| **Operador ABORT** | Botón HMI | Inmediato | Rama o Global | SAFE |

### 8.2. Aborto de Rama vs Global

**Aborto de Rama (solo una rama):**
- Fuga persistente (max intentos)
- Timeout rampa
- Operador aborta ensayo específico

**Acción:**
- Rama → `status = 'FAIL'` o `'ABORTED'`
- Despresurizar solo esa rama
- Otra rama continúa si activa
- Sistema en SUPV

**Aborto Global (todo el sistema):**
- OVP en cualquier rama
- E-Stop
- Falla sensor crítico (bomba/colector)
- Operador aborta sistema

**Acción:**
- Todas ramas → `status = 'ABORTED'`
- Motor OFF, proporcional 0%, todas ON/OFF OPEN
- Sistema → SAFE
- Requiere ACK operador + POST para volver

### 8.3. Secuencia de Aborto Global

```python
def abort_global(reason):
    log_event('CRITICAL', f'GLOBAL_ABORT: {reason}')
    
    # Hardware inmediato
    set_motor('OFF')
    set_proportional_valve(0)
    set_valve_onoff('RAMA_A', 'OPEN')
    set_valve_onoff('RAMA_B', 'OPEN')
    
    # Actualizar tests
    for test in get_active_tests():
        test.status = 'ABORTED'
        test.abort_reason = reason
        test.completed_at = datetime.now()
        db.update(test)
    
    enter_SAFE_state()
    notify_hmi({'event': 'GLOBAL_ABORT', 'reason': reason})
```

---

## 9) Eventos y Acciones

### 9.1. Eventos Estándar (E)

| Código | Nivel | Descripción |
|--------|-------|-------------|
| `BOOT` | INFO | Sistema iniciando |
| `POST_START` | INFO | Iniciando POST |
| `POST_OK` | INFO | POST exitoso |
| `POST_FAIL` | ERROR | POST fallido (intento N) |
| `POST_WARNING` | WARN | Presión residual detectada |
| `BLACKOUT_DETECTED` | CRITICAL | Blackout confirmado |
| `RECOVERY_START` | WARN | Iniciando recuperación |
| `RECOVERY_ACCEPT` | INFO | Operador reanuda ensayo |
| `RECOVERY_REJECT` | INFO | Operador invalida ensayo |
| `RECOVERY_COMPLETE` | INFO | Recuperación exitosa |
| `TEST_START` | INFO | Ensayo iniciado |
| `TEST_COMPLETE` | INFO | Ensayo finalizado OK |
| `TEST_FAIL` | ERROR | Ensayo fallido |
| `TEST_ABORT` | WARN | Ensayo abortado |
| `REPRESS_ATTEMPT_N` | WARN | Intento represurización N (SIN LÍMITE) |
| `REPRESS_OK` | INFO | Represurización exitosa |
| `REPRESS_FAIL` | ERROR | Represurización fallida |
| `REPRESS_COLLECTOR_ADJUST` | INFO | Colector ajustado a presión objetivo |
| `REPRESS_COLLECTOR_FAIL` | ERROR | Colector no alcanzó presión objetivo |
| `REPRESS_BRANCH_OPEN` | INFO | Rama abierta para llenado |
| `REPRESS_BRANCH_CLOSE` | INFO | Rama cerrada tras llenado |
| `OVP_ALARM` | WARN | Sobrepresión detectada (solo alarma) |
| `CRITICAL_LEAK_20PCT` | CRITICAL | Fuga crítica ≥20% → ABORTAR |
| `LEAK_WARNING` | WARN | Fuga detectada por frecuencia |
| `LEAK_ALERT` | INFO | Advertencia temprana de fuga |
| `TIMEOUT_RAMPA` | ERROR | Timeout en rampa |
| `SAFE_MODE` | WARN | Sistema en modo seguro |
| `FAULT_MODE` | CRITICAL | Sistema en falla crítica |

### 9.2. Guardas (G)

| Guarda | Condición |
|--------|-----------|
| `G_P<umbral` | `P < 0.3 bar` |
| `G_P≈Pe` | `abs(P - Pe) < banda` |
| `G_ALL_DONE` | Todas ramas en ENDSTATE |
| `G_CHECKLIST_OK` | Checklist completado |
| `G_POST_OK` | POST exitoso |
| `G_PREV_TESTS` | `len(tests WHERE status='RUNNING') > 0` |

### 9.3. Acciones (A)

| Acción | Descripción | Parámetros |
|--------|-------------|------------|
| `A_MOTOR(state)` | Conmutar motor | ON / OFF |
| `A_PROP(cmd)` | Comando proporcional | 4-20 mA o 0-100% |
| `A_ONOFF(branch, state)` | Válvula ON/OFF | RAMA_A/B, OPEN/CLOSED |
| `A_TIMER(branch, action)` | Control cronómetro | START/STOP/PAUSE/RESUME |
| `A_LOG(event, detail)` | Registro evento | Código + detalle |
| `A_DEPRES(state)` | Despresurización | OPEN/CLOSED |
| `A_NOTIFY_HMI(data)` | Notificar interfaz | JSON con evento |
| `A_DB_UPDATE(test)` | Actualizar SQLite | Objeto test |

---

## 10) Persistencia (SQLite)

### 10.1. Archivo y Modo

- **Archivo:** `/var/lib/banco_pruebas/banco_pruebas.db`
- **Modo:** WAL (Write-Ahead Logging) para robustez ante cortes
- **Backup:** CSV por ensayo + backup diario SQLite

### 10.2. Tablas Principales

Ver detalles completos en [`recovery_specification.md`](recovery_specification.md) § 2.

**`system_state`** (única fila):
- `last_shutdown_type`: 'CLEAN' / 'BLACKOUT'
- `last_shutdown_timestamp`
- `boot_count`
- `current_state`

**`tests`** (un registro por ensayo):
- `id` (UUID), `branch_id`, `type`, `status`
- `PN`, `alpha`, `Pe_set`, `band_pct`
- `t_target_sec`, `t_elapsed_sec`, `t_paused_sec`
- `repress_attempts_total`, `repress_attempts_episode`
- `blackout_flag`, `blackout_duration_sec`
- `operator`, `checklist_ok`, `checklist_type`
- Timestamps: `started_at`, `completed_at`, `last_update_at`

**`samples`** (time-series):
- `test_id`, `ts`
- `p_pump`, `p_branch`, `temp_c`
- `valve_branch_state`, `valve_prop_cmd`, `motor_state`
- `event` (inline)

**`events`** (auditoría):
- `test_id`, `ts`, `level`, `code`, `detail`, `operator`

### 10.3. Estrategia de Muestreo

| Tipo Ensayo | Frecuencia | Muestras Totales | Deadband |
|-------------|------------|------------------|----------|
| 6 min | 1 Hz | 360 | No |
| 1 h | 0.2 Hz (1/5s) | 720 | No |
| 1000 h | 0.017 Hz (1/60s) | 60,000 | ±0.5% |

---

## 11) Matriz de Transiciones

### Transiciones Críticas

| Desde | Hacia | Evento | Guarda | Acciones |
|-------|-------|--------|--------|----------|
| BOOT | POST | automático | - | `A_LOG('BOOT')` |
| POST | CHECK_PREV | - | `G_POST_OK` | `A_LOG('POST_OK')` |
| POST | POST_RETRY | - | Intento < 3 | Delay 2s, `A_LOG('POST_FAIL')` |
| POST | FAULT | - | Intento = 3 | `A_LOG('POST_FAULT')` |
| CHECK_PREV | STANDBY | - | No tests previos | - |
| CHECK_PREV | RECOVERY | - | `G_PREV_TESTS` | `A_LOG('BLACKOUT_DETECTED')` |
| RECOVERY | READY | Operador confirma | `G_CHECKLIST_OK` | `A_LOG('RECOVERY_ACCEPT')`, recovery_mode=True |
| RECOVERY | STANDBY | Operador rechaza | - | `A_LOG('RECOVERY_REJECT')`, status='INVALIDATED' |
| STANDBY | READY | - | `G_CHECKLIST_OK` + `G_P<umbral` | - |
| READY | PURGA | Cmd Iniciar | Purgado requerido | `A_MOTOR(ON)`, `A_PROP(baja)`, `A_TIMER(start)` |
| READY | COLECTOR | Cmd Iniciar | Purgado OK | `A_MOTOR(ON)`, `A_PROP(rampa)` |
| PURGA | COLECTOR | Timeout | Tiempo cumplido | `A_TIMER(stop)` |
| COLECTOR | SUPV | - | `G_P≈Pe_max` | `A_ONOFF(ramas, CLOSED)`, `A_TIMER(ramas, START)` |
| COLECTOR | SAFE | Timeout | T > T_rampa_max | `A_LOG('TIMEOUT_RAMPA')`, abort |
| SUPV | COLECTOR | - | Ajuste presión | `A_PROP(ajuste)` |
| SUPV | STANDBY | - | `G_ALL_DONE` | `A_MOTOR(OFF)`, despresurizar |
| SUPV | SAFE | OVP / E-Stop | - | `A_MOTOR(OFF)`, `A_PROP(0)`, `A_ONOFF(*, OPEN)` |
| SAFE | STANDBY | Operador ACK | `G_POST_OK` | `A_LOG('SAFE_EXIT')` |
| FAULT | STANDBY | Técnico ACK | `G_POST_OK` | `A_LOG('FAULT_RESOLVED')` |

### Transiciones por Rama (IMPLEMENTACIÓN REAL)

> **Basado en:** `src/main_simple.py` líneas 547-1376  
> **Estados reales implementados en el código**

| Desde | Hacia | Evento | Guardas | Acciones |
|-------|-------|--------|---------|----------|
| **starting** | **waiting_for_colector** | Solicitar colector | Parámetros válidos | Solicitar acceso ColectorResourceManager |
| **waiting_for_colector** | **pressurizing_ramp** | Colector disponible | Colector libre | Iniciar rampa 4→20mA |
| **waiting_for_colector** | **waiting_for_colector** | Colector ocupado | Cola FIFO | Mostrar posición en cola |
| **pressurizing_ramp** | **fine_tuning** | Presión alcanzada | P ≈ Pe_set | Iniciar control PID |
| **pressurizing_ramp** | **error** | Timeout rampa | T > T_rampa_max | Log timeout, abort |
| **fine_tuning** | **holding** | Presión estable | P en banda ±2% | Preparar ensayo |
| **fine_tuning** | **error** | Error ajuste | Control PID falla | Log error, abort |
| **holding** | **depressurizing_colector** | Listo para ensayo | Presión estable | Despresurizar colector |
| **depressurizing_colector** | **test_running** | Colector despresurizado | P_col < 2.0 bar | Iniciar cronómetro |
| **test_running** | **repressurizing** | Caída detectada | P < Pe-1.5% | Solicitar colector |
| **test_running** | **completing_phase1** | Ensayo completado | T >= T_objetivo | Iniciar finalización |
| **test_running** | **aborting_phase1** | Aborto solicitado | Botón ABORT | Iniciar aborto |
| **repressurizing** | **waiting_for_colector** | Solicitar colector | Colector ocupado | Entrar en cola |
| **repressurizing** | **depressurizing_final** | Represurización completa | P en banda | Despresurizar colector |
| **depressurizing_final** | **test_running** | Colector despresurizado | P_col < 2.0 bar | Continuar ensayo |
| **completing_phase1** | **completing_phase2** | Fase 1 OK | Presiones equilibradas | Abrir ON/OFF |
| **completing_phase2** | **completing_phase3** | Fase 2 OK | Presiones equilibradas | Despresurizar |
| **completing_phase3** | **completed_cleanup** | Fase 3 OK | P_col < 0.5 bar | Limpieza final |
| **completed_cleanup** | **starting** | Rama liberada | Recursos liberados | Status: COMPLETED |
| **aborting_phase1** | **aborting_phase2** | Fase 1 OK | Presiones equilibradas | Abrir ON/OFF |
| **aborting_phase2** | **aborting_phase3** | Fase 2 OK | Presiones equilibradas | Despresurizar |
| **aborting_phase3** | **aborted_cleanup** | Fase 3 OK | P_col < 0.5 bar | Limpieza final |
| **aborted_cleanup** | **starting** | Rama liberada | Recursos liberados | Status: ABORTED |
| **error** | **starting** | Limpieza manual | Intervención técnica | Reset sistema |

### Características Clave de la Implementación Real

#### **1. Gestión de Colector (ColectorResourceManager)**
- **Cola FIFO:** Múltiples ramas pueden solicitar acceso
- **No bloqueante:** Sistema continúa funcionando
- **Posición visible:** Operador ve posición en cola
- **Acceso exclusivo:** Solo una rama usa colector a la vez

#### **2. Represurización Automática**
- **Sin límite:** Represurización ilimitada durante ensayo
- **2 fases:** Colector + llenado simultáneo
- **Cronómetro activo:** Tiempo nunca se pausa
- **Detección automática:** Caída < -1.5% dispara represurización

#### **3. Finalización en 3 Fases**
- **Fase 1:** Presurizar colector hasta P_rama
- **Fase 2:** Equilibrar presiones (abrir ON/OFF)
- **Fase 3:** Despresurización final (P_col < 0.5 bar)

#### **4. Aborto en 3 Fases**
- **Misma secuencia** que finalización
- **Limpieza completa** del sistema
- **Recursos liberados** correctamente

#### **5. Estados de Error**
- **Timeout rampa:** T > T_rampa_max
- **Error ajuste:** Control PID falla
- **Falla hardware:** Sensor inválido
- **Requiere intervención** manual

---

## 12) Notas de Implementación

### Prioridades

1. **Seguridad:** Todas las transiciones a SAFE deben ser inmediatas (< 100 ms)
2. **Robustez:** SQLite WAL + sincronización tras cada escritura crítica
3. **Trazabilidad:** Log de TODOS los eventos con timestamp preciso
4. **UX:** HMI responsive (SSE), feedback visual claro de estados

### Parámetros Configurables

Ver archivo [`config.yaml`](recovery_specification.md#91-archivo-configyaml) en `recovery_specification.md`.

### Hardware Requerido

**Controlador:**
- **Raspberry Pi Zero 2 W** (512 MB RAM)
- **ADS1115** (ADC 16-bit I2C) para sensores de presión y temperatura
- **MCP4725** (DAC 12-bit I2C) para válvula proporcional 4-20 mA
- **GPIO** para motor y válvulas ON/OFF

**Sensores:**
- **3 Sensores de presión** 0-60 bar (señal 4-20 mA):
  - P_rama_a (canal ADC 0)
  - P_rama_b (canal ADC 1)
  - P_colector (canal ADC 2)
- **1 Sensor de temperatura** PT100 o termocupla (canal ADC 3)

**Actuadores:**
- **1 Motor/Bomba** hidráulica (relay SSR, GPIO)
- **1 Válvula proporcional** 4-20 mA, 0-60 bar (DAC MCP4725):
  - 4 mA (0%) → Abierta a tanque (despresuriza)
  - 20 mA (100%) → Cerrada (presión máxima)
  - **Bidireccional:** Controla presión subiendo Y bajando
- **2 Válvulas ON/OFF** solenoides (GPIO):
  - Tipo: NC (Normalmente Cerradas)
  - Pin=0 → CERRADA (rama aislada) ← Default seguro
  - Pin=1 → ABIERTA (rama conectada a colector)

**Configuración hidráulica:**
```
Tanque → Motor/Bomba → Colector (con proporcional a tanque)
                          ├─ ON/OFF A → Rama A
                          └─ ON/OFF B → Rama B
```

**Ventajas de esta configuración:**
- ✅ Blackout → Ramas aisladas (ON/OFF NC) → Ensayos se mantienen
- ✅ Colector drena a tanque (proporcional abierta por resorte)
- ✅ Sistema inherentemente seguro (fail-safe)

### Ciclos de Control

- **1 Hz:** Adquisición sensores, control por rama, watchdog, log
- **5-10 Hz:** Salida DAC con interpolación suave (rampa)
- **100 Hz:** (Futuro) Watchdog hardware si se implementa

### Lógica de Motor Inteligente

El motor se controla de forma inteligente para ahorrar energía en ensayos largos:

```python
def decide_motor_state(system_state, ramas):
    """Determina si el motor debe estar ON u OFF."""
    
    # Motor ON obligatorio en estos estados
    if system_state in ['COLECTOR', 'PURGA']:
        return 'ON'  # Presurizando activamente
    
    # Motor inteligente en SUPV
    elif system_state == 'SUPV':
        # Verificar estabilidad de ramas activas
        ramas_activas = [r for r in ramas if r.test_active]
        
        if not ramas_activas:
            return 'OFF'  # Sin ensayos activos
        
        # Verificar si todas están estables por mucho tiempo
        todas_estables = all(
            r.time_in_band() > 600  # 10 minutos
            for r in ramas_activas
        )
        
        if todas_estables:
            return 'OFF'  # Ahorrar energía (ramas aisladas mantienen presión)
        else:
            return 'ON'  # Mantener colector listo para represurizar
    
    # Motor OFF en estados de reposo
    else:  # STANDBY, SAFE, READY, BOOT, POST
        return 'OFF'
```

**Ventajas:**
- ✅ Ahorro energético en ensayos largos (1000h) cuando ramas estables
- ✅ Motor ON cuando se necesita (respuesta rápida a represurizaciones)
- ✅ Ramas aisladas mantienen presión (válvulas NC) aunque motor OFF

**Consideración:**
- Si motor OFF y rama necesita represurizar → Delay 2-3s arranque motor
- Para ensayos cortos (6min, 1h): motor siempre ON (ramas cambian frecuentemente)

### Arranque del Motor

**Secuencia de arranque (si motor está OFF):**
```python
def start_motor_if_needed():
    """Arranque del motor con delay medido."""
    if motor_state == 'OFF':
        t_start = time.time()
        
        # 1. Activar GPIO (contactor)
        gpio.set(PIN_MOTOR, HIGH)  # Cierra contactor
        
        # 2. Esperar arranque motor
        time.sleep(2.5)  # Delay típico: 2-3 segundos
        
        # 3. Verificar arranque (opcional: sensor corriente)
        motor_state = 'ON'
        
        # 4. Calcular delay real
        startup_delay = time.time() - t_start
        log_event('INFO', 'MOTOR_START', f'Arranque en {startup_delay:.2f}s')
        
        return startup_delay
    else:
        return 0  # Motor ya estaba ON
```

**Integración con represurización:**
```python
def repressurize_with_motor_management(branch_id, Pe_set):
    """Represurización gestionando arranque de motor."""
    
    # 1. Arrancar motor si está OFF
    motor_delay = start_motor_if_needed()
    
    # 2. Ejecutar secuencia de represurización
    repr_start = time.time()
    success = repressurize_branch(branch_id, Pe_set)
    repr_duration = time.time() - repr_start
    
    # 3. Log completo (incluye delay de motor)
    total_time = motor_delay + repr_duration
    log_event('REPRESS_OK', f'Total: {total_time:.1f}s (motor {motor_delay:.1f}s + repr {repr_duration:.1f}s)')
    
    return success
```

**Timeout ajustado:**
- Timeout represurización normal: 30s
- Si motor OFF: Timeout = 30s + 3s arranque = **33s**

---

## 13) Pendientes e Iteraciones Futuras

- [ ] Implementar control PID fino para presión (actualmente bang-bang con histéresis)
- [ ] Sensor de nivel de tanque (integrar en POST)
- [ ] Export PDF automático con gráficas
- [ ] API REST completa (actualmente solo SSE para HMI)
- [ ] Pruebas de estrés con 2 ramas en paralelo por tiempos prolongados
- [ ] Validación con hardware real (actualmente simulado)
- [ ] Integración con sistema SCADA externo (Modbus TCP)
- [ ] Certificación según norma IRAM-IAS U500-2325

---

**Documento elaborado por:** Equipo de Ingeniería  
**Última actualización:** 2024-10-17  
**Próxima revisión:** Post-integración hardware real
