import csv
import io

from pathlib import Path

from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from starlette.responses import StreamingResponse
import asyncio
import json
import time
import random
import re
from datetime import datetime, timedelta
import os
from typing import Any, AsyncGenerator, Dict, Optional, List
import queue
import psutil
from src.config import APP_VERSION, SAMPLE_FREQUENCY_HZ, DISPLAY_FREQUENCY, MEMORY_WINDOW_MINUTES
from src.persistence.dual_storage import DualStorageManager
from src.persistence.database_schema import DatabaseSchema
from src.models.test_model import Test

TEMPLATES_DIR = Path('src/hmi/templates')
DASHBOARD_TEMPLATE_PATH = TEMPLATES_DIR / 'dashboard.html'
DEFAULT_DASHBOARD_HTML = """<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Banco de Pruebas - HMI</title>
    <style>
      body { font-family: Arial, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 2rem; }
      .card { max-width: 720px; margin: 0 auto; padding: 2rem; background: rgba(15,23,42,0.85); border-radius: 16px; border: 1px solid rgba(248,250,252,0.1); box-shadow: 0 15px 40px rgba(15,23,42,0.5); }
      h1 { margin-top: 0; font-size: 1.8rem; color: #38bdf8; }
      p { line-height: 1.6; color: #cbd5f5; }
      code, .badge { font-family: "JetBrains Mono", monospace; background: rgba(15,23,42,0.8); border-radius: 6px; padding: 0.15rem 0.4rem; color: #f472b6; }
      .cta { margin-top: 1.6rem; display: flex; gap: 1rem; flex-wrap: wrap; }
      .cta a { text-decoration: none; }
      .btn { display: inline-block; padding: 0.7rem 1.5rem; border-radius: 999px; background: linear-gradient(92deg,#2563eb,#9333ea); color: white; font-weight: 600; letter-spacing: 0.02em; border: none; cursor: pointer; transition: transform 0.2s ease, box-shadow 0.2s ease; box-shadow: 0 10px 25px rgba(59,130,246,0.35); }
      .btn:hover { transform: translateY(-1px); box-shadow: 0 15px 35px rgba(99,102,241,0.4); }
      .status { margin-top: 1rem; padding: 0.6rem 1rem; border-radius: 10px; border: 1px solid rgba(56,189,248,0.3); background: rgba(56,189,248,0.1); color: #38bdf8; }
      ul { padding-left: 1.1rem; }
      li { margin-bottom: 0.4rem; }
      footer { margin-top: 2rem; font-size: 0.85rem; color: rgba(248,250,252,0.6); text-align: center; }
    </style>
  </head>
  <body>
    <div class="card">
      <h1>Banco de Pruebas Hidráulicas - HMI</h1>
      <p>
        La interfaz no se pudo cargar porque falta el archivo <code>dashboard.html</code>.<br />
        Generamos esta versión mínima automáticamente para que puedas validar que el servidor FastAPI esté en marcha (versión {{ app_version }}).
      </p>
      <div class="status">
        Si ves este mensaje en producción, asegurate de copiar <code>src/hmi/templates/dashboard.html</code> y los assets de <code>src/hmi/static/</code> en la Raspberry.
      </div>
      <h3>Pasos sugeridos</h3>
      <ul>
        <li>Verificá la carpeta <code>src/hmi/templates/</code> en la Raspberry.</li>
        <li>Copiá nuevamente el proyecto usando la guía de transferencia.</li>
        <li>Reiniciá el servicio: <code>sudo systemctl restart banco_pruebas</code>.</li>
      </ul>
      <div class="cta">
        <a class="btn" href="https://github.com/" target="_blank" rel="noopener">Ver documentación</a>
      </div>
      <footer>Banco de Pruebas • HMI FastAPI</footer>
    </div>
  </body>
</html>
"""

def ensure_dashboard_template():
    """Garantiza que exista un dashboard.html básico para evitar fallos en producción."""
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    if not DASHBOARD_TEMPLATE_PATH.exists():
        DASHBOARD_TEMPLATE_PATH.write_text(DEFAULT_DASHBOARD_HTML, encoding='utf-8')


ensure_dashboard_template()

app = FastAPI(title='Banco de Prueba HMI - Halpern')

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
app.mount('/static', StaticFiles(directory='src/hmi/static'), name='static')


def generate_test_id(operator: str, test_type: str, existing_ids: Optional[set] = None) -> str:
    """
    Genera un ID descriptivo para el test.
    Incrementa automáticamente si ya existe un ID idéntico.
    
    Formato: T-YYYYMMDD-HHMMSS-TIPO-OPERADOR
    
    Args:
        operator: Nombre del operario (ej: "Juan Perez" → "Juan_Perez")
        test_type: Tipo de test ('6m', '1h', '1000h', 'custom')
        existing_ids: Set de IDs existentes para verificar colisiones (opcional)
    
    Returns:
        ID como "T-20251023-143022-6m-Juan_Perez" o "T-20251023-143022-6m-Juan_Perez-2" si ya existe
    """
    # Fecha y hora
    now = datetime.now()
    date_str = now.strftime('%Y%m%d')
    time_str = now.strftime('%H%M%S')
    
    # Normalizar tipo de test
    test_type_clean = (test_type or 'custom').strip().lower()
    test_type_clean = re.sub(r'\s+', '_', test_type_clean)
    type_token = re.sub(r'[^a-z0-9_-]', '', test_type_clean)
    if not type_token:
        type_token = 'custom'

    # Nombre operario → nombre completo con guiones bajos
    # Limpiar y normalizar el nombre del operador
    operator_clean = operator.strip()
    # Reemplazar espacios múltiples por uno solo
    operator_clean = re.sub(r'\s+', ' ', operator_clean)
    # Reemplazar espacios por guiones bajos
    operator_name = operator_clean.replace(' ', '_')
    # Eliminar caracteres no válidos para IDs (mantener letras, números, guiones y guiones bajos)
    operator_name = re.sub(r'[^a-zA-Z0-9_-]', '', operator_name)
    # Si está vacío después de limpiar, usar "Operador"
    if not operator_name:
        operator_name = "Operador"
    
    # ID base: T-YYYYMMDD-HHMMSS-tipo-Nombre_Completo
    base_id = f"T-{date_str}-{time_str}-{type_token}-{operator_name}"
    
    # Si no hay IDs existentes o no hay colisión, retornar base
    if existing_ids is None:
        return base_id
    
    # Verificar si existe y buscar variante disponible
    if base_id not in existing_ids:
        return base_id
    
    # Incrementar hasta encontrar uno disponible
    counter = 2
    while True:
        variant_id = f"{base_id}-{counter}"
        if variant_id not in existing_ids:
            return variant_id
        counter += 1


@app.get('/', response_class=HTMLResponse)
async def dashboard(request: Request):
    context = {
        'request': request,
        'app_version': APP_VERSION,
    }
    return templates.TemplateResponse('dashboard.html', context)


# Estado en memoria de los ensayos activos
_tests: Dict[str, dict] = {}
_test_lock = asyncio.Lock()
_sample_interval = 1.0 / SAMPLE_FREQUENCY_HZ

# Queue para recibir datos del control loop (hardware real o mock)
_hardware_data_queue: Optional[queue.Queue] = None
_command_queue: Optional[queue.Queue] = None
_use_real_hardware_data = False

# ✅ Estado global compartido del último hardware recibido
# Esto permite que todos los clientes reciban los últimos datos incluso cuando la cola está vacía
_last_hardware_state: Dict[str, dict] = {
    'sensors': {},
    'actuators': {},
    'system': {}
}
_last_hardware_lock = asyncio.Lock()

# Histórico de ensayos (simulado)
_historical_tests: List[dict] = []


def log_memory_and_frequency():
    """Log del uso de memoria y frecuencia de actualización."""
    memory = psutil.virtual_memory()
    print(f"[HMI] Memoria: {memory.percent:.1f}% usado, "
          f"{memory.available/1024/1024:.1f} MB disponible")


def get_memory_window_ms(test_type: str) -> int:
    """Calcula la ventana de memoria en ms según tipo de ensayo."""
    window_minutes = MEMORY_WINDOW_MINUTES.get(test_type, 5)
    return window_minutes * 60 * 1000


