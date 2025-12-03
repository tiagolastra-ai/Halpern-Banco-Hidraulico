# 🔧 Banco de Pruebas Hidráulicas

Plataforma integral que orquesta el bucle de control, la lógica de seguridad y la HMI web para los ensayos hidráulicos de Halpern.

## 📌 Resumen Ejecutivo

- **Entrada principal:** `python -m src.main_POO`
- **Loop de control:** basado en `SystemStateMachine` y `TestStateMachine`
- **HMI web:** servida con FastAPI + SSE desde `src/hmi/app.py`
- **Persistencia dual:** `DualStorageManager` registra datos en SQLite local y en la Raspberry Pi
- **Recuperación ante blackout:** `BlackoutDetector` + `AutoRecovery` restauran ensayos interrumpidos
- **Simulación integrada:** mock hardware para desarrollo (`simulation`) y drivers reales para planta

## 🚀 Inicio Rápido

1. **Preparar entorno**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate  # Windows
   pip install -r requirements.txt
   ```
2. **Iniciar el loop de control**
   ```bash
   python -m src.main_POO
   ```
3. **Abrir la HMI** en `http://localhost:8000`

El archivo `requirements.txt` incluye dependencias adicionales para la Raspberry Pi (GPIO/I2C, pdfkit, etc.).

## 🎛️ Modos de Ejecución del Hardware

- `simulation` (por defecto): usa `create_mock_hardware(start_simulator=True)`
- `automatico` / `test`: usa `PlantaHardwareManager` si está disponible
- `manual` u otros: reutiliza la misma fábrica (`create_hardware_manager`) con fallback a mock si el hardware real no está presente

Los modos se envían desde la HMI dentro de los comandos `START_TEST` y determinan qué instancia del hardware controla cada ensayo (`hardware_instances` cacheadas por modo).

## 🧠 Arquitectura del sistema

**Máquinas de estados y recursos**

- `SystemStateMachine` (`src/poo/system_state_machine.py`): orquesta el estado global (INIT → BOOT → CHECK_PREV → RECOVERY → STANDBY/OPERATING/FAULT), protege el hardware en arranques y tras apagones.
- `TestStateMachine` (`src/poo/test_state_machine.py`): encapsula el ciclo de vida de cada ensayo (rampa, mantenimiento, represurizaciones, abortos y finalización).
- `ColectorResourceManager` (`src/poo/colector_manager.py`): asegura acceso exclusivo al colector para el ensayo que lo está controlando.
- `SharedSystemState` (`src/poo/shared_system_state.py`): realiza una única lectura de sensores por iteración y la comparte con todas las máquinas de ensayo y la HMI.

**Control y temporización**

- `create_ramp_controller` (`src/controllers/ramp_controller.py`): gobierna rampas con fine tuning.
- `TestTimer` (`src/controllers/test_timer.py`): cronómetro de ensayos con soporte de timestamps absolutos.

**Persistencia y recuperación**

- `DualStorageManager` (`src/persistence/dual_storage.py`): escribe en SQLite local y en la ruta de producción (`/var/lib/banco_pruebas/`).
- `DataManager` (`src/persistence/data_manager.py`): aplica deadband + watchdog para optimizar almacenamiento.
- `BlackoutDetector` y `AutoRecovery` (`src/recovery/`): detectan cortes de energía y ejecutan recuperación automática antes de aceptar nuevos ensayos.

**HMI / API**

- `src/hmi/app.py`: FastAPI + SSE que expone endpoints `/api/test/*`, `/stream/pressure`, históricos y recursos estáticos.
- `src/hmi/templates/dashboard.html` y `static/js/dashboard.js`: interfaz principal con pestañas (tiempo real, históricos, comparaciones, calendario).

## 🔄 Flujo de Threads

- **Thread de control** (`simple_control_loop_poo`): itera a `CONTROL_FREQUENCY_HZ` leyendo sensores, actualizando máquinas y publicando payloads a la HMI.
- **Thread de HMI**: `uvicorn` aloja FastAPI/SSE.
- **Persistencia**: `DualStorageManager` y `DataManager` vacían buffers en segundo plano, con limpieza de ensayos “running” tras recovery.

## 🧾 Formato de IDs de Ensayo

`TestStateMachine` mantiene el formato semántico `T-YYYYMMDD-HHMMSS-TIPO-OPERADOR` con su incremento automático (`-2`, `-3`, …) cuando se generan múltiples ensayos con la misma marca temporal y operario.

## 🗃️ Estructura del Repositorio

```
project/
├── docs/                      # Documentación funcional y técnica
├── src/
│   ├── config.py              # Parámetros globales (frecuencias, tolerancias, BD)
│   ├── controllers/           # Controladores de rampa, temporizador, etc.
│   ├── hardware/              # Drivers mock y planta (Arduino)
│   ├── hmi/                   # FastAPI + HMI web
│   ├── models/                # Modelos Pydantic/dataclasses para tests y sensores
│   ├── persistence/           # DualStorage, DataManager, esquema SQLite
│   ├── poo/                   # Máquinas de estados, recursos compartidos
│   ├── recovery/              # BlackoutDetector, AutoRecovery
│   ├── utils/                 # Helpers comunes
│   ├── main_POO.py            # Entrada principal
├── requirements.txt
├── requirements.txt
└── README.md
```

## 📚 Documentación

Toda la documentación vive bajo `docs/`:

- `docs/README.md`: índice general.
- `docs/quick_start.md`: checklist operativo rápido (instalación → HMI).
- `docs/architecture.md`: descripción completa del sistema.
- `docs/operations.md`: procedimientos diarios y roles.
- `docs/troubleshooting.md`: guía de soporte y resolución de fallas.
- `docs/api_reference.md` y `docs/historicos_features.md`: detalles de la API FastAPI y del módulo de históricos.
- `docs/reference/`: material complementario (pines, ramp controller, sincronización de cronómetro, GUIA Raspberry, changelog, etc.).
- `docs/archive/`: documentación histórica que se mantiene solo a modo de respaldo.

## 🧪 Recomendaciones de Prueba

- Ejecutar en modo `simulation` para validar la HMI y la lógica de recuperación sin hardware físico.
- Revisar los logs en consola: se detallan transiciones de estado, creación/cleanup de tests y eventos de recovery.
- Verificar el llenado de SQLite local (`data/`) y la carpeta de logs generada por `DualStorageManager`.

## 🛣️ Roadmap

- Integración con PLC real y mapeo de IO definitivo.
- Persistencia primaria en base de datos dedicada (PostgreSQL o SQLite WAL en Raspberry Pi).
- Autenticación y perfiles de usuario en la HMI.
- Automatización de reportes (PDF/email) y alertas configurables.
- Documentación OpenAPI completa y tests automatizados.

---

**Versión del README:** Noviembre 2025  
**Estado del proyecto:** Operativo