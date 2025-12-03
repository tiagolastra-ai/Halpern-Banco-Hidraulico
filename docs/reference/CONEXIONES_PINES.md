## Conexión Raspberry Pi ↔ Arduino

### Vista rápida

- Raspberry Pi: modelo con cabecera de 40 pines (ej. Pi Zero 2 / Pi 3 / Pi 4).
- Arduino: placa compatible con Arduino Uno (cabecera digital D0–D13, analógica A0–A5).
- Señales a compartir: bus I²C y cuatro líneas GPIO digitales.
- Siempre unir la masa (`GND`) **antes** de energizar los equipos.

### Tabla de pines

| Función | Raspberry Pi (nº físico) | GPIO Pi | Arduino | Notas |
|---------|--------------------------|---------|---------|-------|
| SDA (I²C) | Pin 3 | GPIO 2 | A4 (SDA) | Bus I²C a 3.3 V, el Arduino actúa como esclavo |
| SCL (I²C) | Pin 5 | GPIO 3 | A5 (SCL) | Bus I²C a 3.3 V, frecuencia estándar 100 kHz |
| GND común | Pin 6 (o cualquier GND) | — | GND | Obligatorio para referencia común |
| Válvula rama A | Pin 11 | GPIO 17 | D2 | HIGH = válvula abierta |
| Válvula rama B | Pin 13 | GPIO 27 | D3 | HIGH = válvula abierta |
| Motor | Pin 15 | GPIO 22 | D4 | HIGH = motor ON |
| Luz estado colector | Pin 16 | GPIO 23 | D5 | HIGH = encendida / parpadeo controlado por Pi |
| Luz estado rama A | Pin 18 | GPIO 24 | D6 | HIGH = encendida / parpadeo controlado por Pi |
| Luz estado rama B | Pin 22 | GPIO 25 | D7 | HIGH = encendida / parpadeo controlado por Pi |

### Recomendaciones prácticas

- **Niveles lógicos:** la Raspberry Pi entrega 3.3 V. El Arduino lee las entradas en modo `INPUT`, por lo que la Pi debe mantener cada señal definida (LOW = OFF, HIGH = ON). Si necesitás un estado seguro, añadí resistencias pull-down externas.
- **Indicadores LED:** si necesitás visualizar los estados, deriva cada GPIO de la Pi a un LED con resistencia (220–470 Ω) hacia GND. No coloques LEDs en serie entre la Pi y el Arduino.
- **Cableado I²C:** mantené los pares SDA/SCL lo más cortos posibles. Para distancias >20 cm, añadí resistencias pull-up externas de 4.7 kΩ hacia 3.3 V.
- **Pruebas de bus:** usa `sudo i2cdetect -y 1` en la Raspberry Pi; el Arduino debe aparecer en la dirección `0x08` cuando el firmware `planta` está cargado.
- **Firmware correcto:** asegurate de cargar `src/hardware/planta/arduino_firmware/arduino_firmware.ino`, que espera tensiones (0–2.5 V) y lee los GPIO desde la Pi.

### Diagrama textual

```
Pi Pin 3  (GPIO2/SDA) ────┐
Pi Pin 5  (GPIO3/SCL) ───┼── Arduino A4 (SDA), A5 (SCL)
Pi Pin 6  (GND)       ────┴── Arduino GND

Pi Pin 11 (GPIO17)    ─────── Arduino D2  (válvula rama A)
Pi Pin 13 (GPIO27)    ─────── Arduino D3  (válvula rama B)
Pi Pin 15 (GPIO22)    ─────── Arduino D4  (motor)
Pi Pin 16 (GPIO23)    ─────── Arduino D5  (luz colector)
Pi Pin 18 (GPIO24)    ─────── Arduino D6  (luz rama A)
Pi Pin 22 (GPIO25)    ─────── Arduino D7  (luz rama B)
```



