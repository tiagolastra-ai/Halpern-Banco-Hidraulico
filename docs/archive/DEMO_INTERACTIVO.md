# 🎬 Simulación Interactiva - Hardware Mock + HMI

## 🚀 Inicio Rápido

### **1. Ejecutar el sistema:**
```bash
python -m src.main_simple
```

### **2. Abrir navegador:**
```
http://localhost:8000
```

---

## 📋 Guía Paso a Paso

### **Paso 1: Sistema Iniciado**

Verás la HMI con **1 pestaña inicial**:
- **🖥️ Sistema** - Estado del hardware en tiempo real

```
Sistema: SIMULACION
Motor: OFF
Colector: 0.00 bar
Rama A: 0.00 bar
Rama B: 0.00 bar
Temperatura fluido: 25.0 °C
Válvula Prop: 4.0 mA (0%)
Válv. ON/OFF Rama A: CERRADA
Válv. ON/OFF Rama B: CERRADA
```

---

### **Paso 2: Crear Nuevo Test**

1. Haz clic en **"Nuevo Test"**
2. **IMPORTANTE:** Primero selecciona el **Modo de ejecución**
3. Completa el formulario:

```
┌─────────────────────────────────────────┐
│ Operario: [Tu nombre]                   │
│ Modo: [Simulación] ⬅️ SELECCIONA PRIMERO │
│ Rama: [Rama A / Rama B] ⬅️ AHORA ELIGE │
│ Tipo: [6 minutos]                       │
│ PN: [10] bar                            │
│                                          │
│ ✓ Checklist (marcar las 4)             │
│ ✓ Purgado de aire                      │
│ ✓ Válvulas verificadas                 │
│ ✓ Probeta montada                      │
│ ✓ EPP colocado                         │
│                                          │
│ [Iniciar Test]                          │
└─────────────────────────────────────────┘
```

**⚠️ IMPORTANTE:** 
- **Todas las ramas están visibles** en el selector (Rama 1-8, Rama A, Rama B)
- Al seleccionar **"Simulación"**, se **habilitan** solo Rama A y Rama B (ramas 1-8 se deshabilitan)
- Al seleccionar **"Automático" o "Manual"**, se **habilitan** solo ramas 1-8 (Rama A y B se deshabilitan)

---

### **Paso 3: Observar la Simulación**

Al hacer clic en "Iniciar Test", verás aparecer una **nueva pestaña** con el test:

```
Pestañas visibles:
├── 🖥️ Sistema
└── T-1729... · Rama rama_a  ⬅️ NUEVA
```

Haz clic en la pestaña del test para ver:

#### **📊 Indicadores (se actualizan cada 1s):**
```
┌────────────────────────────────────┐
│ Presión actual:    0.00 → 47.50 bar │ ⬅️ Datos del hardware mock
│ Presión setpoint: 47.00 bar         │
│ Temperatura fluido: 25.0 → 35.5 °C  │ ⬅️ Sube con motor ON
│ Modo: Simulación                    │
└────────────────────────────────────┘
```

#### **📈 Gráfica en Tiempo Real:**
- Eje X: Tiempo (segundos)
- Eje Y: Presión (bar) **auto-ajustado a ±15% del setpoint**
- Línea azul: Presión actual (datos reales del sensor)
- Línea verde punteada: Setpoint

La gráfica se ve **más detallada** porque el eje Y está centrado en el setpoint (ej: 40-55 bar en lugar de 0-100 bar).

---

## 🎯 Secuencia que Observarás

| Tiempo | Pestaña Sistema | Pestaña Test Rama A | Qué Pasa |
|--------|-----------------|---------------------|----------|
| **T+0s** | Motor: OFF<br>Colector: 0 bar | Presión: 0 bar | Sistema en reposo |
| **T+1s** | Motor: **ON** ⚡<br>Colector: 0→5 bar | Presión: 0 bar | **Motor arranca!** |
| **T+5s** | Colector: 5→15 bar | Presión: 0 bar | Colector presurizando |
| **T+10s** | Colector: 15→30 bar | Presión: 0 bar | Colector subiendo |
| **T+15s** | Colector: 30→45 bar | Presión: 0 bar | Casi listo |
| **T+20s** | Colector: 45→48 bar<br>Válv. Rama A: **ABIERTA** | Presión: 0→20 bar | **Llenando Rama A!** |
| **T+25s** | Colector: 48→45 bar<br>Válv. Rama A: ABIERTA | Presión: 20→40 bar | Transferencia activa |
| **T+30s** | Colector: 45 bar<br>Válv. Rama A: **CERRADA** | Presión: 40→47 bar | **Rama aislada!** |
| **T+35s** | Motor: ON<br>Colector: 45 bar | Presión: **47.2 bar** ✓ | **Ensayo en curso** |

