## Troubleshooting

### Comunicación con hardware

| Síntoma | Posible causa | Acciones |
| --- | --- | --- |
| `SensorReadError` repetido en consola | Bus I2C desconectado o Arduino sin alimentación | 1) Revisar cableado SDA/SCL y reiniciar Arduino.<br>2) Ejecutar `i2cdetect -y 1` en la Raspberry para confirmar que la dirección esté disponible.<br>3) Reiniciar el servicio `banco_pruebas.service`. |
| `ValveWriteError` o contador de válvula > 3 | PWM no llega a la válvula proporcional o bus saturado | 1) Verificar 24 V y señal mA.<br>2) Si el control loop entró en `safe_mode_type='valve_write'`, espera 3 s y revisa `hardware_status['valve_errors']`.<br>3) Forzar `set_valve_proportional(4.0)` con el modo manual del HMI para confirmar respuesta. |
| LEDs de estado no cambian | GPIO no inicializado | 1) Asegurarse de que `RPi.GPIO` esté instalado y el script tenga permisos de root.<br>2) Revisar `PlantaHardwareManager._setup_gpio()` para ver si hubo warnings. |

### Safe mode

- **Cómo detectarlo**: en la HMI, `safe_mode_active = true` y `safe_mode_type` indica `sensor_read` o `valve_write`. También verás eventos en la base (`communication_error_safe_mode`).
- **Cómo resetear**:
  1. Solucionar la causa raíz (sensor/valve OK).
  2. Esperar a que `hardware_status` marque `sensors_ok=True` y `valve_ok=True`; el loop desactiva safe mode automáticamente y reinicia los ensayos en `waiting_for_colector`.
  3. Si persiste, reiniciar `python -m src.main_POO` y verificar que no haya ensayos trabados en cola.

### Estados atascados

| Caso | Observación | Resolución |
| --- | --- | --- |
| Ensayo queda en `waiting_for_colector` indefinidamente | Otro ensayo lo retuvo o `ColectorResourceManager.queue` tiene residuos | Revisar logs `[COLECTOR]`, abortar el ensayo en conflicto o usar `/api/test/abort`.<br>Si era un ensayo antiguo, eliminarlo desde Histórico (marcar `aborted`). |
| `SystemStateMachine` sigue en `boot` | POST de hardware falló | Revisar consola para ver error; normalmente sensores devolvieron NaN. Solucionar hardware y reiniciar. |
| Históricos vacíos | `_storage_manager` no conectado a la HMI | Confirmar que `set_storage_manager(storage_manager)` se ejecutó (log `✓ HMI conectada al sistema de persistencia`). Si estás en demo sin storage, el módulo usa datos mock. |

### Persistencia

- Comprobar que se generen bases en `data/YYYY/MM/DD/test_id.db`.
- Si falta un ensayo, correr `python -m src.persistence.database_schema` en modo check (ver doc en `docs/reference/ACTUALIZACION_DATOS_CENTRALIZADA.md`).
- Para limpiar ensayos “running” huérfanos:
  ```python
  from src.persistence.dual_storage import DualStorageManager
  DualStorageManager().cleanup_stale_running_tests(max_age_days=3)
  ```

### HMI / API

- **`Failed to fetch` en el navegador**: servidor FastAPI no está corriendo; revisa que `uvicorn` esté escuchando en `0.0.0.0:8000`.
- **Latencia en SSE**: el `pressure_stream` envía datos cada `DISPLAY_FREQUENCY[test_type]`; comprueba que `_hardware_data_queue` no esté bloqueada y que el control loop corra a `CONTROL_FREQUENCY_HZ`.
- **Comandos que no llegan**: la cola `command_queue` tiene `maxsize=10`; si se llena, el HMI imprime `⚠️ Cola de comandos llena`. Vacía abortando o esperando a que se procesen.

### Herramientas

- `python -m tests.test_auto_recovery` para validar recuperación post-blackout.
- `python -m tests.test_plot_sensor_data` para inspeccionar datos almacenados.
- `rpi_setup/check_system.py` verifica dependencias de la Raspberry.

Mantén estos pasos cerca de la consola cuando operes el banco. Para detalles muy específicos (pines, ramp controller, sincronización de cronómetro), consultar `docs/reference/`.


