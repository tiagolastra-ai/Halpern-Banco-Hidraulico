#!/bin/bash
echo "=== INSTALANDO DEPENDENCIAS CON VENV ==="

# Obtener directorio del proyecto
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"
VENV_DIR="$HOME/venvs/banco_pruebas_venv"

# Actualizar sistema
sudo apt update
sudo apt upgrade -y

# Instalar Python 3 y pip
sudo apt install -y python3 python3-pip python3-venv

# Habilitar I2C
sudo raspi-config nonint do_i2c 0

# Instalar herramientas I2C
sudo apt install -y i2c-tools

# Eliminar instalaciones globales previas (limpiar sistema)
echo "Limpiando instalaciones globales previas..."
pip3 uninstall -y adafruit-circuitpython-ads1x15 adafruit-circuitpython-mcp4725 RPi.GPIO fastapi uvicorn sse-starlette jinja2 python-multipart psutil requests 2>/dev/null || true

# Crear entorno virtual persistente si no existe
mkdir -p "$(dirname "$VENV_DIR")"
if [ ! -d "$VENV_DIR" ]; then
    echo "Creando entorno virtual en $VENV_DIR..."
    python3 -m venv "$VENV_DIR"
    echo "✓ Entorno virtual creado"
else
    echo "✓ Entorno virtual persistente ya existe"
fi

# Activar entorno virtual e instalar dependencias
echo "Activando entorno virtual e instalando dependencias..."
source "$VENV_DIR/bin/activate"

# Actualizar pip
pip install --upgrade pip

# Instalar dependencias desde archivo completo
if [ -f "requirements.txt" ]; then
    echo "Instalando dependencias desde requirements.txt..."
    pip install -r requirements.txt
else
    echo "⚠️  requirements.txt no encontrado, usando fallback..."
    pip install adafruit-circuitpython-ads1x15
    pip install adafruit-circuitpython-mcp4725
    pip install RPi.GPIO
    pip install fastapi==0.115.0
    pip install "uvicorn[standard]==0.30.6"
    pip install sse-starlette==2.1.2
    pip install jinja2==3.1.4
    pip install python-multipart==0.0.9
    pip install "psutil>=5.9.0"
    pip install requests==2.31.0
fi

deactivate

echo ""
echo "✓ Dependencias instaladas en $VENV_DIR"
echo "Verificar I2C:"
i2cdetect -y 1
