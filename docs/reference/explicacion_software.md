# Explicación del Software - Banco de Pruebas Hidráulicas

## Resumen General

El sistema implementado es una **Interfaz Humano-Máquina (HMI)** completa para el control y monitoreo de ensayos hidráulicos en un banco de pruebas. El software permite realizar pruebas de presión según normas IRAM 13351 con diferentes duraciones (6 minutos, 1 hora, 1000 horas) y control automático de presión.

## Arquitectura del Sistema

### Componentes Principales

1. **HMI Web (Frontend)**
   - Interfaz web moderna con FastAPI
   - Dashboard en tiempo real con gráficos uPlot
   - Módulo de históricos standalone con análisis avanzado
   - Control manual de actuadores (motor, válvulas)

2. **Sistema de Control (Backend)**
   - Controlador de rampa temporal para presión del colector
   - Gestión de cola FIFO para acceso exclusivo al colector
   - Control de motor y válvulas proporcionales/ON-OFF
   - Detección de fugas y alarmas automáticas

3. **Hardware Mock/Real**
   - Simulador físico con MockHardwareManager
   - Comunicación I2C/GPIO para hardware real
   - Gestión de colector y ramas de prueba (rama_a, rama_b)

4. **Persistencia de Datos**
   - Almacenamiento dual (Raspberry Pi + Local)
   - Base de datos SQLite con esquema optimizado
   - Gestión inteligente de deadband por tipo de ensayo

## Funcionalidades Implementadas

### 1. Control de Ensayos
- **Creación de ensayos** con parámetros configurables (PN, PE, operario, tipo)
- **Control automático de presión** con banda de tolerancia ±2%
- **Controlador de rampa temporal** (60s) para presurización suave
- **Represurización automática** cuando se detectan fugas
- **Abortado automático** en caso de fuga crítica (>20%)
- **Recuperación post-blackout** con decisión inteligente

### 2. Monitoreo en Tiempo Real
- **Gráficos de presión** vs tiempo con uPlot (alta performance)
- **Indicadores KPI** (presión actual, setpoint, estado válvulas, motor)
- **Logs de eventos** con filtros por tipo
- **Estado de conexión** con Server-Sent Events (SSE)
- **Ventana deslizante** de 5 minutos para visualización

### 3. Gestión de Históricos
- **Módulo standalone** (`historicos.html`) con funcionalidad completa
- **Búsqueda avanzada** con múltiples filtros (ID, fecha, operario, tipo, estado)
- **Estadísticas y tendencias** temporales con gráficos
- **Comparación de ensayos** lado a lado
- **Vista de calendario** con indicadores de ensayos
- **Exportación a PDF/CSV** de reportes
- **Modo oscuro/claro** con toggle

### 4. Control Manual
- **Control de motor** (encendido/apagado)
- **Control de válvulas** ON/OFF y proporcional (slider)
- **Modo manual/automático** intercambiable
- **Interfaz intuitiva** con botones y controles visuales

## Tecnologías Utilizadas

### Backend
- **FastAPI**: Framework web moderno y rápido
- **Uvicorn**: Servidor ASGI de alto rendimiento
- **SQLite**: Base de datos embebida con WAL mode
- **Threading**: Control multi-hilo con prioridades
- **Queue**: Comunicación entre threads (hardware ↔ HMI)

### Frontend
- **HTML5/CSS3**: Estructura y estilos modernos
- **Vanilla JavaScript**: Sin frameworks, máxima performance
- **uPlot**: Gráficos de alta performance (1.6.30)
- **Server-Sent Events**: Streaming de datos en tiempo real
- **jsPDF**: Generación de PDFs en cliente

### Hardware
- **Raspberry Pi Zero 2**: Plataforma embebida
- **GPIO**: Control de actuadores (motor, válvulas ON/OFF)
- **I2C**: Comunicación con sensores ADC/DAC
- **MockHardwareManager**: Simulador físico realista

## Configuración del Sistema

### Parámetros Principales
- **Frecuencia de control**: 5 Hz (200ms)
- **Banda de control**: ±2% de presión de ensayo
- **Fuga crítica**: -20% (abortar ensayo)
- **Represurización preventiva**: -1.5% (antes de salir de banda)
- **Timeout de rampa**: 90s para presurización del colector
- **Válvula proporcional**: 4-20mA (NO - Normally Open, fail-safe)

