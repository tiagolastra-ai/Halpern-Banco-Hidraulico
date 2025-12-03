# Configuración Raspberry Pi Zero 2 - Prototipo Banco de Pruebas

## Resumen del Plan

Este plan configura una Raspberry Pi Zero 2 con hardware real (ADS1115, MCP4725, 3 potenciómetros B50K) usando hotspot para comunicación directa con PC, sin necesidad de monitor.

**NUEVO: El proyecto ahora usa un entorno virtual (venv) para aislar las dependencias.**

## Hardware Requerido

- Raspberry Pi Zero 2
- ADS1115 (ADC) - alimentación 3.3V
- MCP4725 (DAC) - alimentación 3.3V  
- 3 potenciómetros B50K - alimentación 3.3V
- Conexiones I2C: SDA=Pin3, SCL=Pin5

## Archivos de Configuración

### Scripts de Configuración
- `rpi_setup/install_dependencies.sh` - Instalación de dependencias con venv
- `rpi_setup/quick_setup.sh` - Configuración rápida completa
- `rpi_setup/setup_hotspot.sh` - Configuración del hotspot
- `rpi_setup/autostart_hotspot.sh` - Autostart del hotspot
- `rpi_setup/install_service.sh` - Instalación del servicio systemd
- `rpi_setup/test_prototipo_3v3.py` - Prueba de componentes
- `rpi_setup/check_system.py` - Verificación del sistema
- `rpi_setup/show_connection_info.py` - Información de conexión

### Hardware Manager
- `src/hardware/prototipo_hardware.py` - Gestor de hardware 3.3V

### Configuración
- `requirements.txt` - Dependencias Python completas (con venv)
- `wpa_supplicant.conf.example` - Ejemplo de configuración WiFi

## Flujo de Implementación

### 1. Preparar SD Card (Windows)
1. Insertar SD con Raspberry Pi OS Lite
2. Crear archivo `ssh` vacío en partition boot
3. Crear `wpa_supplicant.conf` con credenciales WiFi
4. Copiar carpeta `banco_pruebas/` completa a partition boot

### 2. Primer Arranque (Sin Monitor)
1. Arrancar Raspberry Pi
2. Encontrar IP con scanner de red
3. Conectar por SSH: `ssh raspberry@<IP>` (o `ssh pi@<IP>` según tu configuración)
4. Mover archivos: `sudo mv /boot/banco_pruebas /home/raspberry/`
5. Dar permisos: `chmod +x rpi_setup/*.sh && chmod +x start.sh`

### 3. Instalación Completa (Recomendado)
```bash
cd /home/raspberry/banco_pruebas
./rpi_setup/quick_setup.sh
```
Esto instalará todo automáticamente: dependencias con venv, hotspot, autostart y servicio systemd.

### 4. Instalación Manual (Paso a Paso)
```bash
cd /home/raspberry/banco_pruebas

# Instalar dependencias con venv
./rpi_setup/install_dependencies.sh

# Configurar hotspot
./rpi_setup/setup_hotspot.sh
./rpi_setup/autostart_hotspot.sh

# Instalar servicio systemd
./rpi_setup/install_service.sh

# Reiniciar
sudo reboot
```

### 5. Usar el Sistema

#### Opción A: Usar el servicio (Recomendado - Autostart)
El servicio se inicia automáticamente al arrancar la Raspberry Pi:
```bash
# Ver estado
sudo systemctl status banco_pruebas

# Ver logs en tiempo real
sudo journalctl -u banco_pruebas -f

# Reiniciar servicio
sudo systemctl restart banco_pruebas
```

#### Opción B: Ejecutar manualmente
```bash
cd /home/raspberry/banco_pruebas
./start.sh
```

#### Acceso a la HMI
1. Conectar PC a red "BancoPruebas" (password: 12345678)
2. Abrir navegador: `http://192.168.4.1:8000`
3. O SSH: `ssh raspberry@192.168.4.1`

### 6. Probar Hardware
```bash
cd /home/raspberry/banco_pruebas
./rpi_setup/test_with_venv.sh
# o manualmente:
source venv/bin/activate
python rpi_setup/test_prototipo_3v3.py
deactivate
```

## Configuración del Hotspot

- **SSID**: BancoPruebas
- **Password**: 12345678
- **IP Raspberry Pi**: 192.168.4.1
- **URL HMI**: http://192.168.4.1:8000

## Ventajas del Hotspot

- IP siempre fija: 192.168.4.1
- No necesita router ni internet
- Funciona en cualquier lugar
- Configuración portátil
- Sin búsqueda de IPs

## Troubleshooting

### Si el hotspot no funciona
```bash
journalctl -u hostapd
sudo systemctl restart hostapd
sudo systemctl restart dnsmasq
```

### Volver a WiFi normal
```bash
sudo systemctl stop hostapd
sudo systemctl stop dnsmasq
sudo systemctl start wpa_supplicant
```

### Verificar I2C
```bash
i2cdetect -y 1
```

Debe mostrar:
- `0x48` o `0x49` (ADS1115)
- `0x62` o `0x60` (MCP4725)

## Entorno Virtual (venv)

El proyecto ahora usa un entorno virtual para aislar las dependencias:
- **Ubicación**: `~/banco_pruebas/venv/`
- **Activación manual**: `source venv/bin/activate`
- **Desactivación**: `deactivate`

### Actualizar Dependencias
```bash
cd /home/raspberry/banco_pruebas
source venv/bin/activate
pip install --upgrade -r requirements.txt
deactivate
```

### Recrear el Entorno Virtual
Si necesitas empezar desde cero:
```bash
cd /home/raspberry/banco_pruebas
rm -rf venv
./rpi_setup/install_dependencies.sh
```

## Comandos Útiles

```bash
# Verificar estado del servicio
sudo systemctl status banco_pruebas

# Detener servicio (para ejecutar manualmente)
sudo systemctl stop banco_pruebas

# Iniciar servicio
sudo systemctl start banco_pruebas

# Ver logs del servicio
sudo journalctl -u banco_pruebas -f

# Ejecutar aplicación manualmente (con venv)
cd /home/raspberry/banco_pruebas
./start.sh

# Verificar sistema completo
./rpi_setup/check_system_with_venv.sh
```
