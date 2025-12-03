# 🚀 Guía de inicio rápido

## 1. Prerrequisitos

- Python 3.10+ con `pip`.
- En Raspberry: `smbus2`, `RPi.GPIO`, acceso a bus I2C habilitado (`raspi-config`).
- Hardware conectado (Arduino + sensores) o ambiente de pruebas con los mocks que tengas configurados.

Instala dependencias:

```bash
pip install -r requirements.txt
```

## 2. Arrancar el sistema

```bash
python -m src.main_POO
```

Lo que verás en consola:

1. Inicialización de `DualStorageManager`, `DataManager`, `BlackoutDetector` y `AutoRecovery`.
2. Carga de hardware (`PlantaHardwareManager`), indicando si está disponible.
3. Creación de `SystemStateMachine`.
4. Lanzamiento del loop de control y mensaje `✓ Sistema listo`.

## 3. Abrir la HMI

- Navegador → `http://localhost:8000`.
- Pestañas principales:
  - **Sistema**: sensores compartidos, estado del colector y modo seguro.
  - **Ensayos activos**: tarjetas con cada `TestStateMachine`.
  - **Histórico**: búsqueda, estadísticas, exportaciones.

## 4. Crear un ensayo

1. Click “Nuevo Test”.
2. Completar campos obligatorios:
   - Rama, operario, tipo (`6m`, `1h`, `1000h`, `custom`), PN y Pe.
   - El modo debe ser `automático` salvo que tengas hardware manual/mocks.
3. Al confirmar, la HMI enviará `START_TEST` y la tarjeta aparecerá en el dashboard.
4. Supervisa indicadores: presión colector/ramas, motor, válvula proporcional, `safe_mode_active`.

## 5. Finalizar o abortar

- Al cumplir la duración planificada, el ensayo pasa a `completing` y luego `*_cleanup`. Los datos se guardan en `data/YYYY/MM/DD/test_id.db`.
- Para abortar, usa el botón “Abortar” o `POST /api/test/abort`; el sistema despresuriza seguro y marca el ensayo como `aborted`.
- Revisa resultados en “Histórico”, agrega notas y exporta CSV/XLSX si es necesario.

## 6. Checks rápidos

- `safe_mode_active=true`: revisar `docs/troubleshooting.md`.
- Sin datos en Histórico: confirmar que `set_storage_manager` esté conectado (log `✓ HMI conectada al sistema de persistencia`).
- Ensayos “en espera” permanentes: verificar cola del colector (`System` tab muestra `current_owner`).

## 7. Dónde seguir

- `architecture.md`: detalles del flujo completo.
- `operations.md`: procedimientos diarios, roles y recovery.
- `troubleshooting.md`: tabla de síntomas y acciones.
- `reference/`: documentación específica (pines, ramp controller, sincronización de cronómetro, etc.).

¡Listo! con estos pasos tienes el banco funcionando con la versión actual de la plataforma.



