# Banco de Prueba — Especificaciones Técnicas del Software (Raspberry Pi Zero)

Documento técnico de referencia para el desarrollo, operación y mantenimiento del **software de control** del banco de prueba hidráulico.

---

## 1. Sistema Operativo y Entorno

- **SO recomendado:** Raspberry Pi OS Lite (64-bit), estable.  
- **Lenguaje:** Python 3.x  
- **Paquetes clave (tentativos):**
  - GPIO/I2C: `gpiozero` o `RPi.GPIO`, `smbus2`
  - Backend Web: **FastAPI** + `uvicorn[standard]`
  - Tiempo real: **SSE** (con `sse-starlette`) *(o WebSockets si se requiere bidireccionalidad futura)*
  - Frontend charts: **uPlot** *(alternativa: Chart.js)*
  - Datos: **SQLite** (primario), `pandas` para análisis/exportación, CSV como export secundario
  - Seguridad: `python-dotenv`
  - Reportes PDF: **wkhtmltopdf + pdfkit** *(alternativa: WeasyPrint o Chromium headless via pyppeteer)*

---

## 2. Interfaz Web (Dashboard)

### 2.1 Objetivos
- Visualizar **presión** y estados en **tiempo real** sin recargar la página.
- Controlar actuadores: **válvula proporcional**, **válvula on/off**, **motor**.
- Mostrar **estados** (LED lógico: verde/azul/amarillo/rojo) y **logs**.
- Registrar **operario, fecha, hora y tipo de ensayo** antes de comenzar.
- Ofrecer plantillas de ensayo de **resistencia a la presión hidrostática** (6 min, 1 h, 1000 h), conforme a **IRAM 13351**.
- La **función principal de la HMI** es permitir al operario **configurar los parámetros necesarios del ensayo** (PN, De, e, tipo de ensayo, etc.) y que esos parámetros sean enviados al **controlador (Raspberry Pi)**, que ajustará automáticamente la válvula proporcional y el resto de actuadores para alcanzar y mantener las condiciones definidas.  
- Durante el ensayo, el operario **no debe poder ajustar manualmente la válvula proporcional**; solo visualizar los datos y el estado del proceso.
- **Tema visual:** claro por defecto.  
- **Unidades de presión seleccionables:** bar, Pa o MPa (afecta visualización y setpoints; el almacenamiento guarda bar y Pa/MPa en columnas separadas).

### 2.2 Transporte de datos en tiempo real
- **Opción recomendada:** **SSE (Server-Sent Events)**
  - Unidireccional (servidor → navegador), bajo consumo en Pi Zero.
  - Cliente: `EventSource` escuchando `text/event-stream`.
- **Alternativa (si se requiere bidireccional estricto):** WebSockets.

### 2.3 Librería de gráficos
- **uPlot** (ultraliviano, alta performance).  
- **Alternativa:** Chart.js (más simple, algo más pesado).
- Tanto en la visualización en tiempo real como en el visor histórico, los gráficos deben incluir las **bandas de tolerancia** (definidas por el setpoint y la banda de control configurada) para facilitar la interpretación del ensayo.


### 2.4 Acceso y despliegue
- La HMI será accesible únicamente de forma **local** en la red de la Raspberry Pi (LAN).  
- **No se prevé acceso por Internet** ni mediante VPN.  
- **Clientes simultáneos:** hasta **2 clientes** en paralelo con buena tasa de refresco.  
- **UI responsiva:** ajustable a la resolución disponible (layout fluido; soporte ≥1024×768).  
- **Ventanas:** La opción **“Nuevo Test”** abre **ventana emergente separada** (popup) en paralelo a la ventana principal.  

### 2.5 Ventana principal y "Nuevo Test"
- **Ventana principal:** gráfico en tiempo real, semáforo de estados, logs, controles (válvula on/off, motor, modo). La válvula proporcional **no será ajustable manualmente durante un ensayo automático**.  
  - **Indicadores principales (en grande):** Presión actual, Temperatura del fluido, % apertura de válvula, Estado del motor (ON/OFF), Estado de válvula on/off, Presión promedio del ensayo.  
  - **Botón ABORTAR:** muestra popup de confirmación antes de ejecutar la acción.  
- **Popup "Nuevo Test":** formulario **simplificado** (usando el coeficiente α de la norma, o modo Custom fuera de norma) con los siguientes campos:  
  - **Operario** (campo de texto, el usuario debe escribir su nombre).  
  - **Fecha y hora** (autocompletadas, editable).  
  - **Tipo de ensayo** (selector): **6 min**, **1 h**, **1000 h**, **Custom (fuera de norma)**.  
    - Para **6 min / 1 h / 1000 h**: la HMI ajusta automáticamente el coeficiente α y solicita PN (bar).  
    - Para **Custom**: no se usa α ni PN. El operario debe ingresar:  
      - **Presión objetivo (Setpoint)** en la unidad elegida.  
      - **Banda de control** (por defecto ±3 % respecto de P_set, ajustable; alternativa en ±ΔP absoluto).  
      - **Duración del ensayo** (hh:mm:ss).  
      - (Opcional) **Fluido** (agua por defecto).  
  - **Checklist de seguridad**: purgado de aire, válvulas verificadas, probeta montada, EPP colocado.  
  - **Validaciones:** rango de presión permitido 0–60 bar, banda mínima ≥ ±0,1 bar o ±1 %, confirmación si duración > 100 h.  

