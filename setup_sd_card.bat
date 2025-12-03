@echo off
echo ========================================
echo CONFIGURACION SD CARD - RASPBERRY PI
echo ========================================
echo.

echo Este script te ayudara a configurar la SD card para la Raspberry Pi
echo.
echo REQUISITOS:
echo - SD card con Raspberry Pi OS Lite instalado
echo - La SD debe aparecer como unidad en Windows
echo.

pause

echo.
echo PASO 1: Habilitar SSH
echo.
echo Creando archivo 'ssh' en la raiz de la SD...
echo. > ssh
echo ✓ Archivo ssh creado
echo.

echo PASO 2: Configurar WiFi temporal
echo.
echo IMPORTANTE: Edita el archivo wpa_supplicant.conf con tus credenciales WiFi
echo.
copy wpa_supplicant.conf.example wpa_supplicant.conf
echo ✓ Archivo wpa_supplicant.conf creado
echo.
echo EDITA wpa_supplicant.conf y reemplaza:
echo   - NOMBRE_DE_TU_WIFI con el nombre de tu red WiFi
echo   - CONTRASEÑA_WIFI con la contraseña de tu red WiFi
echo.

echo PASO 3: Copiar archivos del proyecto
echo.
echo Creando carpeta banco_pruebas en la SD...
mkdir banco_pruebas
echo ✓ Carpeta banco_pruebas creada
echo.

echo Copiando archivos...
xcopy /E /I src banco_pruebas\src
xcopy /E /I rpi_setup banco_pruebas\rpi_setup
copy requirements_rpi.txt banco_pruebas\
echo ✓ Archivos copiados
echo.

echo ========================================
echo CONFIGURACION COMPLETADA
echo ========================================
echo.
echo PROXIMOS PASOS:
echo 1. Editar wpa_supplicant.conf con tus credenciales WiFi
echo 2. Expulsar la SD de forma segura
echo 3. Insertar SD en Raspberry Pi
echo 4. Conectar alimentacion
echo 5. Esperar 2-3 minutos
echo 6. Encontrar IP con scanner de red
echo 7. SSH: ssh pi@[IP_RASPBERRY]
echo.
echo Para encontrar la IP:
echo - Usar Advanced IP Scanner
echo - O acceder al router
echo - Buscar dispositivo "raspberrypi"
echo.

pause