---

## 🎨 Características Implementadas

### ✅ **1. Pestaña Sistema Independiente**
- Siempre visible
- Muestra **todo** el hardware (colector, ambas ramas, motor, válvulas, temperatura)
- No se replica en las pestañas de rama

### ✅ **2. Selector de Rama Inteligente**
- **Modo Normal/Manual:** Muestra ramas 1-8
- **Modo Simulación:** Muestra solo Rama A y Rama B

### ✅ **3. Datos en Tiempo Real**
Cuando un test está en modo simulación:
- **Presión actual:** Del sensor de la rama (hardware mock)
- **Setpoint:** Del test configurado
- **Temperatura:** Del sensor de temperatura (hardware mock)
- **Gráfica:** Se alimenta con datos reales cada 1s

### ✅ **4. Gráfica Auto-Ajustada**
- Eje Y centrado en ±15% del setpoint
- Ej: Si setpoint=50bar → rango 42.5-57.5 bar
- **Mucho más detallada** que 0-100 bar

### ✅ **5. Control Automático**
Al crear un test, el sistema automáticamente:
1. Enciende el motor
2. Presuriza el colector a Pe×1.015
3. Abre la válvula ON/OFF de la rama elegida
4. Llena la rama
5. Cierra la válvula (aislamiento)
6. Ensayo en curso

---

## 🧪 Pruebas Sugeridas

### **Test 1: Rama A con PN=10 bar**
- Pe = 10 × 4.7 = 47 bar
- Observa: Motor ON → Colector 0→48 bar → Rama A 0→47 bar

### **Test 2: Rama B con PN=15 bar**
- Pe = 15 × 4.7 = 70.5 bar
- Observa: Colector 0→72 bar → Rama B 0→70.5 bar

### **Test 3: Ambas Ramas Simultáneas**
- Crea test en Rama A (PN=10)
- Espera 30s
- Crea test en Rama B (PN=12)
- Observa: Sistema maneja ambas ramas

---

## 📊 Pestañas Disponibles

```
┌─────────────────────────────────────────────────────────┐
│ [🖥️ Sistema] [T-xxx · Rama A] [T-yyy · Rama B]        │
└─────────────────────────────────────────────────────────┘

• Click en "Sistema" → Ver todo el hardware
• Click en "T-xxx · Rama A" → Ver solo datos de Rama A
• Click en "T-yyy · Rama B" → Ver solo datos de Rama B
```

---

## 🎯 Diferencias con Demo Anterior

| Aspecto | Demo Anterior | Demo Actual (Interactivo) |
|---------|---------------|---------------------------|
| **Inicio de tests** | Automático (2 tests pre-creados) | Manual desde HMI |
| **Control** | Secuencia fija (~90s) | Responde a tus acciones |
| **Ramas** | Ambas se llenan automáticamente | Solo la que eliges |
| **Interacción** | Solo observación | Tú decides cuándo y qué |

---

## 🐛 Troubleshooting

### ❌ Las opciones "Rama A" o "Rama B" están deshabilitadas (gris)
- **Solución:** Asegúrate de seleccionar **Modo: "Simulación"** primero
- Las opciones se habilitan/deshabilitan automáticamente según el modo

### ❌ Las ramas 1-8 están deshabilitadas
- **Solución:** Cambia el modo a **"Automático"** o **"Manual"**
- Las ramas 1-8 solo funcionan en modo normal, no en simulación

### ❌ La gráfica no se actualiza
- Verifica que el test esté en modo "Simulación"
- Mira la consola del navegador (F12) para errores

### ❌ No se enciende el motor
- Verifica en la pestaña "Sistema" que el comando llegó
- Mira la consola de Python, debe decir `[CMD] Iniciando test: ...`

---

## 🎊 ¡Felicitaciones!

Ahora tienes un sistema **completamente interactivo** donde:
- ✅ Tú decides qué rama usar
- ✅ Ves la presión subiendo en tiempo real
- ✅ La gráfica está centrada en el setpoint (más detallada)
- ✅ Cada rama tiene su propia pestaña
- ✅ El estado del hardware está en su propia pestaña

**¡Experimenta creando tests en diferentes ramas y observa cómo responde el sistema!**

