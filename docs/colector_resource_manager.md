# Gestión de Recurso Compartido: Colector

## Visión General

El **Colector** (motor hidráulico + válvula proporcional 4-20mA) es un recurso compartido y exclusivo utilizado por todas las ramas del banco de pruebas. Solo un test puede usar el colector a la vez, por lo que se implementa un sistema de gestión de cola FIFO (First In, First Out).

## Arquitectura

### ColectorResourceManager

Clase ubicada en `src/main_simple.py` (líneas 160-235) que implementa la gestión del acceso al colector.

**Atributos principales:**
- `current_owner`: ID del test que actualmente usa el colector (None si está libre)
- `queue`: Lista FIFO de test_ids esperando acceso
- `last_pressure`: Última presión registrada del colector

**Métodos principales:**
- `request_colector(test_id, purpose)`: Solicita acceso al colector
- `release_colector(test_id)`: Libera el colector y asigna al siguiente en cola
- `is_available_for(test_id)`: Verifica si el colector está disponible para un test
- `has_pending_requests()`: Verifica si hay tests esperando
- `get_queue_position(test_id)`: Retorna la posición del test en cola
- `remove_from_queue(test_id)`: Remueve un test de la cola

### Propósitos

Cuando un test solicita el colector, debe especificar su **propósito** (purpose):

1. **pressurizing**: Presurización inicial del ensayo
2. **repressurizing**: Represurización durante el ensayo (por caída de presión)
3. **completion**: Finalización programada del ensayo
4. **aborting**: Aborto manual del ensayo

El propósito se usa para:
- Trazabilidad en logs
- Renderizado en HMI
- Clasificación de eventos en BD

## Flujo de Estado Obligatorio

**REGLA FUNDAMENTAL:** Todos los tests que requieren el colector DEBEN pasar por el estado `WAITING_FOR_COLECTOR`, independientemente de si el colector está libre o ocupado.

### Ciclo de Vida Completo

```
1. Test solicita colector → request_colector(test_id, purpose)
   ↓
2. Si colector libre: se asigna automáticamente
   Si colector ocupado: se agrega a cola
   ↓
3. Test entra a estado WAITING_FOR_COLECTOR
   ↓
4. Cada iteración del loop (~200ms):
   - Verifica is_available_for(test_id)
   - Si True: sale de espera según purpose
   - Si False: continúa esperando (log cada 10s)
   ↓
5. Cuando otro test libera el colector:
   - release_colector() asigna automáticamente al siguiente
   ↓
6. Test detecta acceso → transición según purpose:
   - purpose='pressurizing' → PRESSURIZING
   - purpose='repressurizing' → REPRESSURIZING
   - purpose='completion' → COMPLETING_PHASE1
   - purpose='aborting' → ABORTING_PHASE1
   ↓
7. Al finalizar proceso completo (despresurización):
   - release_colector() libera el recurso
   - Siguiente test en cola obtiene acceso automático
```

### Puntos Críticos de Liberación

El colector se libera ÚNICAMENTE en estos momentos:

1. **Despresurización inicial** (contexto 'initial'): Después de presurizar, ajuste fino, holding y despresurizar colector → pasar a TEST_RUNNING
2. **Despresurización final** (contexto 'completion'): Después de secuencia completa de finalización → pasar a COMPLETED_CLEANUP
3. **Despresurización abort** (contexto 'abort'): Después de secuencia completa de aborto → pasar a ABORTED_CLEANUP
4. **Despresurización after_repress** (contexto 'after_repress'): Después de represurización completa → pasar a TEST_RUNNING

**Importante:** El colector NO se libera durante:
- Presurización inicial
- Fine tuning
- Holding
- Represurización (fase 1 o 2)
- Secuencia de completion (fase 1 o 2)
- Secuencia de abort (fase 1 o 2)

## Diagramas de Secuencia

### Caso 1: Test Único (Colector Libre)

```
Test1: STARTING
       ↓
       request_colector('pressurizing')
       ↓ (colector libre → asignado)
       WAITING_FOR_COLECTOR
       ↓ (is_available_for = True)
       PRESSURIZING → FINE_TUNING → HOLDING
       ↓
       DEPRESSURIZING_COLECTOR (initial)
       ↓
       release_colector()
       ↓
       TEST_RUNNING

ColectorManager: current_owner = Test1
```

### Caso 2: Dos Tests Concurrentes

