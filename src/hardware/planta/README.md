# Planta Hardware Manager

Gestor de hardware para comunicación con Arduino que simula la planta real del banco de pruebas hidráulico.

## Arquitectura

El Arduino actúa como un gemelo digital de la planta real, simulando:
- Transmisores de presión (colector, rama A, rama B)
- Sensor de temperatura
- Física del sistema hidráulico completo

## Comunicación

### GPIO (4 pines digitales)

La Raspberry Pi controla 4 pines GPIO que el Arduino lee:

| GPIO Raspberry Pi | Pin Arduino | Función |
|-------------------|-------------|---------|
| GPIO 17           | D2          | Válvula rama A (ON/OFF) |
| GPIO 27           | D3          | Válvula rama B (ON/OFF) |
| GPIO 22           | D4          | Motor (ON/OFF) |
| GPIO 23           | D5          | Luz de estado (ON cuando p_colector > 5 bar) |

**Nota:** Los pines del Arduino están configurados como `INPUT`, por lo que la lógica es directa:
- `HIGH` (3.3V) = Activo (ON)
- `LOW` (0V) = Inactivo (OFF)

### I2C (Raspberry Pi = Master, Arduino = Slave @ 0x08)

#### Raspberry Pi → Arduino (Escritura)

- **Registro `REG_VALVE_PROP_VOLTAGE` (0x10)**: Tensión digital 0-2.5V para válvula proporcional (float, 4 bytes)
  - El Arduino recibe esta tensión y simula:
    1. MCP4725 (convierte digital → analógico)
    2. Convertidor V→A (convierte tensión → corriente 4-20mA)
    3. Usa la corriente calculada para la simulación física

#### Arduino → Raspberry Pi (Lectura)

- **Registros de sensores**: El Arduino envía tensiones digitales (0-2.5V) que representan:
  - `REG_V_COLECTOR` (0x00): Tensión colector (float, 4 bytes)
  - `REG_V_RAMA_A` (0x04): Tensión rama A (float, 4 bytes)
  - `REG_V_RAMA_B` (0x08): Tensión rama B (float, 4 bytes)
  - `REG_TEMPERATURA` (0x0C): Temperatura (float, 4 bytes)
  - `REG_ERROR_STATUS` (0x18): Estado de error (uint8, 1 byte)

  La Raspberry Pi interpreta estas tensiones como:
  1. Salida de convertidores A→V (que recibieron 4-20mA de transmisores)
  2. Convierte tensión → corriente 4-20mA simulada → presión

## Conversiones

### Tensión → Presión

```
Tensión (0-2.5V) → Corriente (4-20mA) → Presión (0-100 bar)
```

**Fórmula:**
```python
current_ma = (voltage / 2.5) * 16 + 4
pressure = ((current_ma - 4) / 16) * 100
```

Simplificado:
```python
pressure = (voltage / 2.5) * 100
```

### Presión → Tensión

```
Presión (0-100 bar) → Corriente (4-20mA) → Tensión (0-2.5V)
```

**Fórmula:**
```python
current_ma = (pressure / 100) * 16 + 4
voltage = ((current_ma - 4) / 16) * 2.5
```

Simplificado:
```python
voltage = (pressure / 100) * 2.5
```

## Conexión Física

### I2C

- **SDA**: Pin 3 (GPIO 2) de Raspberry Pi → A4 (SDA) de Arduino
- **SCL**: Pin 5 (GPIO 3) de Raspberry Pi → A5 (SCL) de Arduino
- **GND**: GND común entre Raspberry Pi y Arduino
- **VCC**: No necesario (I2C es comunicación digital)

### GPIO

- **GPIO 17** → **Arduino D2** (Válvula rama A)
- **GPIO 27** → **Arduino D3** (Válvula rama B)
- **GPIO 22** → **Arduino D4** (Motor)
- **GPIO 23** → **Arduino D5** (Luz estado)

**Nota:** Los pines GPIO de la Raspberry Pi pueden necesitar resistencias de pull-down o pull-up dependiendo de la configuración del Arduino.

## Instalación

### Dependencias Python

```bash
pip install smbus2 RPi.GPIO
```

### Cargar Firmware Arduino

1. Abrir `arduino_firmware.ino` en Arduino IDE
2. Seleccionar placa: **Arduino Uno**
3. Seleccionar puerto COM
4. Cargar el sketch al Arduino

### Verificar Comunicación

```bash
# Verificar que el Arduino aparece en I2C
sudo i2cdetect -y 1

# Debería mostrar 0x08
```

## Uso

El `PlantaHardwareManager` se usa automáticamente cuando se selecciona el modo **"Automático"** o **"Test"** en la HMI.

```python
from src.hardware.planta import PlantaHardwareManager

# Crear instancia
hardware = PlantaHardwareManager()

# Leer sensores
sensors = hardware.read_all_sensors()
print(f"P_colector: {sensors.p_colector} bar")
print(f"P_rama_a: {sensors.p_rama_a} bar")
print(f"P_rama_b: {sensors.p_rama_b} bar")
print(f"Temperatura: {sensors.temperatura} °C")

# Controlar actuadores
hardware.set_motor(True)  # Motor ON
hardware.set_valve_proportional(12.0)  # 12 mA
hardware.set_valve_onoff('rama_a', True)  # Válvula rama A abierta

# Limpiar recursos
hardware.cleanup()
```

## Notas Importantes

- `protocol.py` es necesario para comunicación con Arduino (simulación) y planta real
- El mismo código (`PlantaHardwareManager`) funciona tanto con Arduino como con planta real
- No se requiere código diferente - la interfaz es la misma para ambos casos
- La luz de estado se actualiza automáticamente cuando `p_colector > 5.0 bar`
- El protocolo I2C usa float para representar tensiones (0.0-2.5V)
- Las conversiones tensión↔presión deben ser consistentes entre Python y Arduino

## Simulación Física

El Arduino simula la física del sistema hidráulico:

1. **Presión del colector**: Depende del motor y la válvula proporcional
2. **Transferencia de presión**: Cuando las válvulas ON/OFF están abiertas
3. **Temperatura**: Aumenta cuando el motor está ON
4. **Ruido de sensores**: Ruido realista (vibración, pulsaciones, etc.)

Los parámetros de simulación están definidos en `protocol.py` y deben coincidir con el firmware Arduino.

