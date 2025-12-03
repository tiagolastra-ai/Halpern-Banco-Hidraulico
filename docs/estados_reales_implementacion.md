# Estados Reales de Rama - Implementación Actual

> **Basado en:** `src/main_simple.py` líneas 547-1376  
> **Fecha:** Enero 2025  
> **Versión:** Implementación Real  

## Resumen

Este documento describe los **estados reales implementados** en el software del banco de pruebas hidráulicas, basado en el análisis del código fuente actual. A diferencia de la documentación teórica anterior, estos estados **existen realmente** en el código y pueden ser debuggeados directamente.

## Estados Implementados

### 📋 **Estados Principales (Flujo Normal)**

#### 1. `starting`
- **Ubicación:** Línea 547
- **Descripción:** Inicialización del ensayo
- **Acciones:**
  - Validar parámetros del ensayo
  - Solicitar acceso al colector
  - Configurar rampa inicial
  - Inicializar variables de control

#### 2. `waiting_for_colector`
- **Ubicación:** Línea 572
- **Descripción:** Esperando acceso al colector
- **Características:**
  - Implementa cola FIFO (`ColectorResourceManager`)
  - Muestra posición en cola
  - No bloquea el sistema
- **Transiciones:**
  - → `pressurizing_ramp` (colector disponible)
  - → `waiting_for_colector` (colector ocupado)

#### 3. `pressurizing_ramp`
- **Ubicación:** Línea 613
- **Descripción:** Presurización inicial del colector
- **Parámetros:**
  - Rampa: 4→20mA en 60 segundos
  - Target: Pe_set del ensayo
  - Timeout: T_rampa_max según tipo
- **Transiciones:**
  - → `fine_tuning` (presión alcanzada)
  - → `error` (timeout rampa)

#### 4. `fine_tuning`
- **Ubicación:** Línea 669
- **Descripción:** Ajuste fino de presión
- **Características:**
  - Control PID activo
  - Banda objetivo: ±2%
  - Verificación de estabilidad
- **Transiciones:**
  - → `holding` (presión estable)
  - → `error` (error de ajuste)

#### 5. `holding`
- **Ubicación:** Línea 726
- **Descripción:** Manteniendo presión estable
- **Acciones:**
  - Presión en banda objetivo
  - Preparación para ensayo
  - Despresurización del colector
- **Transiciones:**
  - → `depressurizing_colector` (listo para ensayo)

#### 6. `depressurizing_colector`
- **Ubicación:** Línea 777
- **Descripción:** Despresurizando colector
- **Parámetros:**
  - Rampa: 20→4mA en 5 segundos
  - Objetivo: P_col < 2.0 bar
- **Transiciones:**
  - → `test_running` (colector despresurizado)

#### 7. `test_running`
- **Ubicación:** Línea 828
- **Descripción:** Ensayo en ejecución
- **Características:**
  - Cronómetro activo (nunca pausa)
  - Monitoreo continuo de presión
  - Detección automática de caídas
  - Represurización automática
  - Log de datos con deadband
- **Transiciones:**
  - → `repressurizing` (caída detectada)
  - → `completing_phase1` (ensayo completado)
  - → `aborting_phase1` (aborto solicitado)

### 🔄 **Estados de Represurización**

#### 8. `repressurizing`
- **Ubicación:** Línea 881
- **Descripción:** Represurización activa
- **Secuencia (2 fases):**
  1. **Fase 1:** Presurizar colector hasta P_rama
  2. **Fase 2:** Llenado simultáneo (colector + rama)
- **Transiciones:**
  - → `waiting_for_colector` (solicitar colector)
  - → `depressurizing_final` (represurización completa)

#### 9. `depressurizing_final`
- **Ubicación:** Línea 1056
- **Descripción:** Despresurización final tras represurización
- **Acciones:**
  - Colector a 4mA
  - P_col < 2.0 bar
  - Liberar colector
- **Transiciones:**
  - → `test_running` (colector despresurizado)

### ✅ **Estados de Finalización (3 Fases)**

#### 10. `completing_phase1`
- **Ubicación:** Línea 1239
- **Descripción:** Fase 1 - Presurizar colector
- **Acciones:**
  - Rampa hasta P_rama actual
  - Equilibrar presiones
  - Preparar apertura de rama

#### 11. `completing_phase2`
- **Ubicación:** Línea 1287
- **Descripción:** Fase 2 - Equilibrar presiones
- **Acciones:**
  - Abrir ON/OFF de rama
  - Equilibrar con colector
  - Verificar estabilidad

