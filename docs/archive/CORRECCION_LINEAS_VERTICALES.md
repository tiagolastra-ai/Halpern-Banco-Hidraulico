# Corrección de Líneas Verticales - Problemas Solucionados

## Problemas Identificados y Solucionados

### 1. ❌ Error: `ReferenceError: Cannot access 'isSimulationMode' before initialization`

**Problema**: La variable `isSimulationMode` se usaba en la línea 397 antes de ser declarada en la línea 425.

**Solución**: Cambiar el uso de `isSimulationMode` por `modeKey === 'simulation'` directamente.

```javascript
// ANTES (línea 397):
if (isSimulationMode && lastHardwareData && lastHardwareData.sensors && lastHardwareData.sensors.temperatura != null) {

// DESPUÉS:
if (modeKey === 'simulation' && lastHardwareData && lastHardwareData.sensors && lastHardwareData.sensors.temperatura != null) {
```

### 2. ❌ Problema: Marcadores en `null`

**Problema**: Los marcadores de líneas verticales estaban todos en `null`, indicando que la detección de estados no funcionaba.

**Solución**: Agregar logging detallado para debuggear el flujo de datos.

## Cambios Implementados

### 🔧 Backend (`src/main_simple.py`)

1. **Logging detallado de datos enviados a HMI**:
```python
# DEBUG: Log completo del test_info para verificar qué se envía a la HMI
print(f"[DEBUG] Test {test_id} datos completos enviados a HMI:", {
    'test_id': test_info.get('test_id'),
    'state': test_info.get('state'),
    'wait_purpose': test_info.get('wait_purpose'),
    'branch': test_info.get('branch'),
    'setpoint': test_info.get('setpoint'),
    'pressure_bar': test_info.get('pressure_bar'),
    'setpoint_bar': test_info.get('setpoint_bar')
})
```

### 🎨 Frontend (`src/hmi/static/js/dashboard.js`)

1. **Corrección del error de `isSimulationMode`**:
```javascript
// Usar modeKey directamente en lugar de isSimulationMode para evitar error de inicialización
if (modeKey === 'simulation' && lastHardwareData && lastHardwareData.sensors && lastHardwareData.sensors.temperatura != null) {
```

2. **Logging detallado de datos recibidos**:
```javascript
// DEBUG: Log de datos recibidos para debuggear marcadores
console.log(`[DEBUG] Datos recibidos para test ${testData.test_id}:`, {
  state: testData.state,
  wait_purpose: testData.wait_purpose,
  pressure_bar: testData.pressure_bar,
  setpoint_bar: testData.setpoint_bar,
  branch_id: testData.branch_id
});
```

3. **Logging detallado del estado actual**:
```javascript
// DEBUG: Log detallado del estado actual para debuggear marcadores
console.log(`[DEBUG] Test ${testId} estado actual:`, {
  state: active.state,
  wait_purpose: active.wait_purpose,
  pressure_bar: active.pressure_bar,
  setpoint_bar: active.setpoint_bar,
  test_started_time: active.test_started_time,
  repress_requested_time: active.repress_requested_time,
  repress_started_time: active.repress_started_time,
  repress_completed_time: active.repress_completed_time
});
```

## 🧪 Cómo Probar las Correcciones

### 1. Ejecutar el Sistema
```bash
python -m src.main_simple
```

### 2. Abrir Navegador
- Ir a `http://localhost:8000`
- Abrir consola del navegador (F12)

### 3. Crear un Test
- Hacer clic en "Nuevo Test"
- Completar formulario:
  - **Modo**: Simulación
  - **Rama**: Rama A o Rama B
  - **Tipo**: 6 minutos
  - **PN**: 10 bar
- Hacer clic en "Iniciar Test"

### 4. Observar Logs en Consola

#### Logs del Backend (Terminal)
```
[DEBUG] Test T-123: estado=test_running, wait_purpose=N/A
[DEBUG] Test T-123 datos completos enviados a HMI: {
  'test_id': 'T-123',
  'state': 'test_running',
  'wait_purpose': None,
  'branch': 'rama_a',
  'setpoint': 10.0,
  'pressure_bar': None,
  'setpoint_bar': None
}
```

#### Logs del Frontend (Consola del Navegador)
```
[DEBUG] Datos recibidos para test T-123: {
  state: "test_running",
  wait_purpose: undefined,
  pressure_bar: undefined,
  setpoint_bar: undefined,
  branch_id: "rama_a"
}

[DEBUG] Test T-123 estado actual: {
  state: "test_running",
  wait_purpose: undefined,
  pressure_bar: 47.68,
  setpoint_bar: 10.0,
  test_started_time: null,
  repress_requested_time: null,
  repress_started_time: null,
  repress_completed_time: null
}
```

### 5. Verificar Líneas Verticales

Las líneas verticales deberían aparecer cuando:

1. **Línea Naranja (Test Iniciado)**: Cuando el estado cambie a `test_running`
2. **Línea Púrpura (Repres. Solicitada)**: Cuando se detecte caída de presión > 1.5%
3. **Línea Roja (Repres. Iniciada)**: Cuando el estado cambie a `repressurizing`
4. **Línea Cian (Repres. Completada)**: Cuando vuelva a `test_running` después de represurización

## 🔍 Debugging

Si las líneas verticales siguen sin aparecer:

1. **Verificar que no hay errores** en la consola del navegador
2. **Revisar los logs** del backend para ver si los datos se envían correctamente
3. **Verificar los logs** del frontend para ver si los datos se reciben correctamente
4. **Comprobar que los estados** cambien correctamente durante el test

## 📊 Estados Esperados

Durante un test normal, deberías ver esta secuencia de estados:

1. `starting` → `pressurizing_ramp` → `fine_tuning` → `holding` → `depressurizing_colector` → `test_running`
2. `test_running` → `waiting_for_colector` (si necesita represurización)
3. `waiting_for_colector` → `repressurizing` (cuando obtiene acceso al colector)
4. `repressurizing` → `test_running` (cuando termina la represurización)

## ✅ Resultado Esperado

Con estos cambios, las líneas verticales deberían aparecer correctamente en la gráfica marcando los eventos importantes del test en tiempo real.

