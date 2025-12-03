#!/bin/bash
echo "=== CONFIGURACION RAPIDA DEL PROTOTIPO ==="

# Verificar que estamos en el directorio correcto
if [ ! -f "requirements.txt" ]; then
    echo "Error: Ejecutar desde /home/raspberry/banco_pruebas"
    echo "Asegúrate de tener requirements.txt"
    exit 1
fi

echo "1. Instalando dependencias y venv persistente..."
./rpi_setup/install_dependencies.sh

echo ""
echo "2. Instalando servicio systemd para la aplicación..."
./rpi_setup/install_service.sh

echo ""
echo "3. Probando hardware (requiere sensores conectados)..."
VENV_DIR="$HOME/venvs/banco_pruebas_venv"
if [ -d "$VENV_DIR" ]; then
    source "$VENV_DIR/bin/activate"
else
    echo "Error: venv no encontrado en $VENV_DIR"
    echo "Ejecutar nuevamente ./rpi_setup/install_dependencies.sh"
    exit 1
fi
python rpi_setup/test_prototipo_3v3.py
deactivate

echo ""
echo "=== CONFIGURACION COMPLETADA ==="
echo ""
echo "Próximos pasos:"
echo "  1. Reiniciar para validar el servicio: sudo reboot"
echo "  2. Confirmar la IP local (ej. hostname -I) y abrir: http://<ip-local>:8000"
echo ""
echo "Comandos del servicio:"
echo "  - Estado: sudo systemctl status banco_pruebas"
echo "  - Logs:   sudo journalctl -u banco_pruebas -f"
echo "  - Restart: sudo systemctl restart banco_pruebas"