### Tipos de Ensayo Soportados
- **6 minutos**: α=4.7, timeout=60s
- **1 hora**: α=4.2, timeout=90s  
- **1000 horas**: α=2.9, timeout=120s
- **Custom**: Configurable por usuario

### Estrategia de Deadband por Tipo
- **6 minutos**: ±0.05 bar absoluto, ±0.5% relativo, watchdog 10s
- **1 hora**: ±0.1 bar absoluto, ±1.0% relativo, watchdog 30s
- **1000 horas**: ±0.2 bar absoluto, ±2.0% relativo, watchdog 300s

## Identificación de Ensayos

### Formato de ID
`T-YYYYMMDD-HHMMSS-TIPO-OPERADOR`

**Ejemplos:**
- `T-20251023-143022-6m-Ana_Garcia` - Test de 6 minutos por Ana García
- `T-20251023-143517-1h-Luis_Martinez` - Test de 1 hora por Luis Martínez
- `T-20251023-144005-1000h-Sofia_Lopez` - Test de 1000 horas por Sofía López

### Ventajas del Sistema
- ✅ IDs descriptivos y semánticos
- ✅ Ordenamiento cronológico natural
- ✅ Filtrado fácil por tipo y operario
- ✅ Incremento automático solo cuando necesario

## Estados del Sistema (Implementación Real)

### Estados de Rama Individual

El sistema implementa **18 estados reales** para cada rama de ensayo, basados en el análisis del código fuente (`src/main_simple.py`):

#### **Estados Principales (Flujo Normal)**
1. **`starting`** - Inicialización del ensayo
2. **`waiting_for_colector`** - Esperando acceso al colector (cola FIFO)
3. **`pressurizing_ramp`** - Presurización inicial (4→20mA en 60s)
4. **`fine_tuning`** - Ajuste fino con control PID
5. **`holding`** - Manteniendo presión estable
6. **`depressurizing_colector`** - Despresurizando colector
7. **`test_running`** - Ensayo en ejecución (monitoreo + represurización)

#### **Estados de Represurización**
8. **`repressurizing`** - Represurización activa (2 fases)
9. **`depressurizing_final`** - Despresurización final tras represurización

#### **Estados de Finalización (3 Fases)**
10. **`completing_phase1`** - Presurizar colector hasta P_rama
11. **`completing_phase2`** - Equilibrar presiones (abrir ON/OFF)
12. **`completing_phase3`** - Despresurización final (P_col < 0.5 bar)
13. **`completed_cleanup`** - Limpieza final y liberación de recursos

#### **Estados de Aborto (3 Fases)**
14. **`aborting_phase1`** - Presurizar colector hasta P_rama
15. **`aborting_phase2`** - Equilibrar presiones (abrir ON/OFF)
16. **`aborting_phase3`** - Despresurización final (P_col < 0.5 bar)
17. **`aborted_cleanup`** - Limpieza tras aborto y liberación de recursos

#### **Estado de Error**
18. **`error`** - Estado de error (timeout, falla hardware, etc.)

### Gestión de Colector (ColectorResourceManager)

El sistema implementa una **cola FIFO** para gestionar el acceso exclusivo al colector:

- **Motor + Válvula proporcional** compartidos entre ramas
- **Acceso exclusivo** - solo una rama usa el colector a la vez
- **No bloqueante** - sistema continúa funcionando
- **Posición visible** - operador ve posición en cola
- **Gestión inteligente** de recursos limitados

### Flujo de Estados Real

```
starting → waiting_for_colector → pressurizing_ramp → fine_tuning → holding → depressurizing_colector → test_running
```

**Durante ensayo:**
```
test_running → repressurizing → depressurizing_final → test_running
```

**Finalización:**
```
test_running → completing_phase1 → completing_phase2 → completing_phase3 → completed_cleanup → starting
```

**Aborto:**
```
test_running → aborting_phase1 → aborting_phase2 → aborting_phase3 → aborted_cleanup → starting
```

### Características Clave

#### **Represurización Automática**
- **Sin límite** de intentos durante ensayo
- **Detección automática** cuando P < Pe-1.5%
- **Cronómetro activo** - tiempo nunca se pausa
- **2 fases** - colector + llenado simultáneo

