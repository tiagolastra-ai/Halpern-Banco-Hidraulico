# 📋 Registro de Cambios

Todos los cambios notables de este proyecto serán documentados en este archivo.

## [2.2.0] - 2025-10-21

### 🎯 Sistema de Cola del Colector (Multi-Test)

Esta versión implementa un sistema de cola FIFO que permite múltiples tests simultáneos sin conflictos en el control del colector.

---

### ✨ Nuevas Funcionalidades

#### Gestor de Cola del Colector
- ✅ **Cola FIFO implementada**: Tests esperan su turno para usar el colector
- ✅ **Acceso exclusivo garantizado**: Solo un test controla la válvula proporcional a la vez
- ✅ **Nuevo estado `waiting_for_colector`**: Tests esperan ordenadamente sin interferir
- ✅ **Logs detallados de cola**: 
  - Posición en cola visible
  - Test dueño actual del colector
  - Tiempo de espera registrado
  - Notificaciones de acceso otorgado

#### Control Multi-Test
- ✅ **Tests simultáneos soportados**: N tests pueden estar activos sin conflictos
- ✅ **Presurización secuencial**: Orden de llegada (FIFO) respetado
- ✅ **Represurización encolada**: Si un test necesita represurizar mientras otro presuriza, espera su turno
- ✅ **Liberación automática**: Colector liberado al completar presurización o represurización
- ✅ **Despresurización del colector**: Preparación automática para próximo test en cola

#### Clase `ColectorResourceManager`
- ✅ **`request_colector(test_id, purpose)`**: Solicita acceso (retorna True si otorgado, False si debe esperar)
- ✅ **`release_colector(test_id)`**: Libera recurso y asigna al siguiente en cola
- ✅ **`is_available_for(test_id)`**: Verifica si test tiene acceso actual
- ✅ **`get_queue_position(test_id)`**: Retorna posición en cola (0 si no está)
- ✅ **`remove_from_queue(test_id)`**: Remueve test de cola (útil para abortos)

### 🔧 Mejoras Técnicas

#### Arquitectura
- Refactorización de `control_test_hardware()` para aceptar `ColectorResourceManager`
- Estados extendidos con lógica de espera:
  ```
  starting → waiting_for_colector → pressurizing_ramp
  test_running → waiting_for_colector → repressurizing
  ```
- Verificación de acceso al colector en estados `pressurizing_ramp` y `repressurizing`
- Liberación de colector en estados `depressurizing_colector` y fin de `repressurizing`
- Despresurización del colector al liberar (preparar para próximo test)

#### Seguridad y Robustez
- Sin deadlocks: Liberación garantizada al completar operaciones
- Sin race conditions: Acceso exclusivo gestionado centralmente
- Recuperación automática: Si test pierde acceso, vuelve a cola
- Logs informativos: Trazabilidad completa del flujo de cola

#### Performance
- Overhead mínimo: < 1ms por verificación
- Memoria eficiente: Solo lista de test_ids en cola
- Escalabilidad: Soporta N tests sin degradación

### 📊 Comportamiento

#### Ejemplo: 2 Tests Simultáneos
```
t=0s:   Test A inicia → Obtiene colector → Presuriza a 50bar
t=5s:   Test B inicia → Colector ocupado → Espera en cola (pos 1)
t=100s: Test A completa → Libera colector → Despresuriza
        Test B obtiene acceso (desde cola) → Presuriza a 30bar
t=200s: Test B completa → Libera colector
```

#### Logs de Cola
```
[COLECTOR] ✓ Acceso otorgado a test_A (pressurizing)
[COLECTOR] ⏳ test_B en espera (posición 1 en cola, dueño actual: test_A)
[WAIT] test_B: Esperando colector (10s, posición 1)
[COLECTOR] ✓ Liberado por test_A
[COLECTOR] → Acceso otorgado a test_B (desde cola)
[TEST] test_B: Acceso al colector obtenido después de 95.2s
```

### 🐛 Problemas Resueltos

#### ❌ Antes (Sin Cola)
- Tests simultáneos sobrescribían comandos de válvula
- Presurización errática e impredecible
- Tiempos de presurización caóticos
- Debugging muy difícil

#### ✅ Ahora (Con Cola)
- Acceso exclusivo garantizado
- Presurización predecible y precisa
- Tiempo de presurización constante (~90s por test)
- Logs claros y trazables

### 📝 Documentación Nueva

- **`COLECTOR_QUEUE.md`**: Documentación completa del sistema de cola
  - Arquitectura y diseño
  - Implementación detallada
  - Ejemplos de flujo
  - Casos de uso
  - Troubleshooting

### 🔄 Compatibilidad

