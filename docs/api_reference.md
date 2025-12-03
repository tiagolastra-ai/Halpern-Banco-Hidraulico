# 🔌 API Reference - Banco de Pruebas Hidráulicas

Documentación completa de los endpoints disponibles en el sistema HMI.

---

## 📡 Base URL

```
http://localhost:8000
```

Para producción, reemplazar con la URL del servidor correspondiente.

---

## 🔐 Autenticación

**Versión actual:** No requiere autenticación

**Versión futura:** Se implementará autenticación JWT

---

## 📚 Índice de Endpoints

### Ensayos Activos
- [POST /api/test/start](#post-apiteststart) - Iniciar ensayo
- [POST /api/test/abort](#post-apitestabort) - Abortar ensayo

### Control Manual
- [POST /api/valve](#post-apivalve) - Controlar válvula proporcional
- [POST /api/vent](#post-apivent) - Controlar válvula de despresurización
- [POST /api/motor](#post-apimotor) - Controlar motor
- [POST /api/mode](#post-apimode) - Cambiar modo de control

### Históricos
- [GET /api/history/tests](#get-apihistorytests) - Obtener todos los ensayos
- [GET /api/history/test/{id}](#get-apihistorytestid) - Obtener ensayo específico
- [POST /api/history/notes](#post-apihistorynotes) - Guardar notas
- [GET /api/history/stats](#get-apihistorystats) - Obtener estadísticas
- [GET /api/history/operators](#get-apihistoryoperators) - Obtener operarios

### Streaming
- [GET /stream/pressure](#get-streampressure) - Stream SSE de datos

### Desarrollo
- [POST /api/history/regenerate](#post-apihistoryregenerate) - Regenerar datos de demo

---

## 🚀 Ensayos Activos

### POST /api/test/start

Inicia un nuevo ensayo de prueba hidráulica.

**Request:**

```http
POST /api/test/start HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "branch_id": "Rama 1",
  "operator": "Ana García",
  "test_type": "1h",
  "unit": "bar",
  "pressure_setpoint_bar": 42.0,
  "pn_bar": 10.0,
  "pe_bar": 42.0,
  "alpha": 1.5
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | No | ID único del ensayo. Si no se proporciona, se genera automáticamente |
| `branch_id` | string | **Sí** | Identificador de la rama a ensayar |
| `operator` | string | No | Nombre del operario |
| `test_type` | string | No | Tipo de ensayo: `6m`, `1h`, `custom`, `manual` |
| `unit` | string | No | Unidad de medida (default: `bar`) |
| `pressure_setpoint_bar` | number | No | Presión objetivo en bar |
| `pn_bar` | number | No | Presión nominal |
| `pe_bar` | number | No | Presión de ensayo |
| `alpha` | number | No | Factor de multiplicación |

**Response:**

```json
{
  "ok": true,
  "test": {
    "test_id": "T-20251014-1030-001",
    "branch_id": "Rama 1",
    "operator": "Ana García",
    "test_type": "1h",
    "unit": "bar",
    "setpoint_bar": 42.0,
    "pressure_bar": null,
    "valve_pct": 0.0,
    "mode": "test",
    "status": "running",
    "created_at": 1697281800.123,
    "updated_at": 1697281800.123,
    "alpha": 1.5,
    "pn_bar": 10.0,
    "pe_bar": 42.0
  }
}
```

**Error Response:**

```json
{
  "ok": false,
  "reason": "missing_branch"
}
```

**Status Codes:**
- `200 OK` - Ensayo iniciado correctamente
- `400 Bad Request` - Falta parámetro requerido

**Ejemplo cURL:**

```bash
curl -X POST http://localhost:8000/api/test/start \
  -H "Content-Type: application/json" \
  -d '{
    "branch_id": "Rama 1",
    "operator": "Ana García",
    "test_type": "1h",
    "pressure_setpoint_bar": 42.0
  }'
```

**Ejemplo JavaScript:**

```javascript
const response = await fetch('http://localhost:8000/api/test/start', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    branch_id: 'Rama 1',
    operator: 'Ana García',
    test_type: '1h',
    pressure_setpoint_bar: 42.0
  })
});

const data = await response.json();
console.log(data.test.test_id);
```

---

### POST /api/test/abort

Aborta un ensayo en curso.

**Request:**

```http
POST /api/test/abort HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001"
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | **Sí** | ID del ensayo a abortar |

**Response:**

```json
{
  "ok": true,
  "test": {
    "test_id": "T-20251014-1030-001",
    "status": "aborted",
    "ended_at": 1697282100.456,
    "updated_at": 1697282100.456,
    ...
  }
}
```

**Error Response:**

```json
{
  "ok": false,
  "reason": "not_found"
}
```

**Status Codes:**
- `200 OK` - Ensayo abortado
- `400 Bad Request` - Falta test_id
- `404 Not Found` - Ensayo no encontrado

---

## 🎛️ Control Manual

### POST /api/valve

Controla la apertura de la válvula proporcional.

**Request:**

```http
POST /api/valve HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "value": 45.5
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | No | ID del ensayo (opcional) |
| `value` | number | **Sí** | Porcentaje de apertura (0-100) |

**Response:**

```json
{
  "ok": true,
  "valve_pct": 45.5
}
```

**Notas:**
- El valor se clampea automáticamente entre 0 y 100
- Si se proporciona `test_id`, actualiza el estado del ensayo

---

### POST /api/vent

Controla la válvula de despresurización.

**Request:**

```http
POST /api/vent HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "state_value": "open"
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | No | ID del ensayo |
| `state_value` | string | **Sí** | Estado: `open` o `close` |

**Response:**

```json
{
  "ok": true,
  "vent": "open",
  "test_id": "T-20251014-1030-001"
}
```

---

### POST /api/motor

Controla el encendido del motor.

**Request:**

```http
POST /api/motor HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "state_value": "on"
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | No | ID del ensayo |
| `state_value` | string | **Sí** | Estado: `on` o `off` |

**Response:**

```json
{
  "ok": true,
  "motor": "on",
  "test_id": "T-20251014-1030-001"
}
```

---

### POST /api/mode

Cambia el modo de control del ensayo.

**Request:**

```http
POST /api/mode HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "mode": "manual"
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | No | ID del ensayo |
| `mode` | string | **Sí** | Modo: `manual` o `test` |

**Response:**

```json
{
  "ok": true,
  "mode": "manual",
  "test_id": "T-20251014-1030-001"
}
```

**Error Response:**

```json
{
  "ok": false,
  "reason": "invalid_mode"
}
```

---

## 📚 Históricos

### GET /api/history/tests

Obtiene todos los ensayos históricos.

**Request:**

```http
GET /api/history/tests HTTP/1.1
```

**Response:**

```json
{
  "ok": true,
  "tests": [
    {
      "id": "T-20251014-1030-001",
      "tipo": "1h",
      "pn": 10,
      "pe": 42,
      "estado": "OK",
      "operario": "Ana García",
      "duracion_h": 1.2,
      "presion_bar": 42.1,
      "fluid_temp": 24.5,
      "motor": "ON",
      "valvula": 58,
      "timestamp": "2025-10-14T10:30:00Z",
      "notes": "",
      "pressureData": [
        {
          "time": 0,
          "pressure": 42.1,
          "setpoint": 42
        },
        ...
      ]
    },
    ...
  ],
  "total": 100
}
```

**Ejemplo JavaScript:**

```javascript
const response = await fetch('http://localhost:8000/api/history/tests');
const data = await response.json();

console.log(`Total de ensayos: ${data.total}`);
data.tests.forEach(test => {
  console.log(`${test.id}: ${test.estado}`);
});
```

---

### GET /api/history/test/{id}

Obtiene los detalles de un ensayo específico.

**Request:**

```http
GET /api/history/test/T-20251014-1030-001 HTTP/1.1
```

**Response:**

```json
{
  "ok": true,
  "test": {
    "id": "T-20251014-1030-001",
    "tipo": "1h",
    "pn": 10,
    "pe": 42,
    "estado": "OK",
    "operario": "Ana García",
    "duracion_h": 1.2,
    "presion_bar": 42.1,
    "fluid_temp": 24.5,
    "motor": "ON",
    "valvula": 58,
    "timestamp": "2025-10-14T10:30:00Z",
    "notes": "Ensayo realizado sin incidencias",
    "pressureData": [...]
  }
}
```

**Error Response:**

```json
{
  "ok": false,
  "reason": "not_found"
}
```

**Status Codes:**
- `200 OK` - Ensayo encontrado
- `404 Not Found` - Ensayo no existe

---

### POST /api/history/notes

Guarda notas/observaciones de un ensayo.

**Request:**

```http
POST /api/history/notes HTTP/1.1
Content-Type: application/json

{
  "test_id": "T-20251014-1030-001",
  "notes": "Ensayo presentó oscilaciones iniciales durante los primeros 5 minutos. Se estabilizó correctamente después."
}
```

**Parameters:**

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `test_id` | string | **Sí** | ID del ensayo |
| `notes` | string | **Sí** | Texto de las notas (puede ser vacío) |

**Response:**

```json
{
  "ok": true,
  "test_id": "T-20251014-1030-001",
  "notes": "Ensayo presentó oscilaciones iniciales durante los primeros 5 minutos. Se estabilizó correctamente después."
}
```

**Error Response:**

```json
{
  "ok": false,
  "reason": "test_not_found"
}
```

**Status Codes:**
- `200 OK` - Notas guardadas
- `400 Bad Request` - Falta test_id
- `404 Not Found` - Ensayo no encontrado

---

### GET /api/history/stats

Obtiene estadísticas generales de los ensayos históricos.

**Request:**

```http
GET /api/history/stats HTTP/1.1
```

**Response:**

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
    "max_pressure": 70.5,
    "min_pressure": 20.1,
    "avg_duration": 2.5,
    "max_duration": 4320.5,
    "min_duration": 0.5
  }
}
```

**Campos de Estadísticas:**

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `total` | number | Total de ensayos |
| `ok_count` | number | Ensayos exitosos |
| `fail_count` | number | Ensayos fallidos |
| `abort_count` | number | Ensayos abortados |
| `success_rate` | number | Porcentaje de éxito (0-100) |
| `avg_pressure` | number | Presión promedio (bar) |
| `max_pressure` | number | Presión máxima (bar) |
| `min_pressure` | number | Presión mínima (bar) |
| `avg_duration` | number | Duración promedio (horas) |
| `max_duration` | number | Duración máxima (horas) |
| `min_duration` | number | Duración mínima (horas) |

---

### GET /api/history/operators

Obtiene la lista de operarios únicos que han realizado ensayos.

**Request:**

```http
GET /api/history/operators HTTP/1.1
```

**Response:**

```json
{
  "ok": true,
  "operators": [
    "Ana García",
    "Carlos Ruiz",
    "Luis Martínez",
    "María Fernández",
    "Pedro Sánchez",
    "Sofía López"
  ]
}
```

**Notas:**
- La lista está ordenada alfabéticamente
- Útil para autocompletado en formularios

---

## 🌊 Streaming

### GET /stream/pressure

Stream de Server-Sent Events (SSE) con datos en tiempo real de ensayos activos.

**Request:**

```http
GET /stream/pressure HTTP/1.1
Accept: text/event-stream
```

**Response Stream:**

```
data: {"t":1697281800123,"tests":[{"test_id":"T-20251014-1030-001","pressure_bar":42.1,"setpoint_bar":42.0,...}]}

data: {"t":1697281801123,"tests":[{"test_id":"T-20251014-1030-001","pressure_bar":42.15,"setpoint_bar":42.0,...}]}

data: {"t":1697281802123,"tests":[{"test_id":"T-20251014-1030-001","pressure_bar":42.08,"setpoint_bar":42.0,...}]}
```

**Formato del mensaje:**

```json
{
  "t": 1697281800123,
  "tests": [
    {
      "test_id": "T-20251014-1030-001",
      "branch_id": "Rama 1",
      "operator": "Ana García",
      "test_type": "1h",
      "unit": "bar",
      "setpoint_bar": 42.0,
      "pressure_bar": 42.1,
      "valve_pct": 58.0,
      "mode": "test",
      "status": "running",
      "motor_state": "on",
      "vent_state": "close",
      ...
    }
  ]
}
```

**Ejemplo JavaScript:**

```javascript
const eventSource = new EventSource('http://localhost:8000/stream/pressure');

eventSource.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log(`Timestamp: ${data.t}`);
  
  data.tests.forEach(test => {
    console.log(`${test.test_id}: ${test.pressure_bar} bar`);
  });
};

eventSource.onerror = (error) => {
  console.error('SSE Error:', error);
};

// Para cerrar la conexión:
// eventSource.close();
```

**Notas:**
- Frecuencia de actualización: 1 segundo
- Incluye todos los ensayos activos
- Se reconecta automáticamente en caso de error

---

## 🛠️ Desarrollo

### POST /api/history/regenerate

Regenera los datos históricos de demostración.

**⚠️ SOLO PARA DESARROLLO - No usar en producción**

**Request:**

```http
POST /api/history/regenerate HTTP/1.1
```

**Response:**

```json
{
  "ok": true,
  "message": "Datos históricos regenerados",
  "count": 100
}
```

**Notas:**
- Genera 100 nuevos ensayos con datos aleatorios
- Elimina todos los datos históricos anteriores
- Útil para testing y demostración

---

## 📊 Modelos de Datos

### Test (Ensayo Activo)

```typescript
interface Test {
  test_id: string;           // ID único del ensayo
  branch_id: string;         // Rama ensayada
  operator?: string;         // Operario
  test_type?: string;        // Tipo: 6m, 1h, custom, manual
  unit: string;              // Unidad de medida
  setpoint_bar: number;      // Presión objetivo
  pressure_bar?: number;     // Presión actual
  valve_pct: number;         // Válvula proporcional (%)
  mode: string;              // Modo: test, manual
  status: string;            // Estado: running, aborted, completed
  created_at: number;        // Timestamp de creación
  updated_at: number;        // Timestamp de última actualización
  motor_state?: string;      // Estado motor: on, off
  vent_state?: string;       // Estado válvula: open, close
  alpha?: number;            // Factor multiplicador
  pn_bar?: number;           // Presión nominal
  pe_bar?: number;           // Presión de ensayo
  ended_at?: number;         // Timestamp de finalización
}
```

### HistoricalTest (Ensayo Histórico)

```typescript
interface HistoricalTest {
  id: string;                // ID único
  tipo: string;              // Tipo de ensayo
  pn: number | null;         // Presión nominal
  pe: number;                // Presión de ensayo
  estado: string;            // OK, Fail, Abortado
  operario: string;          // Nombre del operario
  duracion_h: number;        // Duración en horas
  presion_bar: number;       // Presión medida
  fluid_temp: number;        // Temperatura del fluido
  motor: string;             // Estado final del motor
  valvula: number;           // Posición final de válvula
  timestamp: string;         // ISO 8601 timestamp
  notes: string;             // Notas/observaciones
  pressureData: PressureDataPoint[];  // Serie temporal
}
```

### PressureDataPoint

```typescript
interface PressureDataPoint {
  time: number;              // Tiempo en segundos
  pressure: number;          // Presión en bar
  setpoint: number;          // Setpoint en bar
}
```

---

## 🔧 Códigos de Error

### Códigos de Respuesta HTTP

| Código | Descripción |
|--------|-------------|
| `200 OK` | Operación exitosa |
| `400 Bad Request` | Parámetros inválidos o faltantes |
| `404 Not Found` | Recurso no encontrado |
| `500 Internal Server Error` | Error del servidor |

### Razones de Error

| Razón | Descripción |
|-------|-------------|
| `missing_branch` | Falta el parámetro branch_id |
| `missing_test_id` | Falta el parámetro test_id |
| `not_found` | Ensayo no encontrado |
| `test_not_found` | Ensayo histórico no encontrado |
| `invalid_mode` | Modo inválido (debe ser manual o test) |

---

## 💡 Ejemplos de Uso Completo

### Ejemplo 1: Crear y Monitorear Ensayo

```javascript
// 1. Iniciar ensayo
const startResponse = await fetch('http://localhost:8000/api/test/start', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    branch_id: 'Rama 1',
    operator: 'Ana García',
    test_type: '1h',
    pressure_setpoint_bar: 42.0
  })
});

const { test } = await startResponse.json();
console.log(`Ensayo iniciado: ${test.test_id}`);

// 2. Conectar al stream
const eventSource = new EventSource('http://localhost:8000/stream/pressure');

eventSource.onmessage = (event) => {
  const data = JSON.parse(event.data);
  const currentTest = data.tests.find(t => t.test_id === test.test_id);
  
  if (currentTest) {
    console.log(`Presión actual: ${currentTest.pressure_bar} bar`);
  }
};

// 3. Control manual (si es necesario)
await fetch('http://localhost:8000/api/mode', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    test_id: test.test_id,
    mode: 'manual'
  })
});