**Nota:** Para los ensayos normalizados, no es necesario ingresar De, e ni Longitud; el sistema calcula la presión de ensayo con PN y α. En modo Custom estos campos no aplican.  

### 2.6 Visor de histórico y descargas
- **Objetivo:** permitir que, mientras se visualiza un ensayo en tiempo real, se pueda abrir en paralelo un ensayo histórico desde la base de datos.  
- **Apertura en paralelo:** mediante **popup independiente** (no split view).  
- **Búsqueda y filtros:** por ID, rango de fechas, operario, tipo (6 min, 1 h, 1000 h, Custom), PN, estado (OK/Fail/Abortado), rango de presión y duración.  
- **Ordenamiento:** por fecha/hora, duración o presión.  
- **Vista de detalle en popup:**  
  - Modo por defecto: Gráfica (presión vs tiempo).  
  - Alternativa: Tabla con columnas `t_iso`, `P_bar`, `P_Pa` o `P_MPa`, `T_°C`, `motor`, `valv_%`, `evento`.  
  - Estadísticas: pico, promedio, desviación, eventos.  
  - Descargas: PDF (`T-<id>-report.pdf`) y CSV (`T-<id>-raw.csv`).  
- **Convivencia con tiempo real:** el stream SSE activo no se interrumpe; el histórico se carga por REST en el popup.  


### 2.7 Ejecución en paralelo de ensayos
- El sistema soporta **múltiples ramas de ensayo en paralelo**, es decir, se pueden realizar varios ensayos de manera **simultánea e independiente**.  
- Cada ensayo en ejecución mantiene su propio:
  - `test_id` único.
  - Stream SSE de datos en tiempo real.
  - Registro separado en la base de datos (`tests` y `samples`).
  - Control de válvulas, motor y parámetros de consigna.  
- La HMI permite abrir múltiples ventanas emergentes de tiempo real (una por ensayo), sin interferencias entre sí.  
- En el visor histórico, los ensayos activos y pasados se distinguen por estado (`en curso`, `finalizado`, `abortado`).  
- **Restricción:** los ensayos en paralelo deben estar asignados a ramas hidráulicas distintas del banco de prueba, evitando solapamiento de hardware.


---

## 3. Adquisición y Almacenamiento de Datos

- **Sensor presión:** 0–100 bar (4–20 mA) → 0–5 V → ADC (ej. ADS1115).  
- **Frecuencia de sensado:** 1 muestra cada segundo (crudo en RAM).  
- **Frecuencia de visualización en tiempo real:** ajustada según tipo de ensayo (ej. 1 s en 6 min, 10 s en 1 h, 60 s en 1000 h, proporcional en Custom) para no saturar la UI.  
- **Optimización de almacenamiento:** se aplica técnica híbrida:
  - **Deadband + watchdog de tiempo (Delta+T):** guardar muestra solo si \(|P(t) - P_{último}| ≥ τ\) o si pasó un máximo T sin guardar.  
  - **Eventos críticos siempre se almacenan** (inicio, rampas, setpoint alcanzado, represurizaciones, abortos, alarmas).  
  - **Umbrales sugeridos (τ, T_max):**  
    - 6 min: τ = max(0,05 bar, 0,5 %·Pe), T_max = 10 s.  
    - 1 h: τ = max(0,1 bar, 1 %·Pe), T_max = 30 s.  
    - 1000 h: τ = max(0,2 bar, 2 %·Pe), T_max = 300 s.  
    - Custom: τ vinculado a la banda de control (ej. 0,25×banda), T_max proporcional a duración (0,05–0,5 % del total).  
  - **Agregados opcionales por ventana** (min/mean/max/n) cada 10–300 s según ensayo para reconstrucciones rápidas.  
- **Visualización (UI):** se recomienda **downsampling LTTB (Largest-Triangle-Three-Buckets)** para mantener la forma de la señal cuando hay muchos puntos. Ventana deslizante en vivo (ej. últimos 10–15 min) + opción “ver todo”.  
- **Canal de stream:** SSE `/stream/pressure`.  
- **Base de datos primaria:** SQLite con modo WAL.  
  - Tabla `tests`: metadatos (operario, PN, modo, start/end, Pe, unidad elegida, etc.).  
  - Tabla `samples`: datos con referencia a `test_id`: timestamp, P_bar, P_Pa/MPa, T_C, motor_on, valv_pct, evento.  
  - Índice: `(test_id, timestamp)`.  