def _generate_mock_historical_data(count: int = 100) -> List[dict]:
    """Genera datos históricos de ensayos para demostración."""
    operators = ['Ana García', 'Luis Martínez', 'Sofía López', 'Carlos Ruiz', 'María Fernández', 'Pedro Sánchez']
    types = ['6m', '1h', '1000h', 'custom']
    statuses = ['Completado', 'Fallido', 'Abortado']
    
    historical = []
    today = datetime.now()
    
    for i in range(count):
        days_ago = random.randint(0, 90)
        test_date = today - timedelta(days=days_ago, hours=random.randint(0, 23), minutes=random.randint(0, 59))
        
        estado = random.choices(statuses, weights=[75, 15, 10])[0]
        tipo = random.choice(types)
        operador = random.choice(operators)
        pn = None if tipo == 'custom' else (16 if tipo == '6m' else 10)
        pe = random.randint(20, 70)
        
        # Generar datos de presión simulados
        pressure_data = []
        for t in range(100):
            pressure_data.append({
                'time': t,
                'pressure': pe + random.uniform(-2, 2) + (2 * (t % 10) / 10),
                'setpoint': pe
            })
        
        # Usar el nuevo formato descriptivo para el ID (sin contador)
        # Simular que la fecha/hora del test fue en el pasado
        date_str = test_date.strftime('%Y%m%d')
        time_str = test_date.strftime('%H%M%S')
        
        # Generar iniciales del operador
        names = operador.upper().strip().split()
        if len(names) >= 2:
            initials = names[0][0] + names[1][0]
        elif len(names) == 1:
            initials = names[0][:2].upper()
        else:
            initials = "OP"
        
        tipo_token = tipo.lower().replace(' ', '_')
        test_id = f"T-{date_str}-{time_str}-{tipo_token}-{initials}"
        
        historical.append({
            'id': test_id,
            'tipo': tipo,
            'pn': pn,
            'pe': pe,
            'estado': estado,
            'operador': operador,
            'duracion_h': random.uniform(0.5, 10) if estado != 'Abortado' else random.uniform(0.1, 2),
            'presion_bar': pe + random.uniform(-1, 1),
            'fluid_temp': random.uniform(20, 30),
            'motor': 'ON' if random.random() > 0.1 else 'OFF',
            'valvula': random.randint(0, 100),
            'timestamp': test_date.isoformat(),
            'observaciones': '',
            'pressureData': pressure_data
        })
    
    return sorted(historical, key=lambda x: x['timestamp'], reverse=True)


# Inicializar datos históricos
_historical_tests = _generate_mock_historical_data(100)


def set_hardware_data_queue(data_queue: queue.Queue, command_queue: Optional[queue.Queue] = None) -> None:
    """
    Conecta las queues de comunicación con el control loop.
    
    Args:
        data_queue: Queue que recibe datos del control loop
        command_queue: Queue para enviar comandos al control loop (opcional)
    """
    global _hardware_data_queue, _command_queue, _use_real_hardware_data
    _hardware_data_queue = data_queue
    _command_queue = command_queue
    _use_real_hardware_data = True
    print("✓ HMI conectada a datos reales del hardware")
    if command_queue:
        print("✓ Cola de comandos habilitada")


def set_storage_manager(storage_manager):
    """
    Conecta el storage manager del control loop con la HMI.
    
    Args:
        storage_manager: DualStorageManager del control loop
    """
    global _storage_manager
    _storage_manager = storage_manager
    print("✓ HMI conectada al sistema de persistencia")


async def pressure_stream() -> AsyncGenerator[bytes, None]:
    """Emite el listado de ensayos en curso para que la HMI lo pinte."""
    last_log_time = 0
    
    while True:
        # Siempre enviar tests actualizados
        async with _test_lock:
            tests_snapshot = list(_tests.values())
        
        # Determinar frecuencia y ventana según tipo de ensayo activo
        if tests_snapshot:
            test_type = tests_snapshot[0].get('test_type', '6m')
            # Usar frecuencia variable según tipo de ensayo
            interval = DISPLAY_FREQUENCY.get(test_type, 1.0)
            window_ms = get_memory_window_ms(test_type)
            
            # Log cada 30 segundos con información completa
            current_time = time.time()
            if current_time - last_log_time >= 30:
                window_minutes = window_ms / (60 * 1000)
                print(f"[HMI] Ensayo: {test_type}, frecuencia: {interval:.1f}s, "
                      f"ventana: {window_minutes:.0f}min, tests: {len(tests_snapshot)}")
                log_memory_and_frequency()
                last_log_time = current_time
        else:
            # Sin ensayos activos, usar frecuencia por defecto
            interval = 1.0
            window_ms = 5 * 60 * 1000  # Default 5 minutos
        
        # Si hay datos reales del hardware, incluirlos
        tests_to_remove = []
        if _use_real_hardware_data and _hardware_data_queue:
            try:
                # Non-blocking get con timeout pequeño
                hardware_data = _hardware_data_queue.get(block=False)
                
                # ✅ MEZCLAR DATOS: Usar tests locales pero actualizar con datos del controlador
                tests_from_controller = hardware_data.get('tests', [])
                
                # Actualizar tests locales con datos del controlador
                # ✅ ACTUALIZAR SOLO campos necesarios para el frontend (filtro explícito)
                campos_protegidos = {
                    'test_id',
                    'branch_id', 'branch',
                    'operator',
                    'test_type',
                    'mode',
                    'setpoint_bar', 'pe_bar', 'pn_bar', 'alpha',
                    'created_at', 'updated_at',
                    # HMI-only (no modificables por el controlador)
                    'diameter_mm', 'thickness_mm', 'designacion_tubo', 'nro_lote',
                }
                
                # Lista explícita de campos permitidos para enviar al frontend
                # Estos son los únicos campos que el frontend realmente necesita
                campos_para_frontend = {
                    # Estado y control
                    'state',
                    # Datos de sensores
                    'pressure_bar', 'temperature',
                    # Tiempos simplificados
                    'duration_seconds',  # ✅ Tiempo transcurrido del cronómetro
                    'elapsed_time_display',  # Tiempo formateado para UI
                    # Estados de actuadores
                    'valve_rama_a', 'valve_rama_b',
                    # Eventos y finalización
                    'completion_reason', 'repress_count', 'blackout_events',
                    # Información adicional de control
                    'wait_purpose', 'context',
                }
                
                for controller_test in tests_from_controller:
                    test_id = controller_test.get('test_id')
                    if not test_id:
                        continue

                    # Validar que controller_test es un diccionario
                    if not isinstance(controller_test, dict):
                        print(f"⚠️ [HMI] controller_test no es un dict: {type(controller_test)}")
                        continue

                    # Si el test no existe en memoria (ej. recovery post-blackout), crear entrada base
                    if test_id not in _tests:
                        base_entry = {
                            'test_id': test_id,
                            'branch_id': controller_test.get('branch_id'),
                            'branch': controller_test.get('branch') or controller_test.get('branch_id'),
                            'operator': controller_test.get('operator'),
                            'test_type': controller_test.get('test_type'),
                            'unit': controller_test.get('unit', 'bar'),
                            'setpoint_bar': controller_test.get('setpoint_bar') or controller_test.get('pe_bar'),
                            'pe_bar': controller_test.get('pe_bar'),
                            'pn_bar': controller_test.get('pn_bar'),
                            'alpha': controller_test.get('alpha'),
                            'mode': controller_test.get('mode', 'test'),
                            'created_at': controller_test.get('created_at') or time.time(),
                            'updated_at': controller_test.get('updated_at') or time.time(),
                            # Campos HMI-only
                            'diameter_mm': controller_test.get('diameter_mm'),
                            'thickness_mm': controller_test.get('thickness_mm'),
                            'designacion_tubo': controller_test.get('designacion_tubo'),
                            'nro_lote': controller_test.get('nro_lote'),
                        }
                        _tests[test_id] = base_entry

                    # Actualizar solo campos permitidos para frontend (y que no sean protegidos)
                    try:
                        for key, value in controller_test.items():
                            # Solo actualizar si:
                            # 1. No es campo protegido (configuración HMI)
                            # 2. Está en la lista de campos permitidos para frontend
                            if key not in campos_protegidos and key in campos_para_frontend:
                                _tests[test_id][key] = value
                        
                        # Si el controlador indica que el cleanup terminó, marcar para eliminar
                        state = controller_test.get('state')
                        if state in {'completed_cleanup', 'aborted_cleanup'}:
                            tests_to_remove.append(test_id)
                    except Exception as e:
                        print(f"⚠️ [HMI] Error actualizando campos del test {test_id}: {e}")
                        continue  # Continuar con siguiente test en lugar de romper todo
                
                # Actualizar snapshot con datos frescos
                async with _test_lock:
                    tests_snapshot = list(_tests.values())
                
                # ✅ ACTUALIZAR estado global compartido
                async with _last_hardware_lock:
                    if hardware_data.get('sensors'):
                        _last_hardware_state['sensors'] = hardware_data['sensors']
                    if hardware_data.get('actuators'):
                        _last_hardware_state['actuators'] = hardware_data['actuators']
                    if hardware_data.get('system'):
                        _last_hardware_state['system'] = hardware_data['system']
                
                payload = {
                    't': int(time.time() * 1000),
                    'tests': tests_snapshot,  # ← USAR TESTS ACTUALIZADOS
                    'memory_window_ms': window_ms,  # ← Agregar información de ventana
                    'system': hardware_data.get('system', {}),
                    'sensors': hardware_data.get('sensors', {}),
                    'actuators': hardware_data.get('actuators', {})
                }
            except queue.Empty:
                # No hay datos nuevos de hardware, pero usar último estado conocido
                # Esto asegura que todos los clientes reciban datos incluso cuando la cola está vacía
                async with _last_hardware_lock:
                    last_sensors = _last_hardware_state.get('sensors', {})
                    last_actuators = _last_hardware_state.get('actuators', {})
                    last_system = _last_hardware_state.get('system', {})
                
                payload = {
                    't': int(time.time() * 1000),
                    'tests': tests_snapshot,
                    'memory_window_ms': window_ms,  # ← Agregar información de ventana
                    'sensors': last_sensors,  # ✅ Incluir último estado conocido
                    'actuators': last_actuators,  # ✅ Incluir último estado conocido
                    'system': last_system  # ✅ Incluir último estado conocido
                }
        else:
            # Modo simulado original
            payload = {
                't': int(time.time() * 1000),
                'tests': tests_snapshot,
                'memory_window_ms': window_ms,  # ← Agregar información de ventana
            }
        
        yield f"data: {json.dumps(payload)}\n\n".encode('utf-8')

        # Remover tests ya completados una vez enviado el estado final
        if tests_to_remove:
            async with _test_lock:
                for test_id in tests_to_remove:
                    test_entry = _tests.get(test_id)
                    if test_entry and test_entry.get('state') in {'completed_cleanup', 'aborted_cleanup'}:
                        _tests.pop(test_id, None)
        
        # ✅ USAR FRECUENCIA VARIABLE según tipo de ensayo
        await asyncio.sleep(interval)


