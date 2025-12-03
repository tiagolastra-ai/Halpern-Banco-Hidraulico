# Solución: Usar Datos de Sensores para Pestaña del Test

## 🎯 **Problema Identificado**

La pestaña del test no mostraba datos porque dependía de `entry.pressure_bar` y `entry.temperature` del test, que no estaban llegando correctamente desde el backend.

## ✅ **Solución Implementada**

### **Enfoque: Reutilizar Datos que Ya Funcionan**

En lugar de depender de datos del test (que pueden fallar), ahora la pestaña del test usa los mismos datos de sensores y actuadores que ya funcionan en la pestaña sistema.

### **Datos Utilizados**

#### **1. Presión de la Rama**
```javascript
// Usar datos de sensores (más confiable)
if (data.sensors) {
  if (branchId === 'rama_a' || branchId === 'a') {
    pressureValue = data.sensors.p_rama_a;
  } else if (branchId === 'rama_b' || branchId === 'b') {
    pressureValue = data.sensors.p_rama_b;
  }
}
```

#### **2. Temperatura**
```javascript
// Usar datos de sensores del sistema
if (lastSystemData && lastSystemData.sensors && lastSystemData.sensors.temperatura != null) {
  temperatureValue = lastSystemData.sensors.temperatura;
}
```

#### **3. Setpoint**
```javascript
// Usar datos del test (estos sí funcionan)
const setpointValue = entry.setpoint_bar ?? entry.pe_bar ?? 0;
```

## 🔧 **Cambios Implementados**

### **1. Función `renderActiveTest()`**
- ✅ **Presión**: Usa `data.sensors.p_rama_a/b` según la rama del test
- ✅ **Temperatura**: Usa `data.sensors.temperatura`
- ✅ **Fallback**: Si no hay datos de sensores, usa datos del test

### **2. Función `handleSsePayload()`**
- ✅ **Gráfica**: Usa `data.sensors.p_rama_a/b` para crear datos de gráfica
- ✅ **Detección de eventos**: Usa datos de sensores para detectar caída de presión
- ✅ **Fallback**: Mantiene compatibilidad con datos del test

### **3. Lógica Simplificada**
- ✅ **Menos dependencias**: No depende de datos del test que pueden fallar
- ✅ **Más confiable**: Usa datos que ya funcionan en la pestaña sistema
- ✅ **Más eficiente**: Reutiliza datos existentes

## 📊 **Flujo de Datos**

```
Controlador → HMI → Pestaña Sistema (funciona) → Pestaña Test (usa mismos datos)
    ↓              ↓              ↓                    ↓
  Sensores → data.sensors → lastSystemData → renderActiveTest()
```

## 🎯 **Resultado Esperado**

### **Pestaña del Test Ahora Muestra:**
- ✅ **Presión actual**: De `data.sensors.p_rama_a/b`
- ✅ **Temperatura**: De `data.sensors.temperatura`
- ✅ **Setpoint**: De `entry.setpoint_bar`
- ✅ **Gráfica**: Actualizada en tiempo real con datos de sensores
- ✅ **Logs**: Eventos importantes detectados correctamente

### **Ventajas de la Solución:**
1. **Más simple**: Usa datos que ya funcionan
2. **Más confiable**: No depende de datos del test que pueden fallar
3. **Más eficiente**: Reutiliza datos existentes
4. **Más rápido**: No espera a que el controlador procese datos del test

## 🧪 **Cómo Probar**

### **1. Ejecutar el Sistema**
```bash
python -m src.main_simple
```

### **2. Abrir HMI**
```
http://localhost:8000
```

### **3. Verificar Pestaña Sistema**
- Debería mostrar datos de sensores correctamente
- Presión del colector, rama A, rama B
- Temperatura del fluido
- Estado de actuadores

### **4. Crear un Test**
- Modo: Simulación
- Rama: Rama A o Rama B
- Tipo: 6 minutos
- PN: 10 bar

### **5. Verificar Pestaña del Test**
- **Presión actual**: Debería mostrar la presión de la rama seleccionada
- **Temperatura**: Debería mostrar la temperatura del fluido
- **Setpoint**: Debería mostrar el setpoint del test
- **Gráfica**: Debería actualizarse en tiempo real
- **Logs**: Deberían aparecer eventos importantes

## ✅ **Estado de Implementación**

- ✅ **PASO 1**: Modificar `renderActiveTest()` para usar datos de sensores
- ✅ **PASO 2**: Modificar `handleSsePayload()` para crear gráfica con datos de sensores
- ✅ **PASO 3**: Simplificar lógica eliminando dependencia de datos del test
- ✅ **PASO 4**: Documentación completada

## 🎯 **Conclusión**

Esta solución es mucho más simple y eficiente porque:
- **Reutiliza datos existentes** que ya funcionan
- **No depende de datos del test** que pueden fallar
- **Es más confiable** porque usa datos de sensores en tiempo real
- **Es más fácil de mantener** porque usa la misma lógica que la pestaña sistema

La pestaña del test ahora debería funcionar correctamente usando los datos de sensores que ya están llegando a la HMI.

