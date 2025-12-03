# Debugging de Líneas Verticales en Gráfica de Tiempo Real

## Problema Identificado

Las líneas verticales no se mostraban en la gráfica de tiempo real para marcar los eventos importantes:
- Inicio del cronómetro cuando se cierra la válvula de la rama
- Inicio de represurización cuando se alcanza el -1.5% del setpoint
- Finalización de represurización cuando se vuelve a cerrar la válvula de la rama

## Cambios Implementados

### 1. Mejoras en el Backend (`src/main_simple.py`)

- **Agregado logging detallado** para debuggear los estados de los tests
- **Verificación de datos enviados** en el payload a la HMI
- **Log de estados críticos** para debugging

```python
# DEBUG: Log de estados de tests para debugging de líneas verticales
if active_tests:
    for test_id, test_info in active_tests.items():
        if test_info.get('state') in ['test_running', 'repressurizing', 'waiting_for_colector']:
            print(f"[DEBUG] Test {test_id}: estado={test_info.get('state')}, wait_purpose={test_info.get('wait_purpose', 'N/A')}")
```

### 2. Mejoras en el Frontend (`src/hmi/static/js/dashboard.js`)

#### A. Logging Detallado de Estados
- **Tracking de cambios de estado** con logging automático
- **Debug de marcadores** para verificar que se crean correctamente
- **Log de líneas verticales** para verificar que se generan

#### B. Detección Mejorada de Eventos
- **Detección robusta de `test_running`** para inicio del cronómetro
- **Detección con fallback** para solicitud de represurización (por estado y por presión)
- **Detección mejorada** de inicio y fin de represurización

#### C. Lógica de Fallback
```javascript
// FALLBACK: Detectar solicitud de represurización por presión
else if (active.state === 'test_running' && !active.repress_requested_time && active.pressure_bar && active.setpoint_bar) {
  const pressureDrop = ((active.setpoint_bar - active.pressure_bar) / active.setpoint_bar) * 100;
  if (pressureDrop > 1.5) { // -1.5% del setpoint
    active.repress_requested_time = currentTime;
    console.log(`[MARCADOR-FALLBACK] Test ${testId} solicita represurización por presión (${pressureDrop.toFixed(1)}%) en:`, new Date(active.repress_requested_time).toLocaleTimeString());
    addLog(active, `Represurización solicitada por caída de presión (${pressureDrop.toFixed(1)}%)`);
  }
}
```

## Eventos Detectados

### 1. Inicio del Cronómetro (Línea Naranja)
- **Estado**: `test_running`
- **Condición**: Primera vez que se detecta este estado
- **Marcador**: `test_started_time`

### 2. Solicitud de Represurización (Línea Púrpura)
- **Estado**: `waiting_for_colector` con `wait_purpose === 'repressurizing'`
- **Fallback**: Caída de presión > 1.5% del setpoint
- **Marcador**: `repress_requested_time`

### 3. Inicio de Represurización (Línea Roja)
- **Estado**: `repressurizing`
- **Condición**: Primera vez que se detecta este estado
- **Marcador**: `repress_started_time`

### 4. Fin de Represurización (Línea Cian)
- **Estado**: `test_running` después de haber estado en `repressurizing`
- **Condición**: Vuelta a `test_running` con `repress_started_time` establecido
- **Marcador**: `repress_completed_time`

## Debugging

### Logs del Backend
```
[DEBUG] Test T-123: estado=test_running, wait_purpose=N/A
[DEBUG] Test T-123: estado=waiting_for_colector, wait_purpose=repressurizing
[DEBUG] Test T-123: estado=repressurizing, wait_purpose=N/A
```

### Logs del Frontend
```
[ESTADO] Test T-123: undefined → test_running (14:30:15)
[MARCADOR] Test T-123 iniciado cronómetro en: 14:30:15
[ESTADO] Test T-123: test_running → waiting_for_colector (14:35:20)
[MARCADOR] Test T-123 solicita represurización en: 14:35:20
[ESTADO] Test T-123: waiting_for_colector → repressurizing (14:35:25)
[MARCADOR] Test T-123 inicia represurización en: 14:35:25
[ESTADO] Test T-123: repressurizing → test_running (14:40:30)
[MARCADOR] Test T-123 completa represurización en: 14:40:30
```

## Verificación

Para verificar que las líneas verticales funcionan:

1. **Abrir la consola del navegador** (F12)
2. **Iniciar un test** en modo simulación
3. **Observar los logs** de estado y marcadores
4. **Verificar que aparezcan las líneas verticales** en la gráfica

## Colores de las Líneas

- **Naranja**: Test Iniciado (cierre de rama)
- **Púrpura**: Repres. Solicitada
- **Rojo**: Repres. Iniciada  
- **Cian**: Repres. Completada

## Próximos Pasos

1. **Probar en modo simulación** con un test real
2. **Verificar que las líneas aparezcan** en la gráfica
3. **Ajustar colores o estilos** si es necesario
4. **Optimizar el logging** para producción