@app.get('/stream/pressure')
async def stream_pressure():
    return StreamingResponse(pressure_stream(), media_type='text/event-stream')


@app.post('/api/test/start')
async def start_test(payload: dict):
    branch_id = payload.get('branch_id')
    if not branch_id:
        return {'ok': False, 'reason': 'missing_branch'}

    candidates = (
        payload.get('pressure_setpoint_bar'),
        payload.get('pressure_target'),
        payload.get('pe_bar'),
    )
    setpoint = next((val for val in map(_coerce_float, candidates) if val is not None), 0.0)
    setpoint = max(0.0, min(200.0, setpoint))

    # Generar ID descriptivo si no se proporciona uno
    if not payload.get('test_id'):
        operator = payload.get('operator', 'Unknown')
        test_type = payload.get('test_type', 'custom')
        # Obtener IDs existentes para evitar colisiones
        async with _test_lock:
            existing_ids = set(_tests.keys())
        test_id = generate_test_id(operator, test_type, existing_ids)
    else:
        test_id = payload.get('test_id')
    
    now = time.time()
    mode = payload.get('mode', 'test')
    mode_normalized = mode.lower() if isinstance(mode, str) else ''
    
    entry = {
        'test_id': test_id,
        'branch_id': branch_id,
        'operator': payload.get('operator'),
        'test_type': payload.get('test_type'),
        'unit': payload.get('unit', 'bar'),
        'setpoint_bar': setpoint,
        'pressure_bar': None,
        'valve_pct': 0.0,
        'mode': mode,
        # ✅ ELIMINAR: 'status': 'running',
        # El estado vendrá del controlador a través de state
        'created_at': now,
        'updated_at': now,
        'alpha': payload.get('alpha'),
        'pn_bar': payload.get('pn_bar'),
        'pe_bar': payload.get('pe_bar'),
        # HMI-only
        'diameter_mm': payload.get('diameter_mm'),
        'thickness_mm': payload.get('thickness_mm'),
        'designacion_tubo': payload.get('designacion_tubo'),
        'nro_lote': payload.get('nro_lote'),
    }

    async with _test_lock:
        _tests[test_id] = entry
    
    print(f"✓ Test creado: {test_id}, branch={branch_id}, setpoint={setpoint}bar, mode={mode}")
    
    # Si hay cola de comandos y es modo simulación, enviar comando al control loop
    if _command_queue and mode_normalized in ('simulation', 'test', 'automatico'):
        # Calcular duración según tipo de test
        test_type = payload.get('test_type', '6m')
        duration_seconds = None
        
        if test_type == '6m':
            duration_seconds = 6 * 60  # 6 minutos
        elif test_type == '1h':
            duration_seconds = 60 * 60  # 1 hora  
        elif test_type == '1000h':
            duration_seconds = 1000 * 60 * 60  # 1000 horas
        elif test_type == 'custom':
            # Para custom, usar duración personalizada si se proporciona
            duration_seconds = payload.get('duration_seconds')
        
        try:
            _command_queue.put_nowait({
                'cmd': 'START_TEST',
                'test_id': test_id,
                'branch_id': branch_id,
                'setpoint': setpoint,
                'mode': mode,
                'test_type': test_type,  # Agregar tipo
                'duration_seconds': duration_seconds,  # Agregar duración
                'operator': payload.get('operator', 'Unknown'),  # ✅ Agregar operador
                'pn_bar': payload.get('pn_bar', 0),  # ✅ Agregar presión nominal
                'pe_bar': payload.get('pe_bar', 0),  # ✅ Agregar presión de ensayo
                'designacion_tubo': payload.get('designacion_tubo'),
                'nro_lote': payload.get('nro_lote')
            })
            print(f"✓ Comando enviado al control loop: START_TEST {branch_id}, setpoint={setpoint}bar, tipo={test_type}, duración={duration_seconds}s, operador={payload.get('operator', 'Unknown')}")
        except queue.Full:
            print("⚠️ Cola de comandos llena")

    return {'ok': True, 'test': entry}


@app.post('/api/test/abort')
async def abort_test(payload: dict):
    test_id = payload.get('test_id')
    if not test_id:
        return {'ok': False, 'reason': 'missing_test_id'}

    async with _test_lock:
        entry = _tests.get(test_id)
        if not entry:
            return {'ok': False, 'reason': 'not_found'}
        # ✅ ELIMINAR: entry['status'] = 'aborted'
        # El estado vendrá del controlador a través de state cuando llegue a aborted_cleanup
        entry['ended_at'] = time.time()
        entry['updated_at'] = entry['ended_at']
    
    # Enviar comando de aborto al control loop
    if _command_queue:
        try:
            _command_queue.put_nowait({
                'cmd': 'ABORT_TEST',
                'test_id': test_id
            })
            print(f"[HMI] Comando ABORT enviado para test {test_id}")
        except Exception as e:
            print(f"[HMI] Error enviando comando ABORT: {e}")
    else:
        print(f"[HMI] ⚠️ No hay cola de comandos disponible para aborto")
    
    return {'ok': True, 'test': entry}


@app.post('/api/valve')
async def set_valve(payload: dict):
    value = payload.get('value', 0.0) if isinstance(payload, dict) else 0.0
    test_id = payload.get('test_id') if isinstance(payload, dict) else None
    v = max(0.0, min(100.0, float(value)))
    if test_id:
        async with _test_lock:
            if test_id in _tests:
                _tests[test_id]['valve_pct'] = v
                _tests[test_id]['updated_at'] = time.time()
    return {'ok': True, 'valve_pct': v}


