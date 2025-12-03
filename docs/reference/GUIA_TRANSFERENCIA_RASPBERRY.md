# Guía Rápida: Transferencia y Servicio en Raspberry Pi

## 1. Transferir el proyecto (Windows → Raspberry)

1. **Empaquetar desde PowerShell**
   ```powershell
   tar -czf banco_pruebas_v1.0.0.tar.gz --exclude='venv' --exclude='__pycache__' --exclude='*.pyc' --exclude='data' --exclude='.git' .
   ```
2. **Copiar a la Raspberry (mismo WiFi/LAN)**
   ```powershell
   scp banco_pruebas_v1.0.0.tar.gz raspberry@banco-prueba-hidro:/home/raspberry/
   ```
3. **Extraer en la Raspberry**
   ```bash
   cd /home/raspberry
   rm -rf banco_pruebas
   mkdir -p banco_pruebas
   tar -xzf banco_pruebas_v1.0.0.tar.gz -C banco_pruebas --strip-components=0
   if [ -d "banco_pruebas/banco_pruebas" ]; then
       mv banco_pruebas/banco_pruebas/* banco_pruebas/ 2>/dev/null
       mv banco_pruebas/banco_pruebas/.* banco_pruebas/ 2>/dev/null
       rmdir banco_pruebas/banco_pruebas
   fi
   rm banco_pruebas_v1.0.0.tar.gz
   cd banco_pruebas
   chmod +x start.sh rpi_setup/*.sh
   ```

> Consejo: si tu red ya resuelve `banco-prueba-hidro`, usá ese hostname directo en `ssh`, `scp` y el navegador.

---

## 2. Dependencias y entorno virtual persistente

### Opción recomendada (script)
```bash
cd /home/raspberry/banco_pruebas
./rpi_setup/install_dependencies.sh
```
Este script:
- Actualiza apt, instala Python/venv e I2C-tools.
- Habilita I2C por raspi-config.
- Crea/actualiza el venv persistente en `~/venvs/banco_pruebas_venv`.
- Instala `requirements.txt`.

### Opción manual
```bash
mkdir -p ~/venvs
python3 -m venv ~/venvs/banco_pruebas_venv
source ~/venvs/banco_pruebas_venv/bin/activate
pip install --upgrade pip
pip install -r /home/raspberry/banco_pruebas/requirements.txt
deactivate
```

Verificar I2C:
```bash
i2cdetect -y 1
```

---

## 3. Servicio systemd

1. **Revisar `rpi_setup/banco_pruebas.service`**  
   - `ExecStart` debe apuntar al módulo deseado (`python -m src.main_POO`).  
   - `Environment` y rutas deben usar `~/venvs/banco_pruebas_venv`.
2. **Instalar o actualizar la unidad**
   ```bash
   cd /home/raspberry/banco_pruebas
   ./rpi_setup/install_service.sh
   ```
3. **Arrancar / verificar**
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now banco_pruebas
   sudo systemctl status banco_pruebas
   sudo journalctl -u banco_pruebas -f    # logs tiempo real
   ```

---

## 4. Operación diaria

- El servicio arranca automáticamente tras un reboot.
- Accedé a la HMI con `http://<ip-local>:8000` o `http://banco-prueba-hidro:8000`.
- Comandos útiles:
  ```bash
  sudo systemctl status banco_pruebas
  sudo systemctl restart banco_pruebas
  sudo systemctl stop banco_pruebas
  sudo journalctl -u banco_pruebas -f
  ```
- Ejecución manual (cuando el servicio esté detenido):
  ```bash
  cd /home/raspberry/banco_pruebas
  ./start.sh
  ```

---

## 5. Actualizar versión del proyecto

1. **Desde Windows**
   ```powershell
   tar -czf banco_pruebas_v1.0.0.tar.gz --exclude='venv' --exclude='__pycache__' --exclude='*.pyc' --exclude='data' --exclude='.git' .
  scp banco_pruebas_v1.0.0.tar.gz raspberry@banco-prueba-hidro:/home/raspberry/
   ```
2. **En la Raspberry**
   ```bash
   sudo systemctl stop banco_pruebas 2>/dev/null || true
   PORT=8000; PIDS=$(lsof -ti:$PORT 2>/dev/null || fuser $PORT/tcp 2>/dev/null | awk '{print $1}'); [ ! -z "$PIDS" ] && for PID in $PIDS; do kill -9 $PID 2>/dev/null; done

   cd /home/raspberry
   rm -rf banco_pruebas/*
   mkdir -p banco_pruebas
   tar -xzf banco_pruebas_v1.0.0.tar.gz -C banco_pruebas --strip-components=0
   if [ -d "banco_pruebas/banco_pruebas" ]; then
       mv banco_pruebas/banco_pruebas/* banco_pruebas/ 2>/dev/null
       mv banco_pruebas/banco_pruebas/.* banco_pruebas/ 2>/dev/null
       rmdir banco_pruebas/banco_pruebas
   fi
   rm banco_pruebas_v1.0.0.tar.gz
   cd banco_pruebas
   chmod +x start.sh rpi_setup/*.sh

   source ~/venvs/banco_pruebas_venv/bin/activate
   pip install --upgrade -r requirements.txt
   deactivate

   ./rpi_setup/install_service.sh      # asegura que el servicio tome la nueva ruta
   sudo systemctl restart banco_pruebas
   ```

---

## 6. Pruebas rápidas de hardware

```bash
cd /home/raspberry/banco_pruebas
./rpi_setup/test_with_venv.sh
```

---

## 7. Troubleshooting

- **venv no encontrado**
  ```bash
  mkdir -p ~/venvs
  python3 -m venv ~/venvs/banco_pruebas_venv
  source ~/venvs/banco_pruebas_venv/bin/activate
  pip install -r /home/raspberry/banco_pruebas/requirements.txt
  deactivate
  ```
- **Puerto 8000 ocupado**
  ```bash
  PORT=8000; PIDS=$(lsof -ti:$PORT 2>/dev/null || fuser $PORT/tcp 2>/dev/null | awk '{print $1}'); [ ! -z "$PIDS" ] && for PID in $PIDS; do kill -9 $PID 2>/dev/null; done
  ```
- **Verificar I2C**
  ```bash
  i2cdetect -y 1
  ```