- ✅ Compatible con control no bloqueante (v2.1.0)
- ✅ Compatible con represurización en 2 fases
- ✅ Compatible con HMI existente
- ✅ Compatible con hardware mock

---

## [2.1.0] - 2025-10-21

### 🎯 Control No Bloqueante en Tiempo Real

Esta versión mejora significativamente el control en tiempo real del sistema hidráulico.

---

### ✨ Nuevas Funcionalidades

#### Control No Bloqueante
- ✅ **Rampa de presión no bloqueante**: El loop principal ahora actualiza la válvula paso a paso (cada 1s) en lugar de bloquear durante 90 segundos
- ✅ **Visualización en tiempo real**: La HMI muestra actualizaciones continuas de:
  - Corriente de válvula proporcional (mA)
  - Porcentaje de apertura (%)
  - Presión del colector (bar)
  - Presión de la rama elegida (bar)
  - Temperatura del fluido (°C)
- ✅ **Gráfica animada**: La curva de presurización se dibuja suavemente en tiempo real

#### Ajuste Fino y Estabilización
- ✅ **Ajuste fino cada 3s**: Control preciso sin bloquear el loop
- ✅ **Verificación de estabilidad**: 3 segundos en banda antes de completar
- ✅ **Represurización en 2 fases no bloqueante**: Ecualización segura sin golpe de presión
  - Fase 1: Presurizar solo colector hasta igualar rama (90s)
  - Fase 2: Abrir rama y presurizar ambos juntos (30s)

### 🔧 Mejoras Técnicas

#### Arquitectura
- Refactorización completa de `control_test_hardware()` a control no bloqueante
- Máquina de estados clara: `starting → pressurizing_ramp → fine_tuning → holding → test_running`
- Manejo de estado basado en tiempo transcurrido sin bloqueos
- Eliminación de lógica innecesaria (válvula ya está abierta en reposo)

#### Performance
- Loop principal mantiene frecuencia estable de 1 Hz
- HMI recibe actualizaciones cada segundo sin interrupciones
- Procesamiento de comandos sin latencia
- Ahorro de tiempo: inicio de presurización inmediato

#### Logs
- Logs detallados de cada fase del proceso
- Información de corriente, porcentaje y presión en cada estado
- Tiempo transcurrido visible en cada log

### 📊 Comportamiento del Sistema

#### Flujo Temporal Completo
```
[0s]      starting          → Motor ON, Rama ABIERTA (válvula ya en 4mA)
[0-90s]   pressurizing_ramp → Válvula: 4mA → 20mA (presurización)
[90-95s]  fine_tuning       → Ajustes finos cada 3s
[95-98s]  holding           → Verificación estabilidad 3s
[98-110s] depressurizing    → Aislar rama, despresurizar colector
[110s+]   test_running      → Test en curso, monitoreo continuo
```

### 🐛 Correcciones

- ✅ **Válvula bloqueante**: Solucionado el bloqueo de 90s del `RampController.pressurize()`
- ✅ **HMI sin actualizar**: Ahora la HMI recibe datos en tiempo real durante toda la presurización
- ✅ **Lógica innecesaria eliminada**: Se removió estado de "apertura gradual" ya que la válvula está abierta por defecto en reposo (fail-safe)

### 📝 Archivos Modificados

- `src/main_simple.py`:
  - Función `control_test_hardware()` completamente refactorizada
  - Estados `'pressurizing_ramp'`, `'fine_tuning'`, `'holding'` no bloqueantes
  - Estado `'repressurizing'` también no bloqueante
  - Eliminación de lógica innecesaria de apertura gradual

### 🚀 Impacto en Operación

- **Mejor UX**: Los operadores ven el progreso en tiempo real
- **Inicio más rápido**: Presurización comienza inmediatamente (sin esperas innecesarias)
- **Debugging más fácil**: Logs detallados de cada fase
- **Sistema más robusto**: Control distribuido sin bloqueos
- **Lógica más simple**: Código más claro y mantenible

---

## [2.0.0] - 2025-10-14

### 🎉 VERSIÓN MAYOR - Rediseño Completo del Módulo de Históricos

Esta versión incluye una actualización masiva del sistema de históricos con más de 20 nuevas funcionalidades.

---

### ✨ Nuevas Funcionalidades

#### Sistema de Pestañas
- ✅ **Pestaña Búsqueda**: Interfaz completa de búsqueda y filtrado
- ✅ **Pestaña Estadísticas**: Dashboard de análisis con KPIs y gráficos
- ✅ **Pestaña Comparación**: Comparar múltiples ensayos lado a lado
- ✅ **Pestaña Calendario**: Vista mensual con navegación temporal