@app.post('/api/vent')
async def set_vent(payload: dict):
    state_value = payload.get('state_value') if isinstance(payload, dict) else None
    test_id = payload.get('test_id') if isinstance(payload, dict) else None
    if test_id and state_value:
        async with _test_lock:
            if test_id in _tests:
                _tests[test_id]['vent_state'] = state_value
                _tests[test_id]['updated_at'] = time.time()
    return {'ok': True, 'vent': state_value, 'test_id': test_id}


@app.post('/api/motor')
async def set_motor(payload: dict):
    state_value = payload.get('state_value') if isinstance(payload, dict) else None
    test_id = payload.get('test_id') if isinstance(payload, dict) else None
    if test_id and state_value:
        async with _test_lock:
            if test_id in _tests:
                _tests[test_id]['motor_state'] = state_value
                _tests[test_id]['updated_at'] = time.time()
    return {'ok': True, 'motor': state_value, 'test_id': test_id}


@app.post('/api/mode')
async def set_mode(payload: dict):
    mode = payload.get('mode') if isinstance(payload, dict) else None
    test_id = payload.get('test_id') if isinstance(payload, dict) else None
    if mode not in ('manual', 'test'):
        return {'ok': False, 'reason': 'invalid_mode'}
    if test_id:
        async with _test_lock:
            if test_id in _tests:
                _tests[test_id]['mode'] = mode
                _tests[test_id]['updated_at'] = time.time()
    return {'ok': True, 'mode': mode, 'test_id': test_id}


