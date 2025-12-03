# 📊 Funcionalidades del Módulo de Históricos

## Descripción General

El módulo de históricos ha sido completamente rediseñado con funcionalidades avanzadas para la gestión, análisis y exportación de ensayos hidráulicos.

---

## 🎯 Funcionalidades Implementadas

### 1. **Sistema de Pestañas**

Cuatro pestañas principales para organizar la información:

#### 🔍 Búsqueda
- Visualización de ensayos en tarjetas o tabla
- Filtros avanzados en tiempo real
- Selección múltiple de ensayos
- Vista detallada expandible

#### 📈 Estadísticas
- KPIs generales (total, tasa de éxito, presiones, duraciones)
- Gráfico de tendencias temporales
- Distribución de resultados (OK/Fail/Abortado)

#### ⚖️ Comparación
- Comparar múltiples ensayos lado a lado
- Visualización de diferencias clave

#### 📅 Calendario
- Vista de calendario mensual
- Indicadores visuales de ensayos por día
- Navegación temporal (anterior/siguiente/hoy)
- Detalle de ensayos por día seleccionado

---

## 🔎 Filtros de Búsqueda

### Filtros Rápidos (Pills)
- **Hoy**: Ensayos de hoy
- **Última semana**: Últimos 7 días
- **Último mes**: Últimos 30 días
- **Solo fallos**: Filtra solo ensayos fallidos
- **Solo exitosos**: Filtra solo ensayos OK

### Filtros Avanzados
- **ID Ensayo**: Búsqueda por identificador
- **Fecha desde/hasta**: Rango de fechas
- **Operario**: Búsqueda por nombre (con autocompletado)
- **Tipo de ensayo**: 6m / 1h / custom / manual
- **Estado**: OK / Fail / Abortado
- **Presión mín/máx**: Rango de presión en bar

### Características de Filtrado
- ✅ Filtrado en tiempo real (debounced para performance)
- ✅ Chips visuales de filtros activos
- ✅ Eliminación rápida de filtros individuales
- ✅ Botón "Limpiar filtros"

---

## 📋 Visualización de Resultados

### Vista de Tarjetas
- Tarjetas con toda la información del ensayo
- Click en tarjeta abre vista detallada
- Checkbox para selección múltiple
- Indicador visual de estado (badge coloreado)

### Vista de Tabla
- Tabla ordenable por columnas
- Click en encabezado para ordenar (ascendente/descendente)
- Selección múltiple con checkboxes
- Datos compactos y fáciles de escanear

### Paginación
- 20 resultados por página
- Navegación anterior/siguiente
- Botones de página numérica
- Contador de resultados mostrados

---

## 🔍 Vista Detallada de Ensayo

Al hacer click en cualquier ensayo se abre un modal con:

### Información Completa
- ID, fecha/hora, tipo, estado
- Operario, presiones (PN, PE, medida)
- Duración, temperatura del fluido
- Estado del motor y válvula

### Gráfico Reconstruido
- Gráfico de presión vs tiempo con **uPlot**
- Visualiza presión real vs setpoint
- Datos históricos del ensayo

### Notas y Observaciones
- Campo de texto para agregar/editar notas
- Persistencia en backend
- Útil para documentar incidencias o detalles

---

## ✅ Selección Múltiple

### Funcionalidades
- Checkbox en cada tarjeta/fila
- Botón "Seleccionar todos" (página actual)
- Botón "Deseleccionar todos"
- Barra flotante muestra cantidad seleccionada

### Acciones en Lote
- **Exportar CSV**: Genera archivo CSV con ensayos seleccionados
- **Exportar PDF**: Genera reporte PDF con ensayos seleccionados
- **Comparar**: Abre pestaña de comparación con ensayos seleccionados

---

## 📊 Estadísticas

### KPIs Generales
- Total de ensayos
- Tasa de éxito (%)
- Presión promedio
- Presión máxima
- Duración promedio

### Distribución de Resultados
- Conteo y porcentaje de ensayos exitosos
- Conteo y porcentaje de ensayos fallidos
- Conteo y porcentaje de ensayos abortados

### Gráfico de Tendencias
- Presión promedio por día
- Selector de período (7/30/90 días)
- Visualización temporal de rendimiento

---

## 📥 Exportación de Datos

### Exportar a CSV
- Formato estándar separado por comas
- Incluye todas las columnas principales
- UTF-8 con BOM para Excel
- Nombre de archivo con fecha

**Columnas incluidas:**
- ID, Fecha, Tipo, PN, PE, Estado
- Operario, Duración (h), Presión (bar), Temp (°C)

