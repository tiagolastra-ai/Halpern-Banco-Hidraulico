# 🎬 Demo - Hardware Mock con HMI

## 🚀 Cómo Ejecutar la Simulación

### 1. **Instalar dependencias** (si no lo hiciste):
```bash
pip install -r requirements.txt
```

### 2. **Ejecutar la demostración**:
```bash
python -m src.main_simple
```

### 3. **Abrir el navegador**:
```
http://localhost:8000
```

---

## 📊 ¿Qué verás?

### **En la Consola:**
```
======================================================================
BANCO DE PRUEBAS HIDRÁULICO - DEMOSTRACIÓN HARDWARE MOCK
======================================================================

1. Iniciando hardware mock...
   ✓ Simulador físico iniciado

2. Conectando HMI...
   ✓ HMI conectada a datos reales del hardware

3. Iniciando control loop...
   ✓ Control loop iniciado (1 Hz)

4. Iniciando secuencia de demostración...

======================================================================
✓ Sistema listo!
======================================================================

🌐 Abre tu navegador en: http://localhost:8000

📊 Verás:
   - Presión del colector subiendo/bajando
   - Transferencia de presión a ramas A y B
   - Temperatura del fluido
   - Estados de motor y válvulas

⏱️  La demostración durará ~90 segundos

🛑 Presiona Ctrl+C para detener

======================================================================
```

### **En el Navegador:**

Verás un **panel nuevo en la parte superior** con datos en tiempo real:

```
📊 Estado del Hardware (Simulación en Tiempo Real)
┌────────────────────────────────────────────────────────┐
│ Sistema:      SIMULACION                                │
│ Motor:        ON / OFF                                  │
│ Colector:     0.00 bar → 50.25 bar (sube gradualmente) │
│ Rama A:       0.00 bar → 49.80 bar (se llena)         │
│ Rama B:       0.00 bar → 50.10 bar (se llena)         │
│ Temperatura:  25.0°C → 38.5°C (sube con motor ON)     │
│ Válvula Prop: 7.0 mA (81%)                             │
│ Válv. Rama A: CERRADA → ABIERTA → CERRADA             │
│ Válv. Rama B: CERRADA → ABIERTA → CERRADA             │
└────────────────────────────────────────────────────────┘
```

Los valores se actualizan **cada segundo** con datos reales del simulador físico.

---

## 🎭 Secuencia de Demostración

La demo ejecuta automáticamente esta secuencia:

| Tiempo | Acción | Qué Ver en HMI |
|--------|--------|----------------|
| **T+0s** | Sistema iniciado | Motor: OFF, Presiones: 0 bar |
| **T+3s** | Motor ON, válvula proporcional 7mA | Colector: 0→10→20...50 bar |
| **T+23s** | Abrir válvula rama A | P_rama_A: 0→50 bar (transferencia) |
| **T+38s** | Cerrar válvula rama A | P_rama_A: estable ~50 bar (aislada) |
| **T+48s** | Abrir válvula rama B | P_rama_B: 0→50 bar |
| **T+63s** | Cerrar válvula rama B | P_rama_B: estable ~50 bar (aislada) |
| **T+73s** | Válvula proporcional 20mA (despresurizar) | Colector: 50→40→30...0 bar |
| **T+88s** | Motor OFF | Sistema en reposo |

---

## 🔬 Lo que Está Funcionando

### ✅ **Hardware Mock Completo**
- 3 sensores de presión (colector, rama A, rama B)
- 1 sensor de temperatura
- 1 válvula proporcional (4-20 mA)
- 2 válvulas ON/OFF (ramas A y B)
- 1 motor ON/OFF
- **Simulador físico** con física realista

### ✅ **HMI Integrada**
- Panel de estado del hardware en tiempo real
- Actualización por SSE (Server-Sent Events) cada 1s
- Visualización de sensores y actuadores
- CSS con colores y estilo profesional

### ✅ **Control Loop**
- Loop a 1 Hz (1 muestra/segundo)
- Lectura de sensores
- Escritura de actuadores
- Envío de datos a HMI