def _coerce_float(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ========== ENDPOINTS DE HISTÓRICO ==========

def _convert_timestamp_to_seconds(timestamp_str: str, start_timestamp_str: str) -> float:
    """
    Convierte timestamp a segundos desde el inicio del test
    Maneja tanto formato HH:MM:SS como ISO completo automáticamente
    
    Args:
        timestamp_str: Timestamp actual (HH:MM:SS o ISO)
        start_timestamp_str: Timestamp de inicio (HH:MM:SS o ISO)
    
    Returns:
        Segundos transcurridos desde el inicio
    """
    try:
        from datetime import datetime
        
        # Función auxiliar para parsear cualquier formato
        def parse_timestamp(ts_str):
            # Si contiene 'T', es formato ISO
            if 'T' in ts_str:
                return datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
            # Si no, es formato HH:MM:SS
            else:
                return datetime.strptime(ts_str, '%H:%M:%S')
        
        current = parse_timestamp(timestamp_str)
        start = parse_timestamp(start_timestamp_str)
        
        # Si ambos son formato HH:MM:SS, usar fecha de hoy
        if 'T' not in timestamp_str and 'T' not in start_timestamp_str:
            today = datetime.now().date()
            current = current.replace(year=today.year, month=today.month, day=today.day)
            start = start.replace(year=today.year, month=today.month, day=today.day)
        
        # Calcular diferencia en segundos
        diff = current - start
        
        # Manejar caso donde el día cambia (timestamp cruza medianoche)
        if diff.total_seconds() < 0:
            # Asumir que es el día siguiente
            diff = diff + timedelta(days=1)
        
        return diff.total_seconds()
    except Exception as e:
        print(f"Error convirtiendo timestamp {timestamp_str}: {e}")
        return 0.0


def _get_real_pressure_data(test_id: str) -> dict:
    """
    Obtiene los datos reales de presión de la base de datos para un test
    Retorna diccionario con pressureData y tiempos del cronómetro
    
    Args:
        test_id: ID del test
    
    Returns:
        Diccionario con 'pressureData', 'cronometro_start_seconds', 'cronometro_end_seconds'
    """
    try:
        # Verificar que el storage manager esté conectado
        if _storage_manager is None:
            print(f"⚠️ Storage manager no conectado para test {test_id}")
            return {
                'pressureData': [],
                'cronometro_start_seconds': None,
                'cronometro_end_seconds': None
            }
        
        # Obtener test
        test = _storage_manager.get_test(test_id)
        if not test:
            print(f"⚠️ Test {test_id} no encontrado")
            return {
                'pressureData': [],
                'cronometro_start_seconds': None,
                'cronometro_end_seconds': None
            }
        
        test_db_path = _resolve_test_db_path(test_id)
        if not test_db_path:
            print(f"⚠️ Base de datos del test {test_id} no encontrada")
            return {
                'pressureData': [],
                'cronometro_start_seconds': None,
                'cronometro_end_seconds': None
            }
        
        # Leer datos de sensores y eventos
        db = DatabaseSchema(test_db_path)
        sensor_data = db.get_sensor_data_range(test_id)
        events = db.get_events(test_id)
        
        if not sensor_data:
            print(f"⚠️ No hay datos de sensores para test {test_id}")
            return {
                'pressureData': [],
                'cronometro_start_seconds': None,
                'cronometro_end_seconds': None
            }
        
        # Convertir datos de sensores a formato pressureData
        pressure_data = []
        start_timestamp = None
        
        for sensor_point in sensor_data:
            # Usar el primer timestamp como referencia
            if start_timestamp is None:
                start_timestamp = sensor_point.timestamp
            
            # Convertir timestamp a segundos
            time_seconds = _convert_timestamp_to_seconds(sensor_point.timestamp, start_timestamp)
            
            pressure_data.append({
                'time': time_seconds,
                'pressure': sensor_point.pressure_bar,
                'setpoint': test.pe_bar
            })
        
        # ✅ Calcular tiempos relativos del cronómetro
        # Prioridad 1: Usar evento test_start si existe (más preciso)
        cronometro_start_event = next(
            (e for e in events if e.get('event_type') == 'test_start'), 
            None
        )
        cronometro_end_event = next(
            (e for e in events if e.get('event_type') == 'test_end'), 
            None
        )
        
        cronometro_start_timestamp = None
        cronometro_start_seconds = None
        cronometro_end_seconds = None
        
        # Prioridad 1: Usar evento test_start si existe
        if cronometro_start_event:
            cronometro_start_timestamp = cronometro_start_event.get('timestamp')
            
            # Calcular tiempo relativo del inicio del cronómetro
            if cronometro_start_timestamp and start_timestamp:
                cronometro_start_seconds = _convert_timestamp_to_seconds(
                    cronometro_start_timestamp,
                    start_timestamp
                )
                
                # Calcular fin del cronómetro usando duration_seconds
                if test.duration_seconds:
                    cronometro_end_seconds = cronometro_start_seconds + test.duration_seconds
                elif cronometro_end_event:
                    # Si hay evento test_end, calcular tiempo relativo
                    cronometro_end_timestamp = cronometro_end_event.get('timestamp')
                    if cronometro_end_timestamp:
                        cronometro_end_seconds = _convert_timestamp_to_seconds(
                            cronometro_end_timestamp,
                            start_timestamp
                        )
        
        # Prioridad 2: Fallback - buscar patrón de estados si no hay evento
        if not cronometro_start_timestamp:
            prev_state = None
            found_repressurizing = False
            
            for sensor_point in sensor_data:
                current_state = sensor_point.test_state
                
                # Si encontramos repressurizing, marcar que ya pasó
                if current_state == 'repressurizing':
                    found_repressurizing = True
                
                # El primer depressurizing_colector después de holding y antes de repressurizing
                # es cuando inicia el cronómetro (contexto initial)
                if current_state == 'depressurizing_colector' and prev_state == 'holding' and not found_repressurizing:
                    cronometro_start_timestamp = sensor_point.timestamp
                    break  # Tomar solo el primero
                
                prev_state = current_state
            
            # Fallback adicional: buscar el primer depressurizing_colector antes de cualquier repressurizing
            if not cronometro_start_timestamp:
                found_repressurizing = False
                for sensor_point in sensor_data:
                    if sensor_point.test_state == 'repressurizing':
                        found_repressurizing = True
                    
                    if sensor_point.test_state == 'depressurizing_colector' and not found_repressurizing:
                        cronometro_start_timestamp = sensor_point.timestamp
                        break
            
            # Calcular tiempo relativo del inicio del cronómetro (fallback)
            if cronometro_start_timestamp and start_timestamp:
                cronometro_start_seconds = _convert_timestamp_to_seconds(
                    cronometro_start_timestamp,
                    start_timestamp
                )
                
                # Calcular fin del cronómetro usando duration_seconds
                if test.duration_seconds:
                    cronometro_end_seconds = cronometro_start_seconds + test.duration_seconds
        
        print(f"✓ Obtenidos {len(pressure_data)} puntos de presión real para test {test_id}")
        return {
            'pressureData': pressure_data,
            'cronometro_start_seconds': cronometro_start_seconds,
            'cronometro_end_seconds': cronometro_end_seconds
        }
        
    except Exception as e:
        print(f"Error obteniendo datos reales para test {test_id}: {e}")
        return {
            'pressureData': [],
            'cronometro_start_seconds': None,
            'cronometro_end_seconds': None
        }


def _convert_test_to_frontend(test: Test) -> dict:
    """Convierte un Test del backend al formato esperado por el frontend"""
    # Calcular duración en horas - Priorizar tiempo real transcurrido
    duration_h = 0
    # ✅ PRIORIDAD 1: Usar duration_seconds (tiempo del cronómetro) si está disponible
    if test.duration_seconds:
        duration_h = test.duration_seconds / 3600.0
    # ✅ PRIORIDAD 2: Usar tiempo real transcurrido como fallback
    elif test.start_time and test.end_time:
        duration_h = (test.end_time - test.start_time).total_seconds() / 3600.0
    
    # Mapear estado
    estado_map = {
        'completed': 'Completado',
        'running': 'En curso',
        'aborted': 'Abortado',
        'error': 'Fallido'
    }
    estado = estado_map.get(test.status, test.status)
    
    # ✅ Obtener datos reales de presión con información de cronómetro
    pressure_result = _get_real_pressure_data(test.id)
    pressure_data = pressure_result.get('pressureData', [])
    cronometro_start_seconds = pressure_result.get('cronometro_start_seconds')
    cronometro_end_seconds = pressure_result.get('cronometro_end_seconds')
    
    # Si no hay datos reales, generar datos simulados como fallback
    if not pressure_data and test.pe_bar:
        print(f"⚠️ No hay datos reales para test {test.id}, usando datos simulados")
        for t in range(100):
            pressure_data.append({
                'time': t,
                'pressure': test.pe_bar + random.uniform(-2, 2),
                'setpoint': test.pe_bar
            })
    
    return {
        'id': test.id,
        'operador': test.operator,
        'tipo': test.test_type,
        'pn': test.pn_bar,
        'pe': test.pe_bar,
        'estado': estado,
        'duracion_h': duration_h,
        'duration_seconds': test.duration_seconds,  # ✅ AGREGAR
        'presion_bar': test.final_pressure if test.final_pressure else test.pe_bar,
        'timestamp': test.start_time.isoformat() if test.start_time else datetime.now().isoformat(),
        'fluid_temp': 25.0,  # Placeholder
        'motor': 'OFF',
        'valvula': 0,
        'observaciones': getattr(test, 'observaciones', None) or '',
        'pressureData': pressure_data,
        'cronometro_start_seconds': cronometro_start_seconds,  # ✅ AGREGAR
        'cronometro_end_seconds': cronometro_end_seconds      # ✅ AGREGAR
    }


@app.get('/api/history/tests')
async def get_historical_tests():
    """Obtiene todos los ensayos históricos desde el sistema de persistencia real."""
    try:
        # Verificar que el storage manager esté conectado
        if _storage_manager is None:
            print("⚠️ Storage manager no conectado, usando datos mock")
            return JSONResponse({
                'ok': True,
                'tests': _historical_tests,
                'total': len(_historical_tests)
            })
        
        # Usar el sistema de persistencia real
        all_tests = _storage_manager.search_tests()
        
        # Convertir a formato compatible con el frontend
        tests_data = []
        for test in all_tests:
            test_dict = _convert_test_to_frontend(test)
            tests_data.append(test_dict)
        
        return JSONResponse({
            'ok': True,
            'tests': tests_data,
            'total': len(tests_data)
        })
    
    except Exception as e:
        print(f"Error obteniendo tests históricos: {e}")
        # Fallback a datos mock si hay error
        return JSONResponse({
            'ok': True,
            'tests': _historical_tests,
            'total': len(_historical_tests)
        })


@app.get('/api/history/test/{test_id}')
async def get_historical_test(test_id: str):
    """Obtiene los detalles de un ensayo específico desde el sistema de persistencia real."""
    try:
        # Verificar que el storage manager esté conectado
        if _storage_manager is None:
            print("⚠️ Storage manager no conectado, usando datos mock")
            test = next((t for t in _historical_tests if t['id'] == test_id), None)
            if not test:
                return JSONResponse({
                    'ok': False,
                    'reason': 'not_found'
                }, status_code=404)
            
            test_dict = test.to_dict()
            return JSONResponse({
                'ok': True,
                'test': test_dict
            })
        
        # Usar el sistema de persistencia real
        test = _storage_manager.get_test(test_id)
        
        if not test:
            return JSONResponse({
                'ok': False,
                'reason': 'not_found'
            }, status_code=404)
        
        # Convertir a formato compatible
        test_dict = {
            'id': test.id,
            'operator': test.operator,
            'test_type': test.test_type,
            'branch': test.branch,
            'pn_bar': test.pn_bar,
            'pe_bar': test.pe_bar,
            'start_time': test.start_time.isoformat() if test.start_time else None,
            'end_time': test.end_time.isoformat() if test.end_time else None,
            'duration_seconds': test.duration_seconds,
            'status': test.status,
            'final_pressure': test.final_pressure,
            'repress_count': test.repress_count,
            'blackout_events': test.blackout_events,
            'created_at': test.created_at.isoformat() if test.created_at else None
        }
        
        # Las observaciones ya están en test_dict desde test.to_dict()
        return JSONResponse({
            'ok': True,
            'test': test_dict
        })
    
    except Exception as e:
        print(f"Error obteniendo test {test_id}: {e}")
        # Fallback a datos mock si hay error
        test = next((t for t in _historical_tests if t['id'] == test_id), None)
        if not test:
            return JSONResponse({
                'ok': False,
                'reason': 'not_found'
            }, status_code=404)
        
        test_with_notes = {**test}
        if test_id in _test_notes:
            test_with_notes['notes'] = _test_notes[test_id]
        
        return JSONResponse({
            'ok': True,
            'test': test_with_notes
        })


@app.post('/api/history/notes')
async def save_test_notes(payload: dict):
    """Guarda observaciones de un ensayo en la base de datos."""
    test_id = payload.get('test_id')
    notes = payload.get('notes', '')
    
    if not test_id:
        return JSONResponse({
            'ok': False,
            'reason': 'missing_test_id'
        }, status_code=400)
    
    try:
        # Verificar que el ensayo existe en el storage manager
        if _storage_manager is None:
            return JSONResponse({
                'ok': False,
                'reason': 'storage_not_available'
            }, status_code=503)
        
        test = _storage_manager.get_test(test_id)
        if not test:
            return JSONResponse({
                'ok': False,
                'reason': 'test_not_found'
            }, status_code=404)
        
        # Actualizar observaciones en el test
        test.observaciones = notes
        
        # Obtener ruta de la base de datos del test
        test_db_path = _resolve_test_db_path(test_id)
        if not test_db_path:
            return JSONResponse({
                'ok': False,
                'reason': 'db_path_not_found'
            }, status_code=404)
        
        # Guardar en la base de datos
        db = DatabaseSchema(test_db_path)
        success = db.save_test(test)
        
        if not success:
            return JSONResponse({
                'ok': False,
                'reason': 'save_failed'
            }, status_code=500)
        
        # Actualizar también en datos mock si existe
        mock_test = next((t for t in _historical_tests if t['id'] == test_id), None)
        if mock_test:
            mock_test['observaciones'] = notes
        
        return JSONResponse({
            'ok': True,
            'test_id': test_id,
            'observaciones': notes
        })
    
    except Exception as e:
        print(f"Error guardando observaciones: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse({
            'ok': False,
            'reason': 'error',
            'message': str(e)
        }, status_code=500)


