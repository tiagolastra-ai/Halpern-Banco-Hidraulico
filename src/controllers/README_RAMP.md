# RampController - Controlador de Rampa Temporal

## Descripción

El `RampController` es un controlador simple y predecible basado en rampa temporal para alcanzar presión objetivo en el colector. A diferencia del controlador PI, no requiere sintonización de ganancias y es más fácil de debugear.

## Ventajas vs PI

✅ **Más Simple**: ~400 líneas vs ~600 del PI  
✅ **Predecible**: Rampa lineal, fácil de entender y debugear  
✅ **Sin Sintonización**: No requiere ajustar Kp/Ki  
✅ **Auto-corrección**: Si se pasa del setpoint, ajusta automáticamente  
✅ **Suave**: Rampa gradual evita golpes de ariete  
✅ **Robusto**: Maneja timeout, errores, fugas

## Funcionamiento

### Fase 1: RAMP_UP (Rampa de Cierre)

- **Duración**: 0-60 segundos (configurable)
- **Acción**: Cerrar válvula linealmente 4mA → 20mA
- **Velocidad**: 0.267 mA/s (16mA en 60s)
- **Monitoreo**: Chequear presión cada 0.5s
- **Condición de salida**: P >= Setpoint - tolerancia

```
Válvula:  4mA ──────────────────────────────────────────────> 20mA
          (abierta)                                          (cerrada)
Presión:  0bar ────────────────────────────────────────────> 47bar
          |                                                  |
          t=0s                                               t=60s
```

### Fase 2: FINE_TUNE (Ajuste Fino)

- **Duración**: 3-5 segundos típicamente
- **Si P > SP+tolerancia**: Abrir válvula -0.5mA (reducir presión)
- **Si P < SP-tolerancia**: Cerrar válvula +0.5mA (aumentar presión)
- **Máximo intentos**: 10 ajustes
- **Condición de salida**: En banda (±tolerancia)

### Fase 3: HOLDING (Mantener)

- **Duración**: 3 segundos mínimo
- **Acción**: Mantener válvula fija
- **Monitoreo**: Verificar que permanece en banda
- **Condición de salida**: Estable durante 3s → Éxito

## Uso Básico

```python
from src.controllers import create_ramp_controller

# Crear controlador
controller = create_ramp_controller(ramp_duration=60.0)

# Presurizar
success, msg = controller.pressurize(
    target_pressure=47.0,  # bar
    read_pressure_func=hardware.read_pressure,
    write_valve_func=hardware.set_valve,
    motor_on_func=hardware.set_motor
)

if success:
    print(f"✅ Presurización exitosa: {msg}")
else:
    print(f"❌ Error: {msg}")
```

## Parámetros de Configuración

| Parámetro | Default | Descripción |
|-----------|---------|-------------|
| `ramp_duration` | 90.0s | Tiempo total de rampa 4→20mA (cambiado a 90s) |
| `check_interval` | 0.5s | Intervalo de chequeo de presión durante rampa |
| `tolerance` | 0.3 bar | Tolerancia ±bar para "en banda" |
| `stabilization_time` | 3.0s | Tiempo mínimo estable antes de completar |
| `fine_tune_step` | None | Paso de ajuste fino en mA (None=auto: 1s de rampa ≈0.178mA) |
| `fine_tune_check_interval` | 3.0s | Intervalo de chequeo durante fine-tune |
| `max_fine_tune_iterations` | 10 | Máximo intentos de ajuste fino |

## Ejemplo de Log

```
2024-10-21 15:30:00 - ramp_controller - INFO - Iniciando presurización rampa a 47.00bar
2024-10-21 15:30:00 - ramp_controller - INFO - Motor encendido
2024-10-21 15:30:00 - ramp_controller - INFO - Válvula inicial: 4.0mA (abierta, segura)
2024-10-21 15:30:03 - ramp_controller - INFO - [RAMP] t=0.0s, P=0.00bar (target=47.00), valve=4.0mA, err=+47.00bar
2024-10-21 15:30:05 - ramp_controller - INFO - [RAMP] t=2.5s, P=3.20bar (target=47.00), valve=4.7mA, err=+43.80bar
2024-10-21 15:30:10 - ramp_controller - INFO - [RAMP] t=7.5s, P=12.40bar (target=47.00), valve=6.0mA, err=+34.60bar
...
2024-10-21 15:30:45 - ramp_controller - INFO - [RAMP] t=42.0s, P=46.80bar (target=47.00), valve=15.2mA, err=+0.20bar
2024-10-21 15:30:46 - ramp_controller - INFO - ✓ Alcanzó setpoint: P=47.10bar, valve=15.5mA → FINE_TUNE
2024-10-21 15:30:47 - ramp_controller - INFO - [FINE] P=47.25bar, err=-0.25bar → abrir valve a 15.0mA (-0.5mA)
2024-10-21 15:30:49 - ramp_controller - INFO - ✓ En banda: P=47.05bar (±0.30bar) → HOLDING
2024-10-21 15:30:52 - ramp_controller - INFO - ✅ Presurización completada: P=47.08bar (target=47.00bar), valve=15.0mA, tiempo=49.2s
```