#### Filtros Avanzados
- ✅ **Filtros rápidos**: Hoy, Última semana, Último mes, Solo fallos, Solo exitosos
- ✅ **Filtros detallados**: ID, Fechas, Operario, Tipo, Estado, Presiones
- ✅ **Filtrado en tiempo real**: Con debouncing para mejor performance
- ✅ **Chips de filtros activos**: Visualización y eliminación rápida
- ✅ **Autocompletado**: Campo de operario con datalist

#### Visualización de Datos
- ✅ **Vista de tarjetas**: Diseño visual con toda la información
- ✅ **Vista de tabla**: Compacta y ordenable por columnas
- ✅ **Toggle entre vistas**: Cambio rápido con un click
- ✅ **Paginación**: 20 resultados por página con navegación
- ✅ **Contador de resultados**: "Mostrando X de Y resultados"

#### Selección Múltiple
- ✅ **Checkboxes**: En tarjetas y tabla
- ✅ **Seleccionar/Deseleccionar todos**: Página actual
- ✅ **Barra de acciones**: Aparece al seleccionar ensayos
- ✅ **Contador de seleccionados**: Feedback visual

#### Vista Detallada
- ✅ **Modal expandible**: Click en cualquier ensayo
- ✅ **Información completa**: Todos los parámetros del ensayo
- ✅ **Gráfico reconstruido**: Presión vs tiempo con uPlot
- ✅ **Notas editables**: Campo de texto persistente
- ✅ **Botón guardar**: Persiste notas en backend

#### Exportación
- ✅ **Exportar a CSV**: Con encoding UTF-8 BOM
- ✅ **Exportar a PDF**: Usando jsPDF
- ✅ **Exportar seleccionados**: Solo ensayos marcados
- ✅ **Nombres automáticos**: Con fecha en el filename

#### Estadísticas
- ✅ **KPIs generales**: Total, tasa éxito, presiones, duraciones
- ✅ **Gráfico de tendencias**: Presión promedio temporal
- ✅ **Selector de período**: 7, 30 o 90 días
- ✅ **Distribución de resultados**: OK/Fail/Abortado con porcentajes

#### Comparación
- ✅ **Comparar múltiples ensayos**: 2 o más
- ✅ **Vista lado a lado**: Grid responsive
- ✅ **Todos los parámetros**: Comparación completa

#### Calendario
- ✅ **Vista mensual**: Calendario completo
- ✅ **Indicadores visuales**: Días con ensayos en azul
- ✅ **Contador de ensayos**: Por día
- ✅ **Navegación temporal**: Anterior/Hoy/Siguiente
- ✅ **Detalle por día**: Click muestra ensayos

#### UX/UI
- ✅ **Modo oscuro/claro**: Toggle con icono 🌙/☀️
- ✅ **Diseño moderno**: Bordes redondeados, sombras suaves
- ✅ **Responsive**: Adaptable a tablets y móviles
- ✅ **Animaciones**: Transiciones suaves
- ✅ **Loading states**: Spinner durante carga
- ✅ **Empty states**: Mensajes cuando no hay datos
- ✅ **Hover effects**: Feedback visual
- ✅ **Color coding**: Estados con colores (verde/rojo/amarillo)

---

### 🔧 Backend - Nuevos Endpoints

#### API de Históricos
- ✅ `GET /api/history/tests` - Obtener todos los ensayos
- ✅ `GET /api/history/test/{id}` - Obtener ensayo específico
- ✅ `POST /api/history/notes` - Guardar notas de ensayo
- ✅ `GET /api/history/stats` - Obtener estadísticas generales
- ✅ `GET /api/history/operators` - Obtener lista de operarios
- ✅ `POST /api/history/regenerate` - Regenerar datos (desarrollo)

#### Generación de Datos
- ✅ **Función generadora**: `_generate_mock_historical_data()`
- ✅ **100 ensayos de demo**: Con datos realistas
- ✅ **Datos de presión**: Serie temporal para gráficos
- ✅ **Distribución realista**: 75% OK, 15% Fail, 10% Abortado

---

### 📊 Mejoras Técnicas

#### Performance
- ✅ **Debouncing**: Filtros con 300ms delay
- ✅ **Paginación**: Solo renderiza 20 items a la vez
- ✅ **uPlot**: Librería de gráficos de alta performance
- ✅ **Lazy loading**: Gráficos solo cuando se necesitan

#### Código
- ✅ **Modular**: Funciones separadas por responsabilidad
- ✅ **Comentarios**: Secciones claramente marcadas
- ✅ **Consistente**: Estilo uniforme
- ✅ **Sin dependencias pesadas**: Solo uPlot y jsPDF

