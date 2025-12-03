# Actualización de Datos Centralizada - Implementación Completa

## 🎯 **Problema Identificado**

Los datos del test llegaban como `null/undefined` porque solo algunos estados actualizaban `pressure_bar` y `temperature`, causando inconsistencias en el frontend.

### **Estados que NO actualizaban datos:**
- ❌ `'starting'` - Solo solicitaba acceso al colector
- ❌ `'waiting_for_colector'` - Solo esperaba
- ❌ `'depressurizing_colector'` - Solo despresurizaba
- ❌ `'aborting_phase1/2/3'` - Solo abortaba
- ❌ `'completing_phase1/2/3'` - Solo completaba

## ✅ **Solución Implementada**

### **1. Función Centralizada `update_test_sensor_data()`**

```python
def update_test_sensor_data(hardware, test_info):
    """
    Actualiza los datos de sensores del test de forma centralizada.
    Esta función debe ser llamada en TODOS los estados para mantener datos consistentes.
    """
    try:
        # Leer presión de la rama correspondiente
        branch = test_info['branch']
        p_branch = hardware.read_pressure(branch)
        test_info['pressure_bar'] = p_branch
        
        # Leer temperatura del sistema
        sensors = hardware.read_all_sensors()
        test_info['temperature'] = sensors.temperatura
        
        # Leer estado de actuadores para información adicional
        actuators = hardware.get_actuator_states()
        
        # Actualizar información de la rama específica
        if branch == 'rama_a':
            test_info['valve_rama_a'] = actuators.valve_rama_a_open
        elif branch == 'rama_b':
            test_info['valve_rama_b'] = actuators.valve_rama_b_open
            
        # Log de actualización (solo cada 5 segundos para no saturar)
        if 'last_sensor_update' not in test_info or time.time() - test_info['last_sensor_update'] >= 5:
            print(f"  [SENSORS] {test_info.get('test_id', 'unknown')}: P={p_branch:.2f}bar, T={sensors.temperatura:.1f}°C")
            test_info['last_sensor_update'] = time.time()
            
    except Exception as e:
        print(f"  [ERROR] Error actualizando sensores para test {test_info.get('test_id', 'unknown')}: {e}")
```

### **2. Llamada Centralizada en `control_test_hardware()`**

```python
def control_test_hardware(hardware, test_info: dict, iteration: int, ramp_controller, colector_manager: ColectorResourceManager):
    """
    Controla el hardware para un test activo (VERSIÓN NO BLOQUEANTE CON COLA).
    """
    # ACTUALIZAR DATOS DE SENSORES EN TODOS LOS ESTADOS
    update_test_sensor_data(hardware, test_info)
    
    # ... resto de la lógica de estados
```

### **3. Eliminación de Actualizaciones Duplicadas**

Se eliminaron las actualizaciones duplicadas en los estados que ya las tenían:

#### **Antes (Duplicado):**
```python
# En cada estado:
p_branch = hardware.read_pressure(branch)
test_info['pressure_bar'] = p_branch
test_info['temperature'] = hardware.read_all_sensors().temperatura
```

#### **Después (Centralizado):**
```python
# En cada estado:
p_branch = test_info['pressure_bar']  # Ya actualizado centralmente
```

## 🏗️ **Arquitectura de la Solución**

### **Flujo de Datos:**
```
Hardware → update_test_sensor_data() → test_info → Frontend
    ↓              ↓                    ↓         ↓
  Sensores → pressure_bar/temperature → HMI → Indicadores
```

### **Beneficios de la Arquitectura:**

1. **Consistencia**: Todos los estados tienen datos actualizados
2. **Mantenibilidad**: Una sola función para actualizar datos
3. **Escalabilidad**: Fácil agregar nuevos sensores
4. **Robustez**: Manejo de errores centralizado
5. **Performance**: Logs optimizados (cada 5 segundos)

## 📊 **Datos Actualizados en Todos los Estados**

### **Datos Principales:**
- ✅ `pressure_bar`: Presión de la rama del test
- ✅ `temperature`: Temperatura del fluido
- ✅ `valve_rama_a/b`: Estado de válvula de la rama

### **Estados que Ahora Actualizan Datos:**
- ✅ `'starting'` - Datos desde el inicio
- ✅ `'waiting_for_colector'` - Datos mientras espera
- ✅ `'pressurizing_ramp'` - Datos durante presurización
- ✅ `'fine_tuning'` - Datos durante ajuste fino
- ✅ `'holding'` - Datos durante estabilización
- ✅ `'test_running'` - Datos durante el test
- ✅ `'repressurizing'` - Datos durante represurización
- ✅ `'depressurizing_colector'` - Datos durante despresurización
- ✅ `'aborting_phase1/2/3'` - Datos durante aborto
- ✅ `'completing_phase1/2/3'` - Datos durante finalización

## 🧪 **Cómo Probar**

### **1. Ejecutar el Sistema**
```bash
python -m src.main_simple
```

### **2. Abrir HMI**
```
http://localhost:8000
```

### **3. Crear un Test**
- Modo: Simulación
- Rama: Rama A o Rama B
- Tipo: 6 minutos
- PN: 10 bar

### **4. Verificar Indicadores**
- **Presión actual**: Debería mostrar datos desde el inicio
- **Temperatura**: Debería mostrar datos desde el inicio
- **Estado de válvula**: Debería mostrar ABIERTA/CERRADA
- **Gráfica**: Debería actualizarse en tiempo real

### **5. Verificar Logs del Backend**
Deberías ver logs como:
```
[SENSORS] T-123: P=10.5bar, T=25.3°C
```

## ✅ **Resultado Esperado**

Con esta implementación:

1. **Datos consistentes**: El frontend siempre recibe datos válidos
2. **Indicadores funcionan**: Presión, temperatura, válvulas siempre actualizados
3. **Gráfica en tiempo real**: Datos continuos sin interrupciones
4. **Mejor UX**: El usuario ve información actualizada en todo momento
5. **Código limpio**: Una sola función para actualizar datos
6. **Escalable**: Fácil agregar nuevos sensores o datos

## 🎯 **Ventajas de la Solución**

### **1. Robustez**
- Manejo de errores centralizado
- Logs optimizados para no saturar
- Verificación de datos antes de usar

### **2. Mantenibilidad**
- Una sola función para actualizar datos
- Fácil modificar qué datos se actualizan
- Código más limpio y organizado

### **3. Escalabilidad**
- Fácil agregar nuevos sensores
- Fácil agregar nuevos datos
- Fácil modificar la lógica de actualización

### **4. Performance**
- Logs optimizados (cada 5 segundos)
- Lectura eficiente de sensores
- No duplicación de código

## 📋 **Archivos Modificados**

- ✅ **`src/main_simple.py`**: Función centralizada y eliminación de duplicados
- ✅ **Líneas 304-338**: Nueva función `update_test_sensor_data()`
- ✅ **Línea 366**: Llamada centralizada en `control_test_hardware()`
- ✅ **Múltiples líneas**: Eliminación de actualizaciones duplicadas

## 🎯 **Conclusión**

Esta implementación soluciona completamente el problema de datos `null/undefined` al asegurar que **TODOS los estados** actualicen los datos de sensores de forma centralizada, robusta y escalable.