#### Exportación detallada por test (2025-11)
- Botones `⬇️ Descargar CSV` y `⬇️ Descargar XLSX` disponibles dentro del modal de detalle de cada ensayo.
- Ambos formatos generan una sola hoja con tres bloques consecutivos (tests, events, sensor_data) separados por dos filas en blanco.
- Los campos booleanos como *Abortado por Blackout* se formatean como `Sí/No` para lectura directa por el operador.
- **Procedimiento de verificación manual recomendado:**
  1. Abrir el modal de un ensayo histórico y accionar `⬇️ Descargar CSV` y/o `⬇️ Descargar XLSX`.
  2. Comprobar que los nombres sigan el patrón `test_<TEST_ID>.(csv|xlsx)` y que se descarguen localmente.
  3. Abrir los archivos con Excel; verificar que cada bloque preserve encabezados, filas vacías de separación y columnas alineadas.
  4. Revisar un evento y un punto de sensor para confirmar la coherencia de timestamps y presiones contra la HMI.

### Exportar a PDF
- Reporte profesional con **jsPDF**
- Header con título y fecha de generación
- Lista numerada de ensayos
- Información clave de cada ensayo
- Nombre de archivo con fecha

---

## 📅 Vista de Calendario

### Características
- Calendario mensual completo
- Días de la semana en español
- Días con ensayos resaltados en azul
- Contador de ensayos por día

### Navegación
- Botón "← Anterior" (mes anterior)
- Botón "Hoy" (vuelve a mes actual)
- Botón "Siguiente →" (mes siguiente)

### Interacción
- Click en día muestra ensayos de ese día
- Panel inferior con tarjetas de ensayos
- Click en ensayo abre vista detallada

---

## 🌓 Modo Oscuro/Claro

### Características
- Toggle en esquina superior derecha
- Icono cambia entre 🌙 (claro) y ☀️ (oscuro)
- Colores optimizados para cada modo
- Transiciones suaves

### Ventajas
- Reduce fatiga visual en ambientes oscuros
- Ahorro de batería en pantallas OLED
- Preferencia personalizable

---

## 🎨 Mejoras de UX/UI

### Diseño Moderno
- Bordes redondeados
- Sombras suaves
- Espaciado generoso
- Colores coherentes

### Interactividad
- Hover effects en tarjetas y botones
- Transiciones suaves
- Feedback visual inmediato
- Estados activos claros

### Responsive Design
- Adaptable a tablets y móviles
- Grid flexible
- Texto legible en todas las resoluciones

### Accesibilidad
- Contraste adecuado
- Tamaños de fuente legibles
- Navegación por teclado
- Labels descriptivos

---

## 🔧 API Endpoints (Backend)

### GET `/api/history/tests`
Obtiene todos los ensayos históricos.

**Respuesta:**
```json
{
  "ok": true,
  "tests": [...],
  "total": 100
}
```

### GET `/api/history/test/{test_id}`
Obtiene detalles de un ensayo específico.

**Respuesta:**
```json
{
  "ok": true,
  "test": {
    "id": "T-20251014-1030-001",
    "tipo": "6m",
    ...
  }
}
```

### POST `/api/history/notes`
Guarda notas/observaciones de un ensayo.

**Body:**
```json
{
  "test_id": "T-20251014-1030-001",
  "notes": "Ensayo presentó oscilaciones iniciales..."
}
```

**Respuesta:**
```json
{
  "ok": true,
  "test_id": "T-20251014-1030-001",
  "notes": "..."
}
```

### GET `/api/history/stats`
Obtiene estadísticas generales.

**Respuesta:**
```json
{
  "ok": true,
  "stats": {
    "total": 100,
    "ok_count": 75,
    "fail_count": 15,
    "abort_count": 10,
    "success_rate": 75.0,
    "avg_pressure": 45.2,
    ...
  }
}
```

### GET `/api/history/operators`
Obtiene lista de operarios únicos.

**Respuesta:**
```json
{
  "ok": true,
  "operators": ["Ana García", "Luis Martínez", ...]
}
```

### POST `/api/history/regenerate`
Regenera datos históricos (solo desarrollo).

**Respuesta:**
```json
{
  "ok": true,
  "message": "Datos históricos regenerados",
  "count": 100
}
```

---

## 🚀 Cómo Usar

### 1. Abrir el Histórico
Desde el dashboard principal, click en botón **"Histórico"**.

### 2. Buscar Ensayos
- Usa los filtros rápidos o avanzados
- Cambia entre vista de tarjetas y tabla
- Ordena por cualquier columna (en tabla)

### 3. Ver Detalles
- Click en cualquier ensayo
- Visualiza gráfico reconstruido
- Agrega/edita notas

### 4. Seleccionar Múltiples
- Marca checkboxes de ensayos
- Usa botón "Seleccionar todos"
- Realiza acciones en lote (exportar, comparar)

