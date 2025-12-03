#!/bin/bash
# Script de autostart para el banco de pruebas
# Este script se ejecutará al iniciar la Raspberry Pi

# Obtener directorio del proyecto
PROJECT_DIR="/home/raspberry/banco_pruebas"

# Esperar a que la red esté lista
sleep 10

# Cambiar al directorio del proyecto
cd "$PROJECT_DIR" || exit 1

# Activar entorno virtual persistente
VENV_DIR="$HOME/venvs/banco_pruebas_venv"
if [ -d "$VENV_DIR" ]; then
    source "$VENV_DIR/bin/activate"
else
    echo "Error: entorno virtual no encontrado en $VENV_DIR"
    exit 1
fi

# Ejecutar la aplicación principal
python -m src.main_POO