#### Datos
- ✅ **Integración backend**: Fetch desde API
- ✅ **Persistencia de notas**: Guardado en servidor
- ✅ **Actualización manual**: Botón refresh
- ✅ **Manejo de errores**: Try/catch en llamadas API

---

### 📚 Documentación

- ✅ **README.md**: Documentación principal del proyecto
- ✅ **docs/historicos_features.md**: Guía completa del módulo (10+ páginas)
- ✅ **docs/quick_start.md**: Guía de inicio rápido con ejemplos
- ✅ **CHANGELOG.md**: Este archivo
- ✅ **Scripts de inicio**: start.bat (Windows) y start.sh (Linux/Mac)

---

### 🎨 Cambios Visuales

#### Colores
- Variable CSS para tematización
- Modo oscuro con paleta optimizada
- Badges de estado con colores semánticos
- Accent colors coherentes

#### Tipografía
- Segoe UI como fuente principal
- Jerarquía clara de tamaños
- Letter-spacing en labels
- Text-transform en elementos clave

#### Layout
- Grid system flexible
- Espaciado consistente (múltiplos de 4px)
- Border-radius uniforme
- Shadows con opacity gradual

---

### 🔄 Cambios Internos

#### Arquitectura
- Estado centralizado en variables globales
- Separación de lógica de negocio y UI
- Funciones puras para transformación de datos
- Event handlers delegados

#### Flujo de Datos
```
Backend (FastAPI)
    ↓
API Endpoints (/api/history/*)
    ↓
Frontend (fetch)
    ↓
State Management (allData, filteredData)
    ↓
Rendering Functions (renderResults, etc.)
    ↓
DOM Updates
```

---

### 🐛 Correcciones

- ✅ **Formato de duración**: Función mejorada para mostrar h/m/d
- ✅ **Fechas en español**: Configuración de locale
- ✅ **Checkbox persistence**: Mantiene selección al paginar
- ✅ **Modal scroll**: Scroll en contenido, no en overlay
- ✅ **Responsive table**: Scroll horizontal en móviles

---

### ⚠️ Breaking Changes

**NINGUNO** - La versión 2.0 es completamente compatible hacia atrás.

El archivo `historicos.html` anterior sigue siendo válido, pero se recomienda usar la nueva versión para aprovechar todas las funcionalidades.

---

### 📦 Dependencias

#### Nuevas
- `jspdf@2.5.1` - Generación de PDFs (CDN)
- `uplot@1.6.30` - Gráficos de alta performance (CDN)

#### Sin cambios
- `fastapi` - Framework web
- `uvicorn` - Servidor ASGI
- `jinja2` - Templates

---

### 🔮 Próximas Versiones

#### v2.1.0 (Planeado)
- [ ] Filtros guardados/favoritos
- [ ] Búsqueda de texto en notas
- [ ] Tags personalizados
- [ ] Gráficos comparativos superpuestos

#### v3.0.0 (Futuro)
- [ ] Base de datos persistente
- [ ] Autenticación de usuarios
- [ ] Reportes automáticos por email
- [ ] API REST con Swagger docs

---

## [1.0.0] - 2025-10-02

### ✨ Versión Inicial

#### Dashboard Principal
- ✅ Monitoreo en tiempo real con SSE
- ✅ Gráfico de presión con uPlot
- ✅ Panel de controles manuales
- ✅ Indicadores KPI
- ✅ Sistema de logs

#### Nuevo Ensayo
- ✅ Formulario completo
- ✅ Validación de datos
- ✅ Integración con dashboard

#### Histórico Básico
- ✅ Lista de ensayos
- ✅ Filtros básicos (sin funcionar)
- ✅ Vista de tabla
- ✅ Placeholders de exportación

#### Backend
- ✅ Endpoints básicos de control
- ✅ SSE para streaming
- ✅ Estado en memoria

---

## Formato del Changelog

Este changelog sigue los principios de [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/),
y este proyecto adhiere a [Semantic Versioning](https://semver.org/lang/es/).

### Tipos de Cambios
- **✨ Nuevas Funcionalidades** - Para nuevas características
- **🔧 Mejoras** - Para cambios en funcionalidades existentes
- **🐛 Correcciones** - Para corrección de bugs
- **⚠️ Breaking Changes** - Para cambios incompatibles con versiones anteriores
- **📚 Documentación** - Para cambios solo en documentación
- **🎨 Estilo** - Para cambios que no afectan la funcionalidad
- **♻️ Refactorización** - Para cambios de código que no arreglan bugs ni agregan features
- **⚡ Performance** - Para mejoras de rendimiento
- **✅ Tests** - Para agregar o corregir tests
- **🔒 Seguridad** - Para vulnerabilidades de seguridad

---

*Para más información sobre las funcionalidades, ver la [documentación completa](docs/historicos_features.md).*