@app.get('/api/history/stats')
async def get_historical_stats():
    """Obtiene estadísticas de los ensayos históricos desde el sistema de persistencia real."""
    try:
        # Verificar que el storage manager esté conectado
        if _storage_manager is None:
            print("⚠️ Storage manager no conectado, usando datos mock")
            total = len(_historical_tests)
            
            if total == 0:
                return JSONResponse({
                    'ok': True,
                    'stats': {}
                })
            
            ok_count = sum(1 for t in _historical_tests if t['estado'] == 'Completado')
            fail_count = sum(1 for t in _historical_tests if t['estado'] == 'Fallido')
            abort_count = sum(1 for t in _historical_tests if t['estado'] == 'Abortado')
            
            pressures = [t['presion_bar'] for t in _historical_tests]
            durations = [t['duracion_h'] for t in _historical_tests]
            
            stats = {
                'total': total,
                'ok_count': ok_count,
                'fail_count': fail_count,
                'abort_count': abort_count,
                'success_rate': (ok_count / total) * 100,
                'avg_pressure': sum(pressures) / len(pressures),
                'max_pressure': max(pressures),
                'min_pressure': min(pressures),
                'avg_duration': sum(durations) / len(durations),
                'max_duration': max(durations),
                'min_duration': min(durations)
            }
            
            return JSONResponse({
                'ok': True,
                'stats': stats
            })
        
        # Usar el sistema de persistencia real
        all_tests = _storage_manager.search_tests()
        
        # Calcular estadísticas
        stats = {
            'total_tests': len(all_tests),
            'by_status': {},
            'by_type': {},
            'by_operator': {},
            'recent_tests': 0
        }
        
        # Contar por estado
        for test in all_tests:
            status = test.status
            stats['by_status'][status] = stats['by_status'].get(status, 0) + 1
        
        # Contar por tipo
        for test in all_tests:
            test_type = test.test_type
            stats['by_type'][test_type] = stats['by_type'].get(test_type, 0) + 1
        
        # Contar por operario
        for test in all_tests:
            operator = test.operator
            stats['by_operator'][operator] = stats['by_operator'].get(operator, 0) + 1
        
        # Tests recientes (últimos 7 días)
        week_ago = datetime.now() - timedelta(days=7)
        recent_tests = [t for t in all_tests if t.start_time and t.start_time >= week_ago]
        stats['recent_tests'] = len(recent_tests)
        
        return JSONResponse({
            'ok': True,
            'stats': stats
        })
    
    except Exception as e:
        print(f"Error obteniendo estadísticas: {e}")
        # Fallback a datos mock si hay error
        total = len(_historical_tests)
        
        if total == 0:
            return JSONResponse({
                'ok': True,
                'stats': {}
            })
        
        ok_count = sum(1 for t in _historical_tests if t['estado'] == 'Completado')
        fail_count = sum(1 for t in _historical_tests if t['estado'] == 'Fallido')
        abort_count = sum(1 for t in _historical_tests if t['estado'] == 'Abortado')
        
        pressures = [t['presion_bar'] for t in _historical_tests]
        durations = [t['duracion_h'] for t in _historical_tests]
        
        stats = {
            'total': total,
            'ok_count': ok_count,
            'fail_count': fail_count,
            'abort_count': abort_count,
            'success_rate': (ok_count / total) * 100,
            'avg_pressure': sum(pressures) / len(pressures),
            'max_pressure': max(pressures),
            'min_pressure': min(pressures),
            'avg_duration': sum(durations) / len(durations),
            'max_duration': max(durations),
            'min_duration': min(durations)
        }
        
        return JSONResponse({
            'ok': True,
            'stats': stats
        })


@app.get('/api/history/operators')
async def get_operators():
    """Obtiene la lista de operarios únicos desde el sistema de persistencia real."""
    try:
        # Verificar que el storage manager esté conectado
        if _storage_manager is None:
            print("⚠️ Storage manager no conectado, usando datos mock")
            operators = sorted(list(set(t['operador'] for t in _historical_tests)))
            
            return JSONResponse({
                'ok': True,
                'operators': operators
            })
        
        # Usar el sistema de persistencia real
        all_tests = _storage_manager.search_tests()
        
        # Extraer operarios únicos
        operators = list(set(test.operator for test in all_tests if test.operator))
        operators.sort()
        
        return JSONResponse({
            'ok': True,
            'operators': operators
        })
    
    except Exception as e:
        print(f"Error obteniendo operarios: {e}")
        # Fallback a datos mock si hay error
        operators = sorted(list(set(t['operador'] for t in _historical_tests)))
        
        return JSONResponse({
            'ok': True,
            'operators': operators
        })


@app.post('/api/history/regenerate')
async def regenerate_historical_data():
    """Regenera los datos históricos (solo para desarrollo)."""
    global _historical_tests
    _historical_tests = _generate_mock_historical_data(100)
    
    return JSONResponse({
        'ok': True,
        'message': 'Datos históricos regenerados',
        'count': len(_historical_tests)
    })


@app.post('/api/history/search-local')
async def search_local_folder(payload: dict):
    """Busca tests en carpeta local específica (datos descargados)"""
    try:
        folder_path = payload.get('folder_path')
        
        if not folder_path:
            return JSONResponse({
                'ok': False,
                'reason': 'missing_path',
                'message': 'Falta especificar la ruta'
            }, status_code=400)
        
        if not os.path.exists(folder_path):
            return JSONResponse({
                'ok': False,
                'reason': 'not_found',
                'message': f'Carpeta no encontrada: {folder_path}'
            }, status_code=404)
        
        # Crear storage manager temporal para esa carpeta
        temp_manager = DualStorageManager(rpi_path=folder_path, local_path=folder_path)
        all_tests = temp_manager.search_tests()
        
        # Convertir al formato frontend
        tests_data = [_convert_test_to_frontend(test) for test in all_tests]
        
        return JSONResponse({
            'ok': True,
            'tests': tests_data,
            'total': len(tests_data),
            'source': folder_path
        })
    
    except Exception as e:
        print(f"Error buscando en carpeta local: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse({
            'ok': False,
            'reason': 'error',
            'message': str(e)
        }, status_code=500)


# ============================================================================
# ENDPOINTS PARA HISTÓRICOS Y PERSISTENCIA
# ============================================================================

# Storage manager para históricos (se conecta desde main_simple.py)
_storage_manager = None


def _resolve_test_db_path(test_id: str) -> Optional[str]:
    """
    Devuelve la ruta absoluta al archivo SQLite (.db) asociado a un test.
    Busca en los directorios configurados en el storage manager.
    """
    if not test_id or _storage_manager is None:
        return None

    db_filename = f"{test_id}.db"
    storage_paths = [
        path for path in (
            getattr(_storage_manager, "local_path", None),
            getattr(_storage_manager, "rpi_path", None)
        ) if path
    ]

    for base_path in storage_paths:
        if not os.path.isdir(base_path):
            continue
        for root, _, files in os.walk(base_path):
            if db_filename in files:
                return os.path.join(root, db_filename)

    return None


def _fetch_historic_export_data(test_id: str):
    """
    Obtiene el test y sus datos asociados necesarios para exportaciones.
    """
    if _storage_manager is None:
        raise HTTPException(status_code=503, detail="Sistema de persistencia no disponible")

    test = _storage_manager.get_test(test_id)
    if not test:
        raise HTTPException(status_code=404, detail=f"Test {test_id} no encontrado")

    test_db_path = _resolve_test_db_path(test_id)
    if not test_db_path:
        raise HTTPException(status_code=404, detail=f"Base de datos del test {test_id} no encontrada")

    db = DatabaseSchema(test_db_path)
    events = db.get_events(test_id)
    sensor_data = db.get_sensor_data_range(test_id)

    duration_seconds = test.duration_seconds
    if duration_seconds is None and test.start_time and test.end_time:
        duration_seconds = int((test.end_time - test.start_time).total_seconds())

    # ✅ Obtener tiempos del cronómetro desde eventos (más preciso)
    # Prioridad 1: Usar evento test_start si existe
    cronometro_start_event = next(
        (e for e in events if e.get('event_type') == 'test_start'), 
        None
    )
    cronometro_end_event = next(
        (e for e in events if e.get('event_type') == 'test_end'), 
        None
    )
    
    cronometro_start_timestamp = None
    cronometro_end_timestamp = None
    
    # Prioridad 1: Usar evento test_start si existe
    if cronometro_start_event:
        cronometro_start_timestamp = cronometro_start_event.get('timestamp')
        
        # Calcular timestamp de fin del cronómetro
        if cronometro_start_timestamp and test.duration_seconds:
            start_dt = datetime.fromisoformat(cronometro_start_timestamp)
            end_dt = start_dt + timedelta(seconds=test.duration_seconds)
            cronometro_end_timestamp = end_dt.isoformat()
        elif cronometro_end_event:
            # Si hay evento test_end, usarlo directamente
            cronometro_end_timestamp = cronometro_end_event.get('timestamp')
    
    # Prioridad 2: Fallback - buscar patrón de estados si no hay evento
    if not cronometro_start_timestamp:
        prev_state = None
        found_repressurizing = False
        
        for sensor_point in sensor_data:
            current_state = sensor_point.test_state
            
            # Si encontramos repressurizing, marcar que ya pasó
            if current_state == 'repressurizing':
                found_repressurizing = True
            
            # El primer depressurizing_colector después de holding y antes de repressurizing
            # es cuando inicia el cronómetro (contexto initial)
            if current_state == 'depressurizing_colector' and prev_state == 'holding' and not found_repressurizing:
                cronometro_start_timestamp = sensor_point.timestamp
                break  # Tomar solo el primero
            
            prev_state = current_state
        
        # Fallback adicional: buscar el primer depressurizing_colector antes de cualquier repressurizing
        if not cronometro_start_timestamp:
            found_repressurizing = False
            for sensor_point in sensor_data:
                if sensor_point.test_state == 'repressurizing':
                    found_repressurizing = True
                
                if sensor_point.test_state == 'depressurizing_colector' and not found_repressurizing:
                    cronometro_start_timestamp = sensor_point.timestamp
                    break
        
        # Calcular timestamp de fin del cronómetro (fallback)
        if cronometro_start_timestamp and test.duration_seconds:
            start_dt = datetime.fromisoformat(cronometro_start_timestamp)
            end_dt = start_dt + timedelta(seconds=test.duration_seconds)
            cronometro_end_timestamp = end_dt.isoformat()

    return test, events, sensor_data, duration_seconds, cronometro_start_timestamp, cronometro_end_timestamp


