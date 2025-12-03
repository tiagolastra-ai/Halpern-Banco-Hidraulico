#!/bin/bash
echo "=== CONFIGURANDO HOTSPOT ==="

# Instalar dependencias
sudo apt update
sudo apt install -y hostapd dnsmasq

# Detener servicios para configuración
sudo systemctl stop hostapd
sudo systemctl stop dnsmasq

# Configurar hostapd
sudo tee /etc/hostapd/hostapd.conf > /dev/null <<EOF
interface=wlan0
driver=nl80211
ssid=BancoPruebas
hw_mode=g
channel=7
wmm_enabled=0
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=12345678
wpa_key_mgmt=WPA-PSK
wpa_pairwise=TKIP
rsn_pairwise=CCMP
EOF

# Configurar dnsmasq
sudo tee /etc/dnsmasq.conf > /dev/null <<EOF
interface=wlan0
dhcp-range=192.168.4.2,192.168.4.20,255.255.255.0,24h
domain=local
address=/bancopruebas.local/192.168.4.1
EOF

# Configurar IP estática para wlan0
sudo tee -a /etc/dhcpcd.conf > /dev/null <<EOF

# Hotspot configuration
interface wlan0
static ip_address=192.168.4.1/24
nohook wpa_supplicant
EOF

# Habilitar servicios
sudo systemctl unmask hostapd
sudo systemctl enable hostapd
sudo systemctl enable dnsmasq

echo "✓ Hotspot configurado"
echo "  - SSID: BancoPruebas"
echo "  - Password: 12345678"
echo "  - IP: 192.168.4.1"
echo "  - Reiniciar para aplicar: sudo reboot"
