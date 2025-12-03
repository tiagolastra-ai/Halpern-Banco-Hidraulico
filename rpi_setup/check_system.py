#!/usr/bin/env python3
"""
Script de verificación del sistema prototipo
Verifica que todos los componentes estén funcionando correctamente
"""

import sys
import subprocess
import time

def check_i2c():
    """Verifica que I2C esté habilitado y los dispositivos estén conectados"""
    print("=== VERIFICANDO I2C ===")
    try:
        result = subprocess.run(['i2cdetect', '-y', '1'], capture_output=True, text=True)
        if result.returncode == 0:
            print("✓ I2C habilitado")
            print("Dispositivos detectados:")
            print(result.stdout)
            
            # Verificar dispositivos esperados
            output = result.stdout
            if '48' in output or '49' in output:
                print("✓ ADS1115 detectado")
            else:
                print("⚠️  ADS1115 no detectado")
                
            if '62' in output or '60' in output:
                print("✓ MCP4725 detectado")
            else:
                print("⚠️  MCP4725 no detectado")
        else:
            print("✗ Error en I2C")
            return False
    except FileNotFoundError:
        print("✗ i2cdetect no encontrado. Instalar: sudo apt install i2c-tools")
        return False
    return True

def check_python_packages():
    """Verifica que los paquetes Python estén instalados"""
    print("\n=== VERIFICANDO PAQUETES PYTHON ===")
    packages = [
        'adafruit_ads1x15',
        'adafruit_mcp4725', 
        'RPi.GPIO',
        'fastapi',
        'uvicorn'
    ]
    
    all_ok = True
    for package in packages:
        try:
            __import__(package)
            print(f"✓ {package}")
        except ImportError:
            print(f"✗ {package} - Instalar: pip3 install {package}")
            all_ok = False
    
    return all_ok

def check_network():
    """Verifica configuración de red"""
    print("\n=== VERIFICANDO RED ===")
    try:
        result = subprocess.run(['ip', 'addr', 'show', 'wlan0'], capture_output=True, text=True)
        if result.returncode == 0:
            print("✓ Interfaz wlan0 encontrada")
            if '192.168.4.1' in result.stdout:
                print("✓ Hotspot configurado (IP: 192.168.4.1)")
            else:
                print("⚠️  Hotspot no activo")
        else:
            print("✗ Interfaz wlan0 no encontrada")
    except:
        print("✗ Error verificando red")

def check_services():
    """Verifica servicios del hotspot"""
    print("\n=== VERIFICANDO SERVICIOS ===")
    services = ['hostapd', 'dnsmasq']
    
    for service in services:
        try:
            result = subprocess.run(['systemctl', 'is-active', service], capture_output=True, text=True)
            if result.stdout.strip() == 'active':
                print(f"✓ {service} activo")
            else:
                print(f"⚠️  {service} no activo")
        except:
            print(f"✗ Error verificando {service}")

def main():
    print("=" * 60)
    print("VERIFICACION DEL SISTEMA PROTOTIPO")
    print("=" * 60)
    
    checks = [
        check_i2c(),
        check_python_packages(),
        check_network(),
        check_services()
    ]
    
    print("\n" + "=" * 60)
    if all(checks):
        print("✓ SISTEMA LISTO")
        print("\nPara usar el sistema:")
        print("  1. Conectar PC a 'BancoPruebas' (password: 12345678)")
        print("  2. Abrir navegador: http://192.168.4.1:8000")
    else:
        print("⚠️  ALGUNOS PROBLEMAS DETECTADOS")
        print("Revisar los mensajes anteriores para solucionarlos")
    
    print("=" * 60)

if __name__ == "__main__":
    main()