def _format_datetime(dt: Optional[datetime]) -> str:
    return dt.isoformat() if dt else ''


def _format_optional(value: Optional[Any]) -> Any:
    return '' if value is None else value


def _format_bool_si_no(value: Optional[bool]) -> str:
    return 'Sí' if value else 'No'


@app.get('/api/historicos/search')
async def search_historicos(
    operator: Optional[str] = Query(None, description="Filtrar por operario"),
    test_type: Optional[str] = Query(None, description="Filtrar por tipo de test"),
    status: Optional[str] = Query(None, description="Filtrar por estado"),
    date_from: Optional[str] = Query(None, description="Fecha desde (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Fecha hasta (YYYY-MM-DD)")
):
    """
    Busca tests históricos según criterios de filtrado
    """
    try:
        # Convertir fechas si se proporcionan
        date_from_dt = None
        date_to_dt = None
        
        if date_from:
            date_from_dt = datetime.fromisoformat(date_from)
        if date_to:
            date_to_dt = datetime.fromisoformat(date_to)
        
        # Buscar tests
        tests = _storage_manager.search_tests(
            operator=operator,
            test_type=test_type,
            status=status,
            date_from=date_from_dt,
            date_to=date_to_dt
        )
        
        # Convertir a diccionarios para JSON
        results = [test.to_dict() for test in tests]
        
        return JSONResponse({
            'ok': True,
            'tests': results,
            'count': len(results),
            'filters': {
                'operator': operator,
                'test_type': test_type,
                'status': status,
                'date_from': date_from,
                'date_to': date_to
            }
        })
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error buscando históricos: {str(e)}")


@app.get('/api/historicos/test/{test_id}')
async def get_test_details(test_id: str):
    """
    Obtiene los detalles completos de un test específico
    """
    try:
        # Obtener test
        test = _storage_manager.get_test(test_id)
        if not test:
            raise HTTPException(status_code=404, detail=f"Test {test_id} no encontrado")
        
        # Obtener datos de sensores (últimos 1000 puntos)
        test_db_path = _resolve_test_db_path(test_id)
        if not test_db_path:
            raise HTTPException(status_code=404, detail=f"Base de datos del test {test_id} no encontrada")
        
        # Leer datos de sensores
        db = DatabaseSchema(test_db_path)
        sensor_data = db.get_sensor_data_range(test_id)
        events = db.get_events(test_id)
        
        # Limitar datos de sensores a los últimos 1000 puntos
        if len(sensor_data) > 1000:
            sensor_data = sensor_data[-1000:]
        
        # Convertir datos de sensores
        sensor_data_dict = [data.to_dict() for data in sensor_data]
        
        return JSONResponse({
            'ok': True,
            'test': test.to_dict(),
            'sensor_data': sensor_data_dict,
            'events': events,
            'data_points': len(sensor_data_dict)
        })
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo detalles del test: {str(e)}")


@app.get('/api/historicos/test/{test_id}/events')
async def get_test_events(test_id: str):
    """
    Obtiene todos los eventos de un test específico
    """
    try:
        test_db_path = _resolve_test_db_path(test_id)
        if not test_db_path:
            raise HTTPException(status_code=404, detail=f"Base de datos del test {test_id} no encontrada")
        
        # Leer eventos
        db = DatabaseSchema(test_db_path)
        events = db.get_events(test_id)
        
        return JSONResponse({
            'ok': True,
            'test_id': test_id,
            'events': events,
            'count': len(events)
        })
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo eventos del test: {str(e)}")


@app.get('/api/historicos/test/{test_id}/export')
async def export_test_csv(test_id: str):
    """
    Genera un CSV con la información del test histórico, sus eventos y datos de sensores.
    El CSV contiene tres bloques separados por dos filas vacías entre sí.
    """
    test, events, sensor_data, duration_seconds, cronometro_start_ts, cronometro_end_ts = _fetch_historic_export_data(test_id)

    test_headers = [
        'Operador',
        'Tipo de Test',
        'Rama',
        'Designación',
        'Número de Lote',
        'PN [bar]',
        'PE [bar]',
        'Presión Final [bar]',
        'Tiempo de Inicio',
        'Tiempo de Finalización',
        'Duración [s]',
        'Estado',
        'Cantidad de Represurizaciones',
        'Cantidad de Blackouts',
        'Abortado por Blackout',
        'Observaciones'
    ]

    test_row = [
        _format_optional(test.operator),
        _format_optional(test.test_type),
        _format_optional(test.branch),
        _format_optional(getattr(test, 'designacion_tubo', None)),
        _format_optional(getattr(test, 'nro_lote', None)),
        _format_optional(test.pn_bar),
        _format_optional(test.pe_bar),
        _format_optional(test.final_pressure),
        _format_datetime(test.start_time),
        _format_datetime(test.end_time),
        _format_optional(duration_seconds),
        _format_optional(test.status),
        _format_optional(test.repress_count),
        _format_optional(test.blackout_events),
        _format_bool_si_no(getattr(test, 'aborted_by_blackout', False)),
        _format_optional(getattr(test, 'observaciones', None))
    ]

    event_headers = ['Timestamp', 'Tipo de Evento', 'Descripción', 'Presión [bar]']
    sensor_headers = ['Timestamp', 'Presión [bar]', 'Estado del Test', 'Dentro del cronómetro']
    
    # ✅ Función helper para determinar si está dentro del cronómetro
    def is_within_cronometro(timestamp_str: str) -> str:
        """Determina si un timestamp está dentro del cronómetro"""
        if not cronometro_start_ts or not cronometro_end_ts:
            return 'No'
        try:
            ts_dt = datetime.fromisoformat(timestamp_str)
            start_dt = datetime.fromisoformat(cronometro_start_ts)
            end_dt = datetime.fromisoformat(cronometro_end_ts)
            return 'Sí' if start_dt <= ts_dt <= end_dt else 'No'
        except:
            return 'No'

    def csv_stream():
        yield '\ufeff'
        output = io.StringIO()
        writer = csv.writer(output)

        def flush_buffer():
            data = output.getvalue()
            output.seek(0)
            output.truncate(0)
            return data

        writer.writerow(test_headers)
        writer.writerow(test_row)
        chunk = flush_buffer()
        if chunk:
            yield chunk

        for _ in range(2):
            writer.writerow([])
        chunk = flush_buffer()
        if chunk:
            yield chunk

        writer.writerow(event_headers)
        for event in events:
            writer.writerow([
                _format_optional(event.get('timestamp')),
                _format_optional(event.get('event_type')),
                _format_optional(event.get('description')),
                _format_optional(event.get('pressure_bar'))
            ])
        if not events:
            # Dejar el encabezado también cuando no hay eventos
            pass
        chunk = flush_buffer()
        if chunk:
            yield chunk

        for _ in range(2):
            writer.writerow([])
        chunk = flush_buffer()
        if chunk:
            yield chunk

        writer.writerow(sensor_headers)
        for entry in sensor_data:
            writer.writerow([
                _format_optional(entry.timestamp),
                _format_optional(entry.pressure_bar),
                _format_optional(entry.test_state),
                is_within_cronometro(entry.timestamp)  # ✅ AGREGAR
            ])
        chunk = flush_buffer()
        if chunk:
            yield chunk

    filename = f'test_{test_id}.csv'
    headers = {
        'Content-Disposition': f'attachment; filename="{filename}"'
    }
    return StreamingResponse(csv_stream(), media_type='text/csv; charset=utf-8', headers=headers)