#### **Finalización/Aborto en 3 Fases**
- **Fase 1:** Presurizar colector hasta P_rama actual
- **Fase 2:** Equilibrar presiones (abrir ON/OFF de rama)
- **Fase 3:** Despresurización final (P_col < 0.5 bar)

#### **Estados de Error**
- **Timeout rampa:** T > T_rampa_max según tipo de ensayo
- **Error ajuste:** Control PID falla
- **Falla hardware:** Sensor inválido
- **Requiere intervención** manual para limpieza

### Almacenamiento Dual
- **Raspberry Pi**: Almacenamiento principal (`/var/lib/banco_pruebas/data/`)
- **Cliente Local**: Backup automático (`./data/`)
- **Índices JSON**: Búsqueda rápida de ensayos por fecha
- **Limpieza automática**: Gestión de espacio SD

### Simulador Físico
- **MockHardwareManager**: Simula física hidráulica realista
- **Presión colector**: Aumenta/disminuye según válvula proporcional
- **Transferencia ramas**: Presión se transfiere cuando ON/OFF abiertas
- **Temperatura**: Sube con motor encendido, baja con ambiente

## Seguridad y Confiabilidad

### Detección de Fallos
- **Watchdog de threads** con timeout de 5s
- **Detección de blackout** con recovery automático
- **Validación de sensores** con límites físicos
- **Fail-safe**: Válvulas normalmente abiertas

### Recuperación Automática
- **Continuar**: Si caída < 1.5%
- **Represurizar**: Si caída 1.5% - 20%
- **Abortar**: Si caída > 20%

## Casos de Uso

### Operario de Ensayos
1. Crear nuevo ensayo con parámetros
2. Monitorear presión en tiempo real
3. Controlar manualmente si es necesario
4. Revisar resultados al finalizar

### Supervisor/Ingeniero
1. Analizar históricos y tendencias
2. Identificar patrones de fallos
3. Exportar reportes para análisis
4. Documentar observaciones

### Gerente de Calidad
1. Generar reportes mensuales
2. Auditar ensayos específicos
3. Analizar tasas de éxito por operario
4. Identificar oportunidades de mejora

## Instalación y Ejecución

### Requisitos
- Python 3.8+
- Dependencias en `requirements.txt` (FastAPI, uvicorn, jinja2)
- Raspberry Pi Zero 2 (para hardware real)

### Ejecución del Sistema Completo
```bash
# Instalar dependencias
pip install -r requirements.txt

# Ejecutar sistema completo (hardware mock + HMI)
python -m src.main_simple

# El sistema iniciará:
# - Control loop a 5 Hz
# - MockHardwareManager con simulador físico
# - ColectorResourceManager con cola FIFO
# - DualStorageManager para persistencia
# - HMI web en puerto 8000
```

### Ejecución Solo HMI
```bash
# Solo interfaz web (sin hardware)
cd src/hmi
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

### Acceso
- **HMI Principal**: http://localhost:8000
- **Históricos**: http://localhost:8000/static/historicos.html
- **API**: http://localhost:8000/docs (Swagger)

## Estado del Proyecto

### ✅ Implementado
- **Sistema completo de control** con 18 estados reales por rama
- **Controlador de rampa temporal** (90s) para presurización suave
- **Gestión de cola FIFO** para acceso exclusivo al colector
- **HMI web completa** con dashboard en tiempo real y módulo de históricos
- **Persistencia dual** con gestión inteligente de deadband
- **Recuperación automática** post-blackout con decisión inteligente
- **Hardware mock realista** con simulador físico
- **Módulo de históricos standalone** con análisis avanzado
- **Sistema de alarmas** y detección de fugas automática

### 🔄 En Desarrollo
- Integración con PLC real (hardware físico)
- Autenticación de usuarios
- Reportes automáticos por email
- Tests automatizados

### 📋 Próximos Pasos
- Deploy con Docker
- API REST documentada con Swagger
- Alertas configurables
- Optimizaciones de performance
- Integración con sistemas SCADA

---

**Versión**: 2.0  
**Fecha**: Octubre 2025  
**Estado**: Producción  
**Desarrollado para**: Banco de Pruebas Hidráulicas Halpern