- **Exportación secundaria:** CSV generado al cerrar cada ensayo (y opcionalmente por checkpoint horario) con columnas en bar y Pa/MPa.  
- **Rotación:** estructura por ensayo en `/data/records/`.  
- **Trazabilidad:** timestamps en UTC y zona local en UI.  
- **Persistencia continua:** datos guardados en paralelo al sensado; tras un corte se puede recuperar el último ensayo y reanudar.  


## 3.1 Independencia de datos por ensayo
- Cada ensayo paralelo registra datos en su propia rama de la base (`test_id`).  
- El **downsampling, almacenamiento y exportación** se realizan de forma aislada por ensayo.  
- La persistencia asegura que un corte de energía en una rama no afecta a las demás. 


---

## 4. Control

- **Válvula proporcional (4–20 mA):**  
  - En modo Prueba (automático) se ajusta de forma automática.  
  - El operario no puede modificar la válvula durante el ensayo.  
  - En modo Manual puede operarse con slider UI.  

- **Precisión:** rampas de 10–20 s para alcanzar presión objetivo, resolución 0.5 %.  

- **Válvula on/off despresurización:** control UI, apertura automática si presión > umbral.  

- **Modos:** Manual y Prueba.  

- **Represurización automática:** banda de histéresis, temporizada o PID.

---

### 4.1 Gestión de Recurso Compartido: Colector

- **Recurso exclusivo:** el colector (motor hidráulico + válvula proporcional) es compartido por todas las ramas y solo un test puede usarlo a la vez.
- **Sistema de cola FIFO:** implementado en `ColectorResourceManager` para gestionar acceso.
- **Transición obligatoria:** todos los tests que requieren el colector DEBEN pasar por estado `WAITING_FOR_COLECTOR`, independientemente de si está libre o no.
- **Propósitos:** cuatro tipos de operaciones sobre el colector:
  - `pressurizing`: Presurización inicial
  - `repressurizing`: Represurización durante ensayo
  - `completion`: Finalización programada
  - `aborting`: Aborto manual
- **Liberación:** el colector se libera ÚNICAMENTE al final de despresurización de cada proceso.
- **Trazabilidad:** eventos `waiting_for_colector_enter` y `waiting_for_colector_exit` se guardan en BD.
- **Visualización:** estado "en espera" mostrado en HMI con badge distintivo.
- **Referencia:** ver documentación completa en `docs/colector_resource_manager.md`.  

---

## 5. Ensayos Normalizados: Resistencia a la Presión Hidrostática

La HMI solo soportará ensayos conforme a IRAM 13351.

### Tipos de ensayo
- 6 min → α = 4.7  
- 1 h → α = 4.2  
- 1000 h → α = 2.9  

Entrada mínima: PN + tipo.  

### Fórmula
\[ P_e = α · PN \]

### Parámetros calculados
- Pe, tiempo de rampa, duración, umbrales.  

### Registro en paralelo
- Presión vs tiempo (según frecuencia ajustada).  
- Eventos, temperatura, estado motor y válvulas.  

---

## 6. Gestión de Estados y Logs

- **LED lógico:** Verde/Parado/Falla/Warning/Represurizando.  
- **Logs:** últimos 50, filtro por severidad (Info/Alerta/Error).  
- **Persistencia:** logs almacenados junto con muestras.  

---

## 7. Control del Motor

- ON/OFF mediante contactor (24 VDC) con SSR.  
- Estado en UI.  
- Preparado para medición de corriente.  

---

## 8. Reporte en PDF del Test

- Gráfico presión vs tiempo, semáforo, metadatos, parámetros, eventos, miniatura dashboard.  
- Generación con `wkhtmltopdf/pdfkit`.  

---

## 9. Seguridad

- **Checklist previa obligatoria**: purgado de aire, válvulas, EPP.  
- **Abortos automáticos:** sobrepresión, fallo de sensor, corte de energía.  
- **Persistencia continua:** asegura recuperación de datos.  

---

## 10. Parámetros Clave en `config.yaml`

Incluyen: frecuencia de sensado (1 s), frecuencia de visualización por tipo de ensayo, límites de presión, coeficientes α, estrategias de represurización, logging, persistencia, formatos de exportación, configuración SQLite, plantillas de ensayo.  

---

## 11. Ensayos adicionales o personalizados (custom)

La norma IRAM 13351 define únicamente tres ensayos normalizados: 6 min, 1 h y 1000 h.  
Un ensayo de duración diferente se considera **no normativo**.

### Procedimiento recomendado
- Se usa α de 1000 h (2.9).  
- Se aplica Pe = α · PN y se mantiene el tiempo custom.  
- Registrar como fuera de norma en la HMI.  

### Alcance
Útil para estudios internos, pero no válido como certificación oficial.

---

## 12. Modo Custom en HMI (fuera de norma, sin α/PN)

- **Entradas:** P_set (bar/Pa/MPa), Banda (±3 % por defecto, ajustable; alternativa ±ΔP), Duración, Fluido.  
- **Control:** mantener presión dentro de la banda.  
- **Registro:** marcado como FUERA DE NORMA.  
- **Seguridad:** se mantienen umbrales de sobrepresión.  
- **Sin atajos de teclado.**  

---