```
Tiempo t1:
Test1: STARTING
       ↓
       request_colector('pressurizing')
       ↓ (colector libre → asignado)
       current_owner = Test1
       WAITING_FOR_COLECTOR
       ↓ (inmediatamente is_available_for = True)
       PRESSURIZING...

Tiempo t2 (Test1 en PRESURIZING):
Test2: STARTING
       ↓
       request_colector('pressurizing')
       ↓ (colector ocupado → agrega a cola)
       queue = [Test2]
       WAITING_FOR_COLECTOR
       ↓ (esperando...)
       [Log cada 10s: "Esperando colector (posición 1)"]

Tiempo t3 (Test1 libera):
Test1: DEPRESSURIZING_COLECTOR completado
       ↓
       release_colector()
       ↓
       current_owner = None
       → Asignar siguiente de cola automáticamente
       current_owner = Test2
       ↓
       Test2 detecta: is_available_for(Test2) = True
       Test2: WAITING_FOR_COLECTOR → PRESSURIZING
```

### Caso 3: Tres Tests con Diferentes Propósitos

```
Tiempo t1: Test1 en TEST_RUNNING (es owner del colector)
Tiempo t2: Test1 detecta caída > 1.5%
           → request_colector('repressurizing')
           → WAITING_FOR_COLECTOR (sigue siendo owner)
           → REPRESSURIZING
           
Tiempo t3: Test2 en STARTING
           → request_colector('pressurizing')
           → queue = [Test2]
           → WAITING_FOR_COLECTOR (esperando)

Tiempo t4: Test3 recibe comando ABORT
           → request_colector('aborting')
           → queue = [Test2, Test3]
           → WAITING_FOR_COLECTOR (esperando)

Tiempo t5: Test1 libera colector
           → release_colector()
           → Test2 obtiene acceso (FIFO)
           → Test2: WAITING_FOR_COLECTOR → PRESSURIZING

Tiempo t6: Test2 libera colector
           → release_colector()
           → Test3 obtiene acceso
           → Test3: WAITING_FOR_COLECTOR → ABORTING_PHASE1
```

## Trazabilidad y Eventos

### Eventos Guardados en BD

Se guardan eventos para trazabilidad completa:

1. **waiting_for_colector_enter**:
   - Descripción: "Esperando colector - propósito: {purpose}, posición: {N}"
   - Timestamp: momento de entrada
   - Presión: presión actual

2. **waiting_for_colector_exit**:
   - Descripción: "Colector obtenido - propósito: {purpose}, tiempo espera: {X}s"
   - Timestamp: momento de salida
   - Presión: presión actual

### Ejemplo de Consulta SQL

```sql
SELECT timestamp, event_type, description 
FROM events 
WHERE test_id = 'T-20250123-143022-Juan_Perez' 
  AND event_type LIKE 'waiting_for_colector%'
ORDER BY timestamp;
```

**Resultado esperado:**
```
2025-01-23 14:30:22 | waiting_for_colector_enter | Esperando colector - propósito: pressurizing, posición: 0
2025-01-23 14:30:22 | waiting_for_colector_exit  | Colector obtenido - propósito: pressurizing, tiempo espera: 0.2s
2025-01-23 14:36:50 | waiting_for_colector_enter | Esperando colector - propósito: repressurizing, posición: 1
2025-01-23 14:36:55 | waiting_for_colector_exit  | Colector obtenido - propósito: repressurizing, tiempo espera: 5.0s
```

## Visualización en HMI

### Indicador de Estado

El estado `WAITING_FOR_COLECTOR` se muestra en la HMI como:

- **Texto**: `{Acción} (en espera)` donde Acción depende del purpose:
  - `Presurizando (en espera)`
  - `Represurizando (en espera)`
  - `Finalizando (en espera)`
  - `Abortando (en espera)`

- **Estilo visual**: Badge amarillo con borde naranja (CSS: `.state-waiting`)

### Logs en Tiempo Real

Cada 10 segundos se registra:
```
[WAIT] T-20250123-143022-Juan_Perez: Esperando colector (30s, posición 2)
```

## Ventajas de esta Arquitectura

1. **Trazabilidad completa**: Cada proceso que usa el colector deja rastro en BD
2. **Gestión consistente**: Todos los tests siguen el mismo patrón
3. **Visualización clara**: Usuario siempre sabe si el test está esperando
4. **Debugging facilitado**: Eventos permiten reconstruir toda la secuencia
5. **Escalabilidad**: Funciona con N tests en paralelo
6. **Sin race conditions**: FIFO garantiza orden determinista

## Consideraciones de Rendimiento

- Frecuencia de verificación: ~5 Hz (cada 200ms)
- Latencia de asignación: máximo 1 ciclo (200ms) después de liberar
- Sin locks o semáforos: implementación basada en loop de control
- Logs optimizados: solo cada 10s durante espera

## Futuras Mejoras

Posibles extensiones consideradas:
- Prioridades: abort > completion > repressurizing > pressurizing
- Timeout configurables: máx tiempo espera por propósito
- Estadísticas: tiempo promedio de espera por tipo de operación
- Alertas: notificaciones si espera > umbral














