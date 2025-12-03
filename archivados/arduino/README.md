# Hardware Arduino - Gemelo Digital

Este módulo implementa un gemelo digital del banco de pruebas hidráulico usando un Arduino Uno como esclavo I2C.

## Descripción

El Arduino simula los transmisores de presión y la física del sistema hidráulico, permitiendo desarrollar y probar el software sin necesidad del hardware real.

## Esquema de Conexión I2C

### Conexiones Físicas

```
Raspberry Pi Zero 2          Arduino Uno
───────────────────          ──────────
GPIO 2 (SDA)  ────────────── A4 (SDA)
GPIO 3 (SCL)  ────────────── A5 (SCL)
GND           ────────────── GND
```

**Nota**: En Raspberry Pi, los pines I2C son:
- SDA: GPIO 2 (pin físico 3)
- SCL: GPIO 3 (pin físico 5)

### Requisitos de Hardware

- **Arduino Uno** (o compatible)
- **Pull-up resistors** (opcional, normalmente ya están en Raspberry Pi)
- **Cables jumper** para conexión I2C

## Compilación y Carga del Firmware

### Requisitos

- Arduino IDE (versión 1.8.x o superior)
- Librería Wire (incluida por defecto)

### Pasos

1. Abrir `arduino_firmware.ino` en Arduino IDE
2. Seleccionar placa: **Tools → Board → Arduino Uno**
3. Seleccionar puerto: **Tools → Port → [puerto COM correspondiente]**
4. Compilar: **Sketch → Verify/Compile** (Ctrl+R)
5. Cargar: **Sketch → Upload** (Ctrl+U)

### Verificación

Después de cargar el firmware, el Arduino debería:
- Actuar como esclavo I2C en dirección `0x08`
- Responder a comandos de lectura/escritura
- Simular física del sistema hidráulico

## Instalación de Dependencias Python

### En Raspberry Pi

```bash
# Instalar smbus2 para comunicación I2C
pip install smbus2

# O usar adafruit-blinka (si ya está instalado)
# pip install adafruit-blinka
```

### Verificar I2C

```bash
# Verificar que I2C está habilitado
sudo raspi-config
# Interface Options → I2C → Enable

# Verificar dispositivos I2C conectados
sudo i2cdetect -y 1
# Debería mostrar 0x08 si Arduino está conectado
```

## Uso

### Selección del Modo

En la HMI, seleccionar **"Arduino"** como modo de ejecución al crear un nuevo test.

### Modo de Operación

El Arduino:
1. Recibe comandos de la Raspberry Pi vía I2C:
   - Comando de válvula proporcional (4-20 mA)
   - Estado del motor (ON/OFF)
   - Estado de válvulas ON/OFF (rama A y B)

2. Simula la física del sistema:
   - Presión del colector (según motor y válvula proporcional)
   - Transferencia de presión a ramas (según válvulas ON/OFF)
   - Temperatura del fluido (según estado del motor)

3. Devuelve valores simulados:
   - Presión colector (bar)
   - Presión rama A (bar)
   - Presión rama B (bar)
   - Temperatura (°C)

### Frecuencia de Comunicación

- La Raspberry Pi lee/escribe cada ciclo de control (5 Hz por defecto)
- El Arduino actualiza la física a 100 Hz (cada 10ms)

## Protocolo I2C

### Dirección
- **0x08** (esclavo)

### Registros

| Registro | Tipo | Descripción |
|----------|------|-------------|
| 0x00-0x03 | float | Presión colector (bar) - lectura |
| 0x04-0x07 | float | Presión rama A (bar) - lectura |
| 0x08-0x0B | float | Presión rama B (bar) - lectura |
| 0x0C-0x0F | float | Temperatura (°C) - lectura |
| 0x10-0x13 | float | Comando válvula proporcional (mA) - escritura |
| 0x14 | uint8 | Estado motor (0=OFF, 1=ON) - escritura |
| 0x15 | uint8 | Estado válvula rama A (0=cerrada, 1=abierta) - escritura |
| 0x16 | uint8 | Estado válvula rama B (0=cerrada, 1=abierta) - escritura |
| 0x17 | uint8 | Comando sincronización - escritura/lectura |
| 0x18 | uint8 | Estado de error (0=OK, 1=error) - lectura |

### Formato de Datos

- **Float**: 4 bytes, little-endian (IEEE 754)
- **Uint8**: 1 byte sin signo

## Física Simulada

### Presión del Colector

- **Motor OFF**: Fuga 0.5-2.0 bar/s (según apertura válvula)
- **Motor ON (startup < 3s)**: Sin presión todavía
- **Motor ON (listo)**: 
  - Válvula 4mA (abierta) → 0 bar
  - Válvula 20mA (cerrada) → 60 bar
  - Tasa de cambio: 15 bar/s

### Transferencia a Ramas

- **Válvula abierta**: Equilibrado a 10 bar/s desde colector
- **Válvula cerrada**: Fuga lenta 0.005 bar/s

### Temperatura

- **Motor ON**: Sube gradualmente a 40°C (tasa 0.5°C/s)
- **Motor OFF**: Baja hacia 25°C ambiente (tasa 0.1°C/s)

### Ruido de Sensores

- Ruido gaussiano según estado (motor, flujo, vibración)
- Amplitud: ±0.01 bar (medición), ±0.02 bar (vibración), ±0.03 bar (pulsación)

## Troubleshooting

### Arduino no responde

1. Verificar conexiones I2C (SDA, SCL, GND)
2. Verificar que el firmware está cargado: `sudo i2cdetect -y 1`
3. Verificar dirección I2C: debería aparecer `0x08`
4. Verificar que I2C está habilitado en Raspberry Pi

### Errores de comunicación

1. Verificar que no hay conflictos de direcciones I2C
2. Verificar pull-up resistors (si es necesario)
3. Verificar velocidad I2C (100kHz estándar)
4. Revisar logs de errores en Python

### Valores incorrectos

1. Verificar que el firmware está actualizado
2. Verificar que los parámetros físicos coinciden con los del código Python
3. Revisar que el Arduino tiene suficiente tiempo de procesamiento

## Parámetros Ajustables

Los parámetros de simulación física están definidos en:
- **Arduino**: `arduino_firmware.ino` (constantes al inicio)
- **Python**: `protocol.py` (deben coincidir)

Para ajustar la física, modificar ambos archivos manteniendo los valores iguales.