await fetch('http://localhost:8000/api/valve', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    test_id: test.test_id,
    value: 60.0
  })
});

// 4. Abortar si es necesario
await fetch('http://localhost:8000/api/test/abort', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    test_id: test.test_id
  })
});

eventSource.close();
```

### Ejemplo 2: Análisis de Históricos

```javascript
// 1. Obtener todos los ensayos
const testsResponse = await fetch('http://localhost:8000/api/history/tests');
const { tests } = await testsResponse.json();

// 2. Filtrar fallos del último mes
const oneMonthAgo = new Date();
oneMonthAgo.setMonth(oneMonthAgo.getMonth() - 1);

const recentFailures = tests.filter(test => {
  const testDate = new Date(test.timestamp);
  return test.estado === 'Fail' && testDate >= oneMonthAgo;
});

console.log(`Fallos del último mes: ${recentFailures.length}`);

// 3. Agrupar por operario
const failuresByOperator = recentFailures.reduce((acc, test) => {
  acc[test.operario] = (acc[test.operario] || 0) + 1;
  return acc;
}, {});

console.log('Fallos por operario:', failuresByOperator);

// 4. Obtener estadísticas generales
const statsResponse = await fetch('http://localhost:8000/api/history/stats');
const { stats } = await statsResponse.json();

