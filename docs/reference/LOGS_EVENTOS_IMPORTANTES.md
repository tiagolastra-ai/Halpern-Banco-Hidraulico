# Logs de Eventos Importantes - Implementación

## 🎯 Objetivo

En lugar de líneas verticales en la gráfica, ahora se registran los eventos importantes como mensajes en el log de la pestaña del test.

## 📋 Eventos Detectados

### 1. 🟢 **CRONÓMETRO INICIADO**
- **Cuándo**: Cuando el test entra en estado `test_running` (cierre de válvula de rama)
- **Mensaje**: `🟢 CRONÓMETRO INICIADO - Test en curso (HH:MM:SS)`
- **Condición**: `active.state === 'test_running' && !active._testStartedLogged`

### 2. 🟡 **REPRESURIZACIÓN SOLICITADA**
- **Cuándo**: Cuando la presión cae más del 1.5% del setpoint
- **Mensaje**: `🟡 REPRESURIZACIÓN SOLICITADA - Caída de presión X.X% (HH:MM:SS)`
- **Condición**: `pressureDrop > 1.5%` donde `pressureDrop = ((setpoint - pressure) / setpoint) * 100`

### 3. 🔴 **REPRESURIZACIÓN INICIADA**
- **Cuándo**: Cuando el test entra en estado `repressurizing`
- **Mensaje**: `🔴 REPRESURIZACIÓN INICIADA - Presurizando sistema (HH:MM:SS)`
- **Condición**: `active.state === 'repressurizing' && !active._repressStartedLogged`

### 4. 🔵 **REPRESURIZACIÓN COMPLETADA**
- **Cuándo**: Cuando el test vuelve a `test_running` después de haber estado en represurización
- **Mensaje**: `🔵 REPRESURIZACIÓN COMPLETADA - Test continúa (HH:MM:SS)`
- **Condición**: `active.state === 'test_running' && active._repressStartedLogged && !active._repressCompletedLogged`

## 🔧 Implementación Técnica

### Código JavaScript (`src/hmi/static/js/dashboard.js`)

```javascript
// DETECCIÓN DE EVENTOS IMPORTANTES PARA LOGS
const currentTime = Date.now();

// 1. Detectar inicio del cronómetro (test_running)
if (active.state === 'test_running' && !active._testStartedLogged) {
  addLog(active, `🟢 CRONÓMETRO INICIADO - Test en curso (${new Date().toLocaleTimeString()})`);
  active._testStartedLogged = true;
}

// 2. Detectar solicitud de represurización por caída de presión
if (active.pressure_bar && active.setpoint_bar && !active._repressRequestedLogged) {
  const pressureDrop = ((active.setpoint_bar - active.pressure_bar) / active.setpoint_bar) * 100;
  if (pressureDrop > 1.5) { // -1.5% del setpoint
    addLog(active, `🟡 REPRESURIZACIÓN SOLICITADA - Caída de presión ${pressureDrop.toFixed(1)}% (${new Date().toLocaleTimeString()})`);
    active._repressRequestedLogged = true;
  }
}

// 3. Detectar inicio de represurización
if (active.state === 'repressurizing' && !active._repressStartedLogged) {
  addLog(active, `🔴 REPRESURIZACIÓN INICIADA - Presurizando sistema (${new Date().toLocaleTimeString()})`);
  active._repressStartedLogged = true;
}

// 4. Detectar fin de represurización (vuelve a test_running después de represurización)
if (active.state === 'test_running' && active._repressStartedLogged && !active._repressCompletedLogged) {
  addLog(active, `🔵 REPRESURIZACIÓN COMPLETADA - Test continúa (${new Date().toLocaleTimeString()})`);
  active._repressCompletedLogged = true;
}
```

## 🎨 Características

### ✅ **Ventajas**
- **Más simple**: No depende de datos complejos del backend
- **Más visible**: Los mensajes aparecen claramente en el log
- **Más informativo**: Incluye timestamps y descripciones claras
- **Más confiable**: No depende de la detección de estados complejos
- **Emojis distintivos**: Fácil identificación visual de cada evento

### 🔄 **Flujo de Eventos Típico**
1. **Inicio del test** → Presurización → `🟢 CRONÓMETRO INICIADO`
2. **Caída de presión** → `🟡 REPRESURIZACIÓN SOLICITADA`
3. **Inicio de represurización** → `🔴 REPRESURIZACIÓN INICIADA`
4. **Fin de represurización** → `🔵 REPRESURIZACIÓN COMPLETADA`

## 🧪 Cómo Probar

### 1. Ejecutar el Sistema
```bash
python -m src.main_simple
```

### 2. Crear un Test
- Abrir `http://localhost:8000`
- Hacer clic en "Nuevo Test"
- Completar formulario:
  - **Modo**: Simulación
  - **Rama**: Rama A o Rama B
  - **Tipo**: 6 minutos
  - **PN**: 10 bar
- Hacer clic en "Iniciar Test"

### 3. Observar el Log
- Ir a la pestaña del test creado
- Observar la sección "Logs" en la parte inferior
- Los eventos importantes aparecerán con emojis y timestamps

## 📊 Ejemplo de Log Esperado

```
[14:30:15] Ensayo T-123 iniciado (rama rama_a), Pe=10bar
[14:30:20] 🟢 CRONÓMETRO INICIADO - Test en curso (14:30:20)
[14:35:45] 🟡 REPRESURIZACIÓN SOLICITADA - Caída de presión 2.1% (14:35:45)
[14:35:50] 🔴 REPRESURIZACIÓN INICIADA - Presurizando sistema (14:35:50)
[14:40:15] 🔵 REPRESURIZACIÓN COMPLETADA - Test continúa (14:40:15)
```

## 🔧 Mantenimiento

### Variables de Control
- `_testStartedLogged`: Evita duplicar el log de inicio
- `_repressRequestedLogged`: Evita duplicar el log de solicitud
- `_repressStartedLogged`: Evita duplicar el log de inicio de represurización
- `_repressCompletedLogged`: Evita duplicar el log de fin de represurización

### Limpieza
Los logs se mantienen automáticamente con un máximo de 50 mensajes por test.

## ✅ Resultado

Con esta implementación, los operadores pueden ver claramente en el log cuándo ocurren los eventos importantes del test, con timestamps precisos y descripciones claras. Es mucho más simple y efectivo que las líneas verticales en la gráfica.

