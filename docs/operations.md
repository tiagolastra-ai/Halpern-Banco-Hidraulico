## Operación diaria

### Iniciar el sistema

1. **Preparar entorno**
   - Instalar dependencias: `pip install -r requirements.txt`.
   - Exportar variables necesarias (por ejemplo `PYTHONPATH=.` si ejecutas fuera de la raíz).
2. **Conectar hardware**
   - Raspberry con Arduino encendido, sensores presurizados y buses I2C/GPIO accesibles.
   - Verificar que `smbus2` y `RPi.GPIO` estén instalados (o ejecutas en modo desarrollo con hardware simulado sólo si lo agregas manualmente).
3. **Ejecutar control loop**
   ```bash
   python -m src.main_POO
   ```
   - El log mostrará: inicialización de persistencia (`DualStorageManager`, `DataManager`), hardware real y `SystemStateMachine`.
   - Esperar el mensaje `✓ Sistema listo`.
4. **Abrir HMI**
   - Navegador → `http://localhost:8000`.
   - Tab “Sistema” refleja sensores compartidos y estado global; las otras pestañas aparecen al crear ensayos.

### Crear y monitorear un ensayo

1. Desde la HMI, click “Nuevo Test”.
2. Completar formulario:
   - Operario, rama (`Rama A/B`), tipo (`6m`, `1h`, `1000h`, `custom`), setpoint (Pe) y PN.
   - Opciones adicionales (diseñación, lote) se guardan junto al ensayo.
3. Al confirmar:
   - HMI envía `START_TEST` por la cola → `TestStateMachine` se crea y queda en `waiting_for_colector`.
   - `SystemStateMachine` valida que el colector esté libre y fuera de modo seguro.
4. Monitorear:
   - El dashboard muestra presión colector/ramas, temperatura, motor, válvula proporcional y los campos `safe_mode_active`, `hardware_status`.
   - Cada ensayo tiene su tarjeta con estado interno, presión actual, duración del cronómetro y propósito actual (`wait_purpose`).

### Abortos y finalización

- **Abortar**: botón “Abortar” en la tarjeta o `POST /api/test/abort`. El `TestStateMachine` solicita colector, despresuriza, guarda datos y pasa a `aborted_cleanup`.
- **Finalización automática**:
  - `TestTimer` define cuándo pasar a `completing` (según duración planificada).
  - Los datos finales se guardan en SQLite e índices; la HMI recibe la última actualización antes de que se elimine la instancia en memoria.
- **Revisión posterior**:
  - Pestaña “Histórico” consulta `DualStorageManager.search_tests()` y reconstruye gráficos reales (`_get_real_pressure_data`).
  - Puedes exportar CSV (`/api/historicos/test/{id}/export`) o XLSX.

### Procedimientos adicionales

- **Safe mode**
  - El control loop apaga motor, abre válvula proporcional mediante rampa, cierra válvulas de rama si estaba en `equilibrating` y guarda evento `communication_error_safe_mode`.
  - Cuando `hardware_status` vuelve con `sensors_ok` y `valve_ok`, se reinician los ensayos pendientes usando `_transition_to_waiting_for_colector`.

- **Blackout recovery**
  - En arranque, `SystemStateMachine.check_prev` detecta ensayos “running” en disco.
  - `AutoRecovery` rehidrata uno por rama, restablece timers y transiciona a `operating`.
  - Ensayos más antiguos quedan marcados como `aborted` por `cleanup_stale_running_tests`.

### Roles sugeridos

- **Operario**
  - Ejecuta `python -m src.main_POO`, inicia ensayos, monitorea y toma acciones sobre alarms.
  - Ingresa notas en Histórico.
- **Supervisor**
  - Revisa estadísticas, exports y KPIs (`historicos_features.md`).
  - Gestiona checklist previo a cada ensayo.
- **Administrador**
  - Mantiene scripts de despliegue (`rpi_setup/`), configura el servicio de systemd y monitorea logs y backups.

Documentos complementarios:
- `quick_start.md`: checklist resumido.
- `docs/reference/README_RASPBERRY_PI.md` / `GUIA_TRANSFERENCIA_RASPBERRY.md`: pasos específicos para la Raspberry.
- `historicos_features.md`: detalles de filtros y exportaciones.


