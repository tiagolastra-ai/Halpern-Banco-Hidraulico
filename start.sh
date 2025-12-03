#!/bin/bash

# Obtener directorio del proyecto
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo "========================================"
echo "  Banco de Pruebas Hidráulicas - HMI"
echo "========================================"
echo ""

# Activar entorno virtual persistente (fuera del proyecto)
if [ -d "$HOME/venvs/banco_pruebas_venv" ]; then
    echo "Activando entorno virtual persistente..."
    source "$HOME/venvs/banco_pruebas_venv/bin/activate"
else
    echo "⚠️  Entorno virtual no encontrado en ~/venvs/banco_pruebas_venv"
    echo "Ejecutar primero: ./rpi_setup/install_dependencies.sh"
    exit 1
fi

echo ""
echo "Iniciando servidor con main_POO..."
echo ""
echo "La aplicación estará disponible en:"
echo "  http://localhost:8000"
echo "  http://<ip-local>:8000 (dirección de la Raspberry en tu red)"
echo ""
echo "Para detener el servidor, presiona Ctrl+C"
echo ""
echo "========================================"
echo ""

# Ejecutar main_POO
python -m src.main_POO



