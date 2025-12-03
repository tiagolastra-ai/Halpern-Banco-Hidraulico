@echo off
echo ========================================
echo   Banco de Pruebas Hidraulicas - HMI
echo ========================================
echo.
echo Iniciando servidor...
echo.
echo La aplicacion estara disponible en:
echo   http://localhost:8000
echo.
echo Para detener el servidor, presiona Ctrl+C
echo.
echo ========================================
echo.

cd src\hmi
python -m uvicorn app:app --reload --host 0.0.0.0 --port 8000

pause