### ✅ **Simulación Física**
- Presión sube cuando válvula proporcional se cierra
- Presión baja cuando se abre (despresuriza)
- Transferencia de presión colector → ramas
- Temperatura sube con motor ON
- Válvulas aislán ramas (presión se mantiene)

---

## 🧪 Probando el Sistema

### **Test 1: Ver presurización**
```python
# En la consola verás:
[   5] P_col= 10.2bar, P_A=  0.0bar, P_B=  0.0bar, T=26.8°C, Motor=ON
[  10] P_col= 25.6bar, P_A=  0.0bar, P_B=  0.0bar, T=28.4°C, Motor=ON
[  15] P_col= 42.3bar, P_A=  0.0bar, P_B=  0.0bar, T=30.1°C, Motor=ON
[  20] P_col= 50.1bar, P_A=  0.0bar, P_B=  0.0bar, T=31.9°C, Motor=ON
```

### **Test 2: Ver transferencia a rama**
```python
[  25] P_col= 48.3bar, P_A= 15.2bar, P_B=  0.0bar, T=33.2°C, Motor=ON  # Llenando A
[  30] P_col= 45.1bar, P_A= 35.8bar, P_B=  0.0bar, T=34.5°C, Motor=ON
[  35] P_col= 43.5bar, P_A= 49.2bar, P_B=  0.0bar, T=35.8°C, Motor=ON
[  40] P_col= 45.8bar, P_A= 50.3bar, P_B=  0.0bar, T=36.4°C, Motor=ON  # A aislada
```

---

## 🐛 Troubleshooting

### ❌ Error: `ModuleNotFoundError: No module named 'uvicorn'`
```bash
pip install uvicorn fastapi
```

### ❌ Error: `Address already in use: Port 8000`
```bash
# Matar el proceso que usa el puerto 8000
# En Windows:
netstat -ano | findstr :8000
taskkill /PID <PID> /F

# En Linux/Mac:
lsof -ti:8000 | xargs kill -9
```

### ❌ No veo datos en el navegador
1. Verifica que la consola diga "✓ HMI conectada a datos reales del hardware"
2. Abre las DevTools del navegador (F12) y mira la consola
3. Verifica que el SSE esté conectado (debe decir "Conectado" en el header)

---

## 📁 Archivos Creados

```
src/
├── hardware/               ✅ NUEVO
│   ├── __init__.py
│   ├── base.py            # Interfaces abstractas
│   ├── mock_sensors.py    # Sensores simulados
│   ├── mock_actuators.py  # Actuadores simulados
│   └── mock_manager.py    # Manager + simulador físico
│
├── main_simple.py          ✅ NUEVO
│
└── hmi/
    ├── app.py             ✅ MODIFICADO (conecta hardware mock)
    ├── templates/
    │   └── dashboard.html ✅ MODIFICADO (panel hardware)
    └── static/
        ├── css/
        │   └── styles.css ✅ MODIFICADO (CSS panel)
        └── js/
            └── dashboard.js ✅ MODIFICADO (actualiza panel)
```

---

## 🎯 Próximos Pasos

1. ✅ **Hardware Mock** - COMPLETADO
2. ✅ **HMI Integración** - COMPLETADO
3. ⏳ **State Machine** - Pendiente
4. ⏳ **Branch Controllers** - Pendiente
5. ⏳ **Persistencia SQLite** - Pendiente
6. ⏳ **Recovery + Represurización** - Pendiente

---

## 🎊 ¡Felicitaciones!

Has completado la **Fase 1** de implementación:
- ✅ Hardware mock funcionando
- ✅ Simulación física realista
- ✅ HMI mostrando datos en tiempo real
- ✅ Arquitectura de threads (control + HTTP)

**¡Ahora tienes una base sólida para implementar la state machine y el control completo!**

---

**¿Dudas o problemas?** Revisa el código en `src/hardware/mock_manager.py` para ajustar los parámetros de simulación.


