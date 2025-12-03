#!/bin/bash
# Script para ejecutar pruebas usando el venv

# Obtener directorio del proyecto
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"

# Activar entorno virtual persistente
VENV_DIR="$HOME/venvs/banco_pruebas_venv"
if [ -d "$VENV_DIR" ]; then
    source "$VENV_DIR/bin/activate"
else
    echo "Error: entorno virtual no encontrado en $VENV_DIR"
    echo "Ejecutar primero: ./rpi_setup/install_dependencies.sh"
    exit 1
fi

# Ejecutar test
python rpi_setup/test_prototipo_3v3.py

deactivate