### 5. Analizar Estadísticas
- Ve a pestaña **Estadísticas**
- Revisa KPIs y tendencias
- Cambia período del gráfico

### 6. Comparar Ensayos
- Selecciona 2+ ensayos en Búsqueda
- Click "Comparar" o ve a pestaña **Comparación**
- Revisa diferencias lado a lado

### 7. Explorar por Fecha
- Ve a pestaña **Calendario**
- Navega por meses
- Click en días con ensayos

### 8. Exportar Datos
- Selecciona ensayos (o filtra los deseados)
- Click **Exportar CSV** o **Exportar PDF**
- Archivo se descarga automáticamente

---

## 💡 Tips y Trucos

### Filtrado Eficiente
- Usa filtros rápidos para búsquedas comunes
- Combina múltiples filtros para mayor precisión
- Los filtros activos se muestran como chips (fácil eliminar)

### Análisis Temporal
- Vista de calendario ideal para patrones semanales/mensuales
- Gráfico de tendencias muestra evolución temporal
- Filtros de fecha permiten análisis de períodos específicos

### Documentación
- Usa el campo de notas para documentar incidencias
- Las notas se guardan automáticamente en el backend
- Útil para auditorías y trazabilidad

### Performance
- Paginación automática para grandes volúmenes
- Filtrado en tiempo real optimizado con debouncing
- Gráficos renderizados con uPlot (alta performance)

### Exportación
- CSV ideal para análisis en Excel/Python
- PDF ideal para reportes formales
- Selecciona solo lo necesario para archivos más pequeños

---

## 🎨 Personalización

### Tema Visual
- Toggle entre modo claro y oscuro según preferencia
- Configuración persiste en la sesión

### Vista Preferida
- Elige entre tarjetas (más visual) o tabla (más compacta)
- Ambas vistas tienen las mismas funcionalidades

### Ordenamiento
- Ordena por cualquier campo en vista tabla
- Click múltiple en header para cambiar dirección
- Indicador visual de columna ordenada

---

## 📈 Casos de Uso

### 1. Auditoría Mensual
1. Ve a pestaña Calendario
2. Navega al mes deseado
3. Click en días con actividad
4. Revisa ensayos y notas
5. Exporta PDF con ensayos seleccionados

### 2. Análisis de Fallos
1. Usa filtro rápido "Solo fallos"
2. Revisa distribución temporal
3. Identifica patrones (operario, tipo, presión)
4. Exporta CSV para análisis detallado

### 3. Comparación de Operarios
1. Filtra por operario específico
2. Revisa estadísticas (tasa éxito, avg presión)
3. Compara con otro operario
4. Identifica mejores prácticas

### 4. Validación de Ensayo
1. Busca ensayo por ID
2. Abre vista detallada
3. Revisa gráfico de presión
4. Agrega notas sobre conformidad

### 5. Reporte Trimestral
1. Filtra últimos 90 días
2. Ve a pestaña Estadísticas
3. Captura/exporta gráficos
4. Exporta datos a CSV/PDF

---

## 🔄 Actualización de Datos

- Botón **🔄 Actualizar** en header
- Refresca datos desde backend
- Mantiene filtros y selección actual
- Feedback visual al completar

---

## 🛠️ Solución de Problemas

### Los filtros no funcionan
- Verifica que el backend esté corriendo
- Revisa consola del navegador para errores
- Intenta limpiar filtros y aplicar de nuevo

### No se ven ensayos
- Verifica filtros activos (pueden estar demasiado restrictivos)
- Click "Limpiar filtros"
- Click botón "Actualizar"

### El gráfico no se muestra
- Verifica que uPlot esté cargado (consola del navegador)
- Refresca la página
- Verifica que el ensayo tenga datos de presión

### Error al exportar PDF/CSV
- Verifica que jsPDF esté cargado
- Verifica que haya ensayos seleccionados
- Revisa permisos del navegador para descargas

---

## 🚀 Próximas Mejoras Sugeridas

### Funcionalidades Futuras
- [ ] Filtros guardados/favoritos
- [ ] Exportación a Excel (XLSX)
- [ ] Gráficos comparativos superpuestos
- [ ] Notificaciones de nuevos ensayos
- [ ] Búsqueda por texto en notas
- [ ] Tags/etiquetas personalizadas
- [ ] Firma digital de reportes
- [ ] Integración con sistema de calidad

### Optimizaciones
- [ ] Caché de datos históricos
- [ ] Lazy loading de gráficos
- [ ] Virtual scrolling para grandes datasets
- [ ] Compresión de datos de presión

---

## 📞 Soporte

Para soporte técnico o reportar problemas, contactar al equipo de desarrollo.

**Versión:** 2.0  
**Fecha:** Octubre 2025  
**Autor:** Sistema HMI Banco de Pruebas Hidráulicas