#### 12. `completing_phase3`
- **Ubicación:** Línea 1324
- **Descripción:** Fase 3 - Despresurización final
- **Acciones:**
  - Rampa 20→4mA
  - P_col < 0.5 bar
  - Cerrar ON/OFF de rama
  - Limpieza completa

#### 13. `completed_cleanup`
- **Ubicación:** Línea 1376
- **Descripción:** Limpieza final
- **Acciones:**
  - Generar reporte
  - Liberar recursos
  - Rama disponible
  - Status: COMPLETED

### ❌ **Estados de Aborto (3 Fases)**

#### 14. `aborting_phase1`
- **Ubicación:** Línea 1105
- **Descripción:** Fase 1 - Presurizar colector
- **Acciones:**
  - Rampa hasta P_rama actual
  - Equilibrar presiones
  - Preparar apertura de rama

#### 15. `aborting_phase2`
- **Ubicación:** Línea 1153
- **Descripción:** Fase 2 - Equilibrar presiones
- **Acciones:**
  - Abrir ON/OFF de rama
  - Equilibrar con colector
  - Verificar estabilidad

#### 16. `aborting_phase3`
- **Ubicación:** Línea 1190
- **Descripción:** Fase 3 - Despresurización final
- **Acciones:**
  - Rampa 20→4mA
  - P_col < 0.5 bar
  - Cerrar ON/OFF de rama
  - Limpieza completa

#### 17. `aborted_cleanup`
- **Ubicación:** Línea 1234
- **Descripción:** Limpieza tras aborto
- **Acciones:**
  - Generar reporte
  - Liberar recursos
  - Rama disponible
  - Status: ABORTED

### ⚠️ **Estado de Error**

#### 18. `error`
- **Ubicación:** Línea 697
- **Descripción:** Estado de error
- **Causas:**
  - Timeout de rampa
  - Error de ajuste
  - Falla de hardware
- **Acciones:**
  - Requiere intervención manual
  - Limpieza del sistema

## Flujo de Estados

### **Flujo Principal (Normal)**
```
starting → waiting_for_colector → pressurizing_ramp → fine_tuning → holding → depressurizing_colector → test_running
```

### **Flujo de Represurización**
```
test_running → repressurizing → depressurizing_final → test_running
```

### **Flujo de Finalización**
```
test_running → completing_phase1 → completing_phase2 → completing_phase3 → completed_cleanup → starting
```

### **Flujo de Aborto**
```
test_running → aborting_phase1 → aborting_phase2 → aborting_phase3 → aborted_cleanup → starting
```

## Características Clave

### **1. Gestión de Colector**
- **Cola FIFO:** Múltiples ramas pueden solicitar acceso
- **No bloqueante:** Sistema continúa funcionando
- **Posición visible:** Operador ve posición en cola

### **2. Represurización Automática**
- **Sin límite:** Represurización ilimitada
- **2 fases:** Colector + llenado simultáneo
- **Cronómetro activo:** Tiempo nunca se pausa

### **3. Finalización en 3 Fases**
- **Fase 1:** Presurizar colector
- **Fase 2:** Equilibrar presiones
- **Fase 3:** Despresurización final

### **4. Aborto en 3 Fases**
- **Misma secuencia** que finalización
- **Limpieza completa** del sistema
- **Recursos liberados**

## Diferencias con Documentación Teórica

| Aspecto | **Teórico** | **Real** |
|---------|-------------|----------|
| **Estados** | 13 estados ideales | 18 estados implementados |
| **Represurización** | Estado único | Integrada en `test_running` |
| **Finalización** | Estado único | 3 fases separadas |
| **Aborto** | Estado único | 3 fases separadas |
| **Colector** | No documentado | Cola FIFO implementada |
| **Debugging** | Confuso | Directo (estados existen) |

## Ventajas de esta Implementación

1. **✅ Consistencia:** Documentación = Código
2. **✅ Debugging:** Estados reales debuggeables
3. **✅ Mantenimiento:** Un solo lugar para cambios
4. **✅ Precisión:** 100% de precisión
5. **✅ Escalabilidad:** Cola FIFO para múltiples ramas

## Conclusión

Esta documentación refleja el **funcionamiento real** del software implementado. Todos los estados documentados **existen en el código** y pueden ser debuggeados directamente. Esto elimina la confusión entre teoría y práctica, facilitando el mantenimiento y desarrollo futuro del sistema.

