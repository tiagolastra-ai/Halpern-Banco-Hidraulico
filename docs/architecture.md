## Arquitectura del sistema

### Visión general

El código productivo vive en `src/main_POO.py` y levanta tres bloques principales:

1. **Loop de control** (`simple_control_loop_poo`)
   - Instancia `create_ramp_controller`, `ColectorResourceManager`, `SharedSystemState` y un `TestStateMachine` por ensayo.
   - Ejecuta `SystemStateMachine.update()` en cada iteración para conocer si el sistema puede aceptar nuevos ensayos.
   - Sincroniza hardware real vía `PlantaHardwareManager`, aplica `safe mode` ante fallos I2C y publica snapshots a la HMI con colas `queue.Queue`.
2. **Persistencia dual**
   - `DualStorageManager` escribe la info de cada ensayo en SQLite (`data/YYYY/MM/DD/test_id.db`) y mantiene índices JSON diarios/mensuales/anuales.
   - `DataManager` decide cuándo almacenar muestras (deadband absoluto/relativo + watchdog), expone helpers para blackout recovery y deadband config.
3. **HMI FastAPI**
   - `src/hmi/app.py` consume datos del control loop a través de `set_hardware_data_queue`, expone `/api/test/start`, `/api/test/abort`, `/api/history/*` y el stream SSE `/stream/pressure`.
   - El `dashboard.js` se alimenta de ese SSE y muestra estado del sistema, ensayos y sensores en tiempo real.

### Máquinas de estados

- `SystemStateMachine`
  - Estados: `init → boot → check_prev → recovery → standby → operating → fault`.
  - Aplica modo seguro (motor OFF, válvulas abiertas) mientras verifica hardware y posibles ensayos “running” en disco.
  - Recorre `DualStorageManager.get_running_tests()` para decidir si debe ejecutar `AutoRecovery`.
  - Solo permite nuevos ensayos cuando `state in {standby, operating}` y `hardware_safe_mode=False`.

- `TestStateMachine`
  - Contextos: `initial`, `repressurizing`, `completing`, `aborting`.
  - Estados clave: `starting`, `waiting_for_colector`, `pressurizing_colector`, `fine_tuning`, `holding`, `test_running`, `depressurizing_colector`, `completed_cleanup`, `aborted_cleanup`.
  - Cada instancia coordina hardware válido para su modo (`automatico` / `manual`), solicita acceso a colector por medio de `ColectorResourceManager` y usa `DataManager` + `DualStorageManager` para guardar datos/cruces de eventos.

### Componentes de hardware

- `PlantaHardwareManager`
  - Maneja bus I2C (`smbus2`) y GPIO (`RPi.GPIO`) para motor, válvulas y luces de estado.
  - Expone snapshots `PlantaSensors`/`PlantaActuators` que se consumen una sola vez por iteración (`SharedSystemState.update_from_hardware`).
  - Incrementa contadores `_sensor_errors` / `_valve_errors`; el control loop activa `safe mode` si se alcanza `COMMUNICATION_ERROR_TIMEOUT_S`.

- `ColectorResourceManager`
  - Cola FIFO en memoria. Garante acceso exclusivo al colector (motor + válvula proporcional) para evitar colisiones entre ensayos simultáneos.
  - `request_colector(test_id, purpose)` devuelve `True` si puede usarlo; `release_colector` pasa el turno al siguiente test en cola.

- `SharedSystemState`
  - Única lectura de sensores y actuadores por iteración; los `TestStateMachine` leen su presión/temperatura desde aquí para mantener consistencia.
  - En caso de fallo marca valores `None` y conserva último snapshot válido.

### Flujo HMI ↔ loop

1. La HMI crea un ensayo con `POST /api/test/start`. Se valida la rama, se genera `test_id` y se envía comando `START_TEST` a la cola `command_queue`.
2. El control loop crea `TestStateMachine`, guarda el ensayo en base y comienza a enviar actualizaciones al `data_queue`.
3. `pressure_stream()` consume `data_queue`, mezcla la info con `_tests` en memoria y publica SSE a todos los clientes.
4. Cuando el ensayo termina (`*_cleanup`), el loop guarda los datos finales y elimina la instancia después de notificar a la HMI.

### Persistencia y recuperación

- Cada ensayo tiene su propio `.db`. `DualStorageManager.save_test` actualiza tanto SQLite como los índices JSON.
- `BlackoutDetector` + `AutoRecovery` leen los últimos ensayos “running” (uno por rama), reconstruyen `TestStateMachine`, restablecen timers y determinan si continuar/represurizar/abortar.
- `SystemStateMachine` ejecuta `cleanup_stale_running_tests` para marcar como `aborted` cualquier ensayo más antiguo que los restaurados.

Consulta `reference/` para detalles finos (pines, ramp controller, sincronización de cronómetro, etc.). Este documento cubre la visión general que se mantiene al día con el código actual.


