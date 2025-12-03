#!/bin/bash
# Agregar al final de /etc/rc.local (antes de exit 0)
echo "Configurando autostart del hotspot..."
sudo sed -i '/^exit 0/i \# Start hotspot\nsleep 5\nsystemctl start hostapd\nsystemctl start dnsmasq' /etc/rc.local
echo "✓ Autostart configurado"