@app.get('/api/historicos/test/{test_id}/export-xlsx')
async def export_test_xlsx(test_id: str):
    """
    Genera un XLSX con la información del test histórico, sus eventos y datos de sensores.
    Mantiene un único worksheet con tres bloques separados por dos filas vacías.
    """
    test, events, sensor_data, duration_seconds, cronometro_start_ts, cronometro_end_ts = _fetch_historic_export_data(test_id)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Historico'

    test_headers = [
        'Operador',
        'Tipo de Test',
        'Rama',
        'Designación',
        'Número de Lote',
        'PN [bar]',
        'PE [bar]',
        'Presión Final [bar]',
        'Tiempo de Inicio',
        'Tiempo de Finalización',
        'Duración [s]',
        'Estado',
        'Cantidad de Represurizaciones',
        'Cantidad de Blackouts',
        'Abortado por Blackout',
        'Observaciones'
    ]

    test_row = [
        _format_optional(test.operator),
        _format_optional(test.test_type),
        _format_optional(test.branch),
        _format_optional(getattr(test, 'designacion_tubo', None)),
        _format_optional(getattr(test, 'nro_lote', None)),
        _format_optional(test.pn_bar),
        _format_optional(test.pe_bar),
        _format_optional(test.final_pressure),
        _format_datetime(test.start_time),
        _format_datetime(test.end_time),
        _format_optional(duration_seconds),
        _format_optional(test.status),
        _format_optional(test.repress_count),
        _format_optional(test.blackout_events),
        _format_bool_si_no(getattr(test, 'aborted_by_blackout', False)),
        _format_optional(getattr(test, 'observaciones', None))
    ]

    header_font = Font(bold=True, color='FFFFFF')
    thin_border = Border(
        left=Side(style='thin', color='1f2937'),
        right=Side(style='thin', color='1f2937'),
        top=Side(style='thin', color='1f2937'),
        bottom=Side(style='thin', color='1f2937')
    )

    block_styles = {
        'tests': PatternFill(fill_type='solid', fgColor='1E3A8A'),     # Azul profundo
        'events': PatternFill(fill_type='solid', fgColor='0F766E'),    # Verde azulado
        'sensors': PatternFill(fill_type='solid', fgColor='6D28D9')    # Violeta
    }
    block_data_fill = PatternFill(fill_type='solid', fgColor='F8FAFC')  # Gris muy claro
    data_alignment = Alignment(horizontal='left', vertical='center')

    def append_block(headers: List[str], rows: List[List[Any]], block_key: str):
        sheet.append(headers)
        header_row_idx = sheet.max_row
        for cell in sheet[header_row_idx]:
            cell.font = header_font
            cell.fill = block_styles[block_key]
            cell.border = thin_border
            cell.alignment = data_alignment

        if rows:
            for row in rows:
                sheet.append(row)
                row_idx = sheet.max_row
                for cell in sheet[row_idx]:
                    cell.fill = block_data_fill
                    cell.border = thin_border
                    cell.alignment = data_alignment
        else:
            sheet.append([''] * len(headers))
            row_idx = sheet.max_row
            for cell in sheet[row_idx]:
                cell.fill = block_data_fill
                cell.border = thin_border
                cell.alignment = data_alignment

    append_block(test_headers, [test_row], 'tests')

    sheet.append([])
    sheet.append([])

    event_headers = ['Timestamp', 'Tipo de Evento', 'Descripción', 'Presión [bar]']
    event_rows = [
        [
            _format_optional(event.get('timestamp')),
            _format_optional(event.get('event_type')),
            _format_optional(event.get('description')),
            _format_optional(event.get('pressure_bar'))
        ]
        for event in events
    ]
    append_block(event_headers, event_rows, 'events')

    sheet.append([])
    sheet.append([])

    sensor_headers = ['Timestamp', 'Presión [bar]', 'Estado del Test']
    
    # ✅ Función helper para determinar si está dentro del cronómetro
    def is_within_cronometro(timestamp_str: str) -> bool:
        """Determina si un timestamp está dentro del cronómetro"""
        if not cronometro_start_ts or not cronometro_end_ts:
            return False
        try:
            ts_dt = datetime.fromisoformat(timestamp_str)
            start_dt = datetime.fromisoformat(cronometro_start_ts)
            end_dt = datetime.fromisoformat(cronometro_end_ts)
            return start_dt <= ts_dt <= end_dt
        except Exception as e:
            print(f"Error verificando cronómetro: {e}")
            return False
    
    # ✅ Colores para filas
    within_cronometro_fill = PatternFill(fill_type='solid', fgColor='D1FAE5')  # Verde claro
    outside_cronometro_fill = PatternFill(fill_type='solid', fgColor='F8FAFC')  # Gris claro
    
    # ✅ Agregar bloque de sensores con colores
    sheet.append(sensor_headers)
    header_row_idx = sheet.max_row
    for cell in sheet[header_row_idx]:
        cell.font = header_font
        cell.fill = block_styles['sensors']
        cell.border = thin_border
        cell.alignment = data_alignment
    
    # Agregar filas con colores según cronómetro
    for entry in sensor_data:
        row_data = [
            _format_optional(entry.timestamp),
            _format_optional(entry.pressure_bar),
            _format_optional(entry.test_state)
        ]
        sheet.append(row_data)
        row_idx = sheet.max_row
        
        # ✅ Aplicar color según cronómetro
        is_within = is_within_cronometro(entry.timestamp)
        fill_color = within_cronometro_fill if is_within else outside_cronometro_fill
        
        for cell in sheet[row_idx]:
            cell.fill = fill_color
            cell.border = thin_border
            cell.alignment = data_alignment

    column_widths: Dict[int, int] = {}
    for row in sheet.iter_rows(values_only=True):
        for idx, cell in enumerate(row, start=1):
            if cell is None:
                length = 0
            else:
                length = len(str(cell))
            column_widths[idx] = max(column_widths.get(idx, 0), length)

    for idx, width in column_widths.items():
        adjusted_width = min(max(width + 2, 12), 50)
        sheet.column_dimensions[get_column_letter(idx)].width = adjusted_width

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)

    filename = f'test_{test_id}.xlsx'
    headers = {
        'Content-Disposition': f'attachment; filename="{filename}"'
    }
    return StreamingResponse(
        output,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers=headers
    )


@app.get('/api/historicos/stats')
async def get_historicos_stats():
    """
    Obtiene estadísticas generales de los históricos
    """
    try:
        # Obtener todos los tests
        all_tests = _storage_manager.search_tests()
        
        # Calcular estadísticas
        stats = {
            'total_tests': len(all_tests),
            'by_status': {},
            'by_type': {},
            'by_operator': {},
            'recent_tests': 0
        }
        
        # Contar por estado
        for test in all_tests:
            status = test.status
            stats['by_status'][status] = stats['by_status'].get(status, 0) + 1
        
        # Contar por tipo
        for test in all_tests:
            test_type = test.test_type
            stats['by_type'][test_type] = stats['by_type'].get(test_type, 0) + 1
        
        # Contar por operario
        for test in all_tests:
            operator = test.operator
            stats['by_operator'][operator] = stats['by_operator'].get(operator, 0) + 1
        
        # Tests recientes (últimos 7 días)
        week_ago = datetime.now() - timedelta(days=7)
        recent_tests = [t for t in all_tests if t.start_time and t.start_time >= week_ago]
        stats['recent_tests'] = len(recent_tests)
        
        return JSONResponse({
            'ok': True,
            'stats': stats
        })
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo estadísticas: {str(e)}")
