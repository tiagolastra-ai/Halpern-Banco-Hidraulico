# Controladores de Presión - Banco Hidráulico

Este directorio contiene dos estrategias de control para la presión del colector:

## 📊 Comparación de Controladores

| Característica | **SimpleColectorController** | **PIController** |
|----------------|------------------------------|------------------|
| **Recomendado** | ✅ **SÍ** | ⚠️ Avanzado |
| **Complejidad** | Baja (100 líneas) | Alta (500 líneas) |
| **Sintonización** | No requiere | Requiere ajuste empírico |
| **Precisión** | ±0.5 bar | ±0.1 bar |
| **Tiempo estabilización** | 30-60s | 15-30s |
| **Mantenimiento** | Fácil | Complejo |
| **Robustez** | Alta | Media |

---

## ✅ Control Simple (RECOMENDADO)

### Cuándo usar:
- ✅ **Presurización de colector** (COLECTOR state)
- ✅ **Represurización** de ramas
- ✅ **Recovery** post-blackout
- ✅ Aplicaciones donde el objetivo es **alcanzar** presión, no **mantenerla continuamente**

### Cómo funciona:
```python
from src.controllers import create_simple_controller

# Crear controlador
controller = create_simple_controller()

# Presurizar colector para represurización
success, msg = controller.pressurize_colector(
    target_pressure=50.0,  # Pe_set en bar
    read_pressure_func=read_sensor_colector,
    write_valve_func=write_valve_proportional,
    motor_on_func=turn_motor_on,
    use_precharge=True  # Compensa caída al abrir ON/OFF
)

if success:
    # Colector listo, abrir válvula ON/OFF rama
    open_onoff_valve(rama_id)
    time.sleep(10)  # Llenar rama
    close_onoff_valve(rama_id)  # Aislar rama
```

### Calibración:
El controlador usa una tabla `VALVE_PRESSURE_MAP` en `config.py`:
```python
VALVE_PRESSURE_MAP = {
    0: 20.0,    # 0 bar → 20mA (abierta)
    10: 16.0,   # 10 bar → 16mA
    20: 14.0,   # 20 bar → 14mA
    30: 12.0,   # 30 bar → 12mA
    40: 10.0,   # 40 bar → 10mA
    50: 7.0,    # 50 bar → 7mA
    60: 5.0,    # 60 bar → 5mA
    100: 4.0    # >60 bar → 4mA (cerrada)
}
```

**⚠️ IMPORTANTE:** Estos valores son **aproximados** y deben calibrarse empíricamente:

1. **Prueba manual:**
   ```python
   # Enviar comando y medir presión resultante
   write_valve(10.0)  # mA
   time.sleep(30)  # Esperar estabilización
   pressure = read_pressure()
   print(f"10mA → {pressure:.2f}bar")
   ```

2. **Repetir para varios puntos** (0, 10, 20, 30, 40, 50, 60 bar)

3. **Actualizar tabla en `config.py`**

4. **(Opcional) Calibrar en runtime:**
   ```python
   controller.calibrate_point(pressure=45.0, valve_command=9.5)
   ```

### Ventajas:
- ✅ **Sin sintonización** de ganancias Kp, Ki
- ✅ **Comportamiento predecible**
- ✅ **Fácil de debugear** (solo lookup + interpolación)
- ✅ **Suficiente precisión** (±0.5 bar es aceptable)

### Limitaciones:
- ⚠️ Overshoot moderado (2-5%)
- ⚠️ Tiempo estabilización un poco más lento que PI
- ⚠️ Requiere calibración inicial de la tabla

---

## ⚙️ Control PI (AVANZADO)

### Cuándo usar:
- ⚠️ **Tracking continuo** de presión variable
- ⚠️ Necesidad de **precisión muy alta** (±0.1 bar)
- ⚠️ Compensación de **perturbaciones frecuentes**
- ⚠️ **Mantenimiento activo** durante horas

> **NOTA:** Para este banco, el control PI **NO ES NECESARIO** porque:
> - Las ramas se **aislan** físicamente (ON/OFF cerradas)
> - No hay tracking continuo durante el ensayo (SUPV)
> - Solo necesitas **alcanzar** presión, no mantenerla activamente

### Cómo funciona (si decides usarlo):
```python
from src.controllers import create_pi_controller
from src.config import PI_CONTROL_ENABLED

# Habilitar en config.py primero
# PI_CONTROL_ENABLED = True

pi = create_pi_controller(mode='colector', setpoint=50.0)

# Cada ciclo de control (1 Hz)
p_actual = read_pressure()
valve_cmd = pi.update(p_actual, dt=1.0)
write_valve(valve_cmd)
```

### Sintonización:
Las ganancias deben ajustarse empíricamente:

1. **Método conservador (recomendado):**
   - Empezar con `Kp=0.5, Ki=0`
   - Observar respuesta, aumentar Kp hasta tiempo aceptable
   - Agregar Ki gradualmente (empezar con `Ki=Kp/10`)

2. **Método Ziegler-Nichols:**
   - Ver documentación en `pi_controller.py`

3. **Actualizar en `config.py`:**
   ```python
   PI_KP_COLECTOR = 0.8  # Ajustado
   PI_KI_COLECTOR = 0.1  # Ajustado
   ```

### Ventajas:
- ✅ Precisión alta (±0.1 bar)
- ✅ Sin offset en estado estacionario
- ✅ Compensa perturbaciones automáticamente

### Desventajas:
- ❌ Requiere sintonización (2-3 días)
- ❌ Más complejo de debugear
- ❌ **Overkill para este sistema**

---

## 🎯 Recomendación Final

**Para el banco de pruebas hidráulico:**

### ✅ USA `SimpleColectorController`

**Razones:**
1. El sistema **NO necesita tracking continuo** (ramas se aislan)
2. Objetivo es **alcanzar presión**, no mantenerla activamente
3. Tolerancia de ±0.5 bar es **suficiente**
4. **Más robusto** y fácil de mantener
5. **Sin sintonización** compleja

### ⚠️ USA `PIController` SOLO SI:
- Cambias la arquitectura y necesitas control continuo
- Requieres precisión < ±0.2 bar
- Tienes tiempo para sintonizar y validar (3-5 días)

---

## 📝 Configuración en `config.py`

```python
# Estrategia de control (cambiar aquí)
PRESSURE_CONTROL_STRATEGY = 'simple'  # 'simple' o 'pi'

# Habilitar control PI
PI_CONTROL_ENABLED = False  # True para usar PI
```

---

## 🧪 Testing

### Test del controlador simple:
```bash
python src/controllers/simple_controller.py
```

### Test del controlador PI:
```bash
python src/controllers/pi_controller.py
```

---

## 📚 Referencias

- `config.py`: Todas las constantes configurables
- `simple_controller.py`: Implementación control simple
- `pi_controller.py`: Implementación control PI
- `docs/state_machine_banco_de_prueba_v_2.md`: Arquitectura completa

---

**Última actualización:** Octubre 2024  
**Versión:** 1.0


