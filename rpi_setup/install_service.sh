#!/bin/bash
echo "=== INSTALANDO SERVICIO SYSTEMD ==="

# Obtener directorio del proyecto
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

# Ruta completa del servicio
SERVICE_FILE="$SCRIPT_DIR/banco_pruebas.service"

# Copiar archivo de servicio
sudo cp "$SERVICE_FILE" /etc/systemd/system/banco_pruebas.service

# Recargar systemd
sudo systemctl daemon-reload

# Habilitar servicio para que inicie al arrancar
sudo systemctl enable banco_pruebas.service

echo "✓ Servicio instalado y habilitado"
echo ""
echo "Comandos útiles:"
echo "  Iniciar:   sudo systemctl start banco_pruebas"
echo "  Detener:   sudo systemctl stop banco_pruebas"
echo "  Estado:    sudo systemctl status banco_pruebas"
echo "  Ver logs:  sudo journalctl -u banco_pruebas -f"
echo "  Deshabilitar: sudo systemctl disable banco_pruebas"