## Ventajas de Seguridad

### Fail-Safe ante Blackout

- Válvula en **4mA** (abierta) al inicio
- Ante pérdida de energía → DAC se resetea → 4mA
- Sistema **despresuriza automáticamente** → ✅ SEGURO

### Detección de Problemas

- **Fuga crítica**: Si rampa completa y P << target → Error
- **Bomba insuficiente**: Si no alcanza presión → Warning
- **Inestabilidad**: Si sale de banda en HOLDING → Vuelve a FINE_TUNE

## Comparación con PI

| Aspecto | RampController | PIController |
|---------|----------------|--------------|
| **Complejidad** | ~400 líneas | ~600 líneas |
| **Sintonización** | No requiere | Requiere Kp, Ki |
| **Comportamiento** | Predecible | Depende de ganancias |
| **Debugging** | Fácil (log por fases) | Complejo (términos P, I) |
| **Tiempo a setpoint** | ~40-50s (60s rampa) | Variable (20-60s) |
| **Overshoot** | Mínimo (auto-ajuste) | Puede ocurrir |
| **Uso CPU** | Bajo | Medio |

## Casos de Uso Recomendados

✅ **Presurización Inicial**: Llenar colector/rama desde 0 bar  
✅ **Represurización**: Recuperar presión tras caída  
✅ **Pruebas**: Comportamiento predecible para testing  
✅ **Producción**: Simple, robusto, fácil de mantener  

⚠️ **No recomendado para**:  
- Control continuo en tiempo real (mejor PI)
- Tracking de setpoint variable (mejor PI)

## Estados del Controlador

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> RAMP_UP: pressurize()
    RAMP_UP --> FINE_TUNE: P >= target
    RAMP_UP --> TIMEOUT: timeout
    FINE_TUNE --> HOLDING: en banda
    FINE_TUNE --> TIMEOUT: max iteraciones
    HOLDING --> COMPLETE: estable 3s
    HOLDING --> FINE_TUNE: sale de banda
    COMPLETE --> [*]
    TIMEOUT --> [*]
    ERROR --> [*]
```

## Troubleshooting

### Problema: No alcanza presión

**Síntomas**: Rampa completa pero P << target  
**Causas posibles**:
- Fuga en rama
- Bomba/motor insuficiente
- Válvula proporcional no cierra correctamente

**Solución**:
1. Verificar fugas con test de aislamiento
2. Comprobar presión máxima de bomba
3. Calibrar válvula proporcional

### Problema: Oscilaciones en HOLDING

**Síntomas**: Entra y sale de banda repetidamente  
**Causas posibles**:
- Tolerancia muy estricta
- Ruido en sensor de presión
- `fine_tune_step` muy grande

**Solución**:
```python
controller = RampController(
    tolerance=0.5,        # Aumentar de 0.3 a 0.5
    fine_tune_step=0.2    # Reducir de 0.5 a 0.2
)
```

### Problema: Rampa muy lenta

**Síntomas**: Toma >60s alcanzar presión  
**Causas posibles**:
- `ramp_duration` muy largo
- Presión objetivo muy alta

**Solución**:
```python
controller = RampController(
    ramp_duration=40.0    # Reducir de 60 a 40s
)
```

## Futuros Mejoramientos

- [ ] Rampa adaptativa (velocidad según error)
- [ ] Detección de fugas durante rampa
- [ ] Modo fast-ramp para presiones bajas (<20 bar)
- [ ] Auto-calibración de velocidad óptima
- [ ] Integración con histórico para ML

---

**Autor**: Sistema de Control Banco Halpern  
**Versión**: 2.0  
**Fecha**: Octubre 2024