console.log(`Tasa de éxito: ${stats.success_rate}%`);
console.log(`Presión promedio: ${stats.avg_pressure} bar`);

// 5. Agregar notas a ensayo específico
await fetch('http://localhost:8000/api/history/notes', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    test_id: recentFailures[0].id,
    notes: 'Fallo identificado: válvula atascada. Requiere mantenimiento.'
  })
});
```

---

## 🧪 Testing con cURL

### Iniciar Ensayo

```bash
curl -X POST http://localhost:8000/api/test/start \
  -H "Content-Type: application/json" \
  -d '{"branch_id":"Rama 1","operator":"Test","test_type":"1h","pressure_setpoint_bar":40}'
```

### Obtener Históricos

```bash
curl http://localhost:8000/api/history/tests | jq '.tests[] | {id, estado, operario}'
```

### Obtener Estadísticas

```bash
curl http://localhost:8000/api/history/stats | jq '.stats'
```

### Guardar Notas

```bash
curl -X POST http://localhost:8000/api/history/notes \
  -H "Content-Type: application/json" \
  -d '{"test_id":"T-20251014-1030-001","notes":"Nota de prueba"}'
```

---

## 📝 Notas Importantes

### Performance
- Los endpoints de históricos pueden devolver grandes volúmenes de datos
- Se recomienda implementar paginación en el cliente
- El streaming SSE es eficiente pero mantiene conexión abierta

### Persistencia
- Los datos actuales son en memoria (se pierden al reiniciar)
- Los ensayos históricos se regeneran en cada inicio
- Para persistencia real, implementar base de datos

### Seguridad
- Actualmente no hay autenticación
- En producción, implementar JWT o similar
- Validar y sanitizar todos los inputs

### CORS
- FastAPI permite CORS por defecto en desarrollo
- Configurar apropiadamente para producción

---

## 🔮 Próximas Versiones de la API

### v2.1
- Paginación en `/api/history/tests`
- Filtros como query params
- Búsqueda de texto en notas

### v3.0
- Autenticación JWT
- Endpoints de usuario
- WebSockets en lugar de SSE
- GraphQL como alternativa a REST

---

**Documentación generada:** Octubre 2025  
**Versión API:** 2.0  
**Mantainer:** Sistema HMI Banco de Pruebas



