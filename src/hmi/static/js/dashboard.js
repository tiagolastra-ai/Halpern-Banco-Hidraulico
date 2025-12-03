(() => {
  if (window.__hmiBooted) return;
  window.__hmiBooted = true;

  const $ = (id) => document.getElementById(id);
  const tabsBar = $('test-tabs');
  const grid = document.querySelector('.layout-grid');
  const logs = $('logs');
  const conn = $('conn-status');
  const valve = $('valve');
  const valveLabel = $('valve-label');
  const kpiP = $('kpi-pressure');
  const kpiSP = $('kpi-setpoint');
  const kpiValve = $('kpi-valve');
  const kpiMode = $('kpi-mode');
  const kpiMotor = $('kpi-motor');
  const kpiVent = $('kpi-vent');
  const indicatorUnit = $('indicator-unit');
  const indicatorValveBlock = $('indicator-valve');
  const controlsPanel = $('controls-panel');
  const motorOnBtn = $('motor-on');
  const motorOffBtn = $('motor-off');
  const ventOpenBtn = $('vent-open');
  const ventCloseBtn = $('vent-close');
  const activeTestLabel = $('active-test');
  const activeOperator = $('active-operator');
  const activeType = $('active-type');
  const activeUnit = $('active-unit');
  const activeBranch = $('active-branch');
  const activeDesignacion = $('active-designacion');
  const activeLote = $('active-lote');
  const banner = $('alarm-banner');
  const ackBtn = $('ack-alarm');
  const chartEl = $('chart');

  const emptyState = document.createElement('div');
  emptyState.className = 'empty-state';
  emptyState.id = 'tests-empty';
  emptyState.textContent = 'No hay ensayos activos. Crear uno con "Nuevo Test".';
  grid.parentElement.insertBefore(emptyState, grid);

  const tests = new Map();
  let activeTestId = null;
  let es;
  let currentDataWindowMs = 5 * 60 * 1000; // Default 5 minutos
  let uplot;
  let hardwareAlertModal = null;
  let hardwareAlertDismissed = false;

  // Función para actualizar estado del botón abortar
  function updateAbortButtonState() {
    const abortBtn = document.getElementById('btn-abort');
    if (!abortBtn) return;
    
    if (!activeTestId || activeTestId === '__system__') {
      abortBtn.disabled = true;
      return;
    }
    
    const active = tests.get(activeTestId);
    if (!active) {
      abortBtn.disabled = true;
      return;
    }
    
    const state = active.state || '';
    // Deshabilitar si está en proceso de finalización o completado/abortado
    const isFinalizing = [
      'completing_phase1',
      'aborting_phase1', 
      'equilibrating',
      'depressurizing_colector',
      'completed_cleanup',
      'aborted_cleanup'
    ].includes(state);
    
    abortBtn.disabled = isFinalizing;
  }

  function updateNewTestButton(sensorsOk, valveOk, safeModeActive) {
    const newTestBtn = $('btn-new-test');
    if (!newTestBtn) return;
    const blocked = safeModeActive || sensorsOk === false || valveOk === false;
    newTestBtn.disabled = blocked;
    if (blocked) {
      let reason = 'Sin comunicación con hardware';
      if (safeModeActive) reason = 'Modo seguro activo';
      else if (sensorsOk === false) reason = 'Sensores desconectados';
      else if (valveOk === false) reason = 'Válvula proporcional sin respuesta';
      newTestBtn.title = `No se puede iniciar un nuevo ensayo: ${reason}`;
    } else {
      newTestBtn.title = '';
    }
  }

  // Función para obtener la frecuencia actual según tipo de ensayo
  function getCurrentFrequency(testType) {
    const frequencies = {
      '6m': 5,      // 5 Hz
      '1h': 2,      // 2 Hz
      '1000h': 1,   // 1 Hz
      'custom': 1   // 1 Hz
    };
    return frequencies[testType] || 1;
  }

  // Función para actualizar la ventana de datos según el tipo de ensayo
  function updateDataWindow(testType) {
    const windows = {
      '6m': 6 * 60 * 1000,      // 6 minutos
      '1h': 15 * 60 * 1000,     // 15 minutos
      '1000h': 30 * 60 * 1000,  // 30 minutos
      'custom': 30 * 60 * 1000  // 30 minutos
    };
    currentDataWindowMs = windows[testType] || 5 * 60 * 1000;
    console.log(`Ventana de datos actualizada: ${testType} -> ${currentDataWindowMs / (60 * 1000)} minutos`);
  }
  if (chartEl) {
    uplot = new uPlot({
      width: chartEl.clientWidth || 860,
      height: 320,
      series: [
        {}, // Tiempo
        { 
          label: 'Presion', 
          stroke: '#2563eb', 
          width: 3,
          points: { show: true, size: 4, stroke: '#2563eb', fill: '#fff' }
        },
        { 
          label: 'Setpoint', 
          stroke: '#dc2626', 
          width: 2, 
          dash: [5, 5],
          points: { show: false }
        },
        { 
          label: 'Banda +2%', 
          stroke: '#f59e0b', 
          width: 1, 
          dash: [2, 2],
          points: { show: false }
        },
        { 
          label: 'Banda -2%', 
          stroke: '#f59e0b', 
          width: 1, 
          dash: [2, 2],
          points: { show: false }
        },
      ],
      axes: [
        { grid: { show: true } },
        { 
          grid: { show: true },
          scale: 'y'
        },
      ],
      scales: { 
        y: { 
          range: (u, dataMin, dataMax) => {
            // Obtener datos actuales (más recientes)
            const pressureData = u.data[1] || [];  // Serie de presión
            const setpointData = u.data[2] || [];  // Serie de setpoint
            const validPressures = pressureData.filter(v => v != null && !isNaN(v));
            const validSetpoints = setpointData.filter(v => v != null && !isNaN(v));
            
            if (validPressures.length > 0 && validSetpoints.length > 0) {
              // Usar los últimos valores (más recientes) para eje Y dinámico
              const currentPressure = pressureData[pressureData.length - 1];
              const currentSetpoint = setpointData[setpointData.length - 1];
              
              if (currentPressure != null && currentSetpoint != null) {
                // Eje Y híbrido: combina presión actual, setpoint y banda de control
                const center = currentPressure;
                const setpoint = currentSetpoint;
                
                // Calcular rango basado en la desviación del setpoint y banda de control
                const deviation = Math.abs(currentPressure - setpoint);
                const controlBand = setpoint * 0.03; // Asumir ±3% como banda estándar
                
                // Rango dinámico: 2x la desviación actual + banda de control, con límites
                const dynamicRange = Math.max(
                    deviation * 2,           // 2x la desviación actual
                    controlBand,             // Banda de control mínima
                    center * 0.02,           // Mínimo 2% del valor actual
                    2.0                      // Rango mínimo absoluto de 2 bar
                );
                
                const rangeMin = Math.max(0, center - dynamicRange);
                const rangeMax = center + dynamicRange;
                
                console.log(`Eje Y híbrido: P=${currentPressure.toFixed(2)}bar, SP=${currentSetpoint.toFixed(2)}bar, desv=${deviation.toFixed(2)}bar, rango=[${rangeMin.toFixed(2)}, ${rangeMax.toFixed(2)}] (adaptativo)`);
                return [rangeMin, rangeMax];
              }
              
              // Fallback: usar promedio de todos los datos
              const maxPressure = Math.max(...validPressures);
              const minPressure = Math.min(...validPressures);
              const avgSetpoint = validSetpoints.reduce((a, b) => a + b, 0) / validSetpoints.length;
              
              const upperBound = Math.max(maxPressure, avgSetpoint);
              const lowerBound = Math.min(minPressure, avgSetpoint * 0.8);
              
              const margin = (upperBound - lowerBound) * 0.1;
              const rangeMin = Math.max(0, lowerBound - margin);
              const rangeMax = upperBound + margin;
              
              return [rangeMin, rangeMax];
            }
            
            // Fallback: usar solo setpoint
            if (validSetpoints.length > 0) {
              const avgSetpoint = validSetpoints.reduce((a, b) => a + b, 0) / validSetpoints.length;
              const margin = avgSetpoint * 0.15;
              const rangeMin = Math.max(0, avgSetpoint - margin);
              const rangeMax = avgSetpoint + margin;
              return [rangeMin, rangeMax];
            }
            
            // Fallback final: auto range
            return [dataMin, dataMax];
          }
        } 
      },
    }, [[], [], [], [], []], chartEl);  // 5 series: tiempo, presión, setpoint, banda+, banda-

    const ro = new ResizeObserver(() => {
      uplot.setSize({ width: chartEl.clientWidth, height: 320 });
    });
    ro.observe(chartEl);
  }

  function setConnState(state, text) {
    if (!conn) return;
    conn.className = `status-pill status-${state}`;
    conn.textContent = text;
  }

  function updateUnitLabel(unit) {
    if (activeUnit) activeUnit.textContent = unit || 'bar';
    if (indicatorUnit) indicatorUnit.textContent = unit || 'bar';
  }

  function ensureTestEntry(testData) {
    const id = testData.test_id;
    let entry = tests.get(id);
    const wasExistingEntry = !!entry;
    if (!entry) {
      // Crear datos iniciales para mostrar gráfica inmediatamente
      const now = Date.now();
      const setpoint = testData.setpoint_bar || 0;
      const initialPressure = testData.pressure_bar || 0;
      
      entry = {
        ...testData,
        times: [now], // Punto inicial de tiempo
        press: [initialPressure], // Presión inicial
        setpoints: [setpoint], // Setpoint inicial
        band_upper: [setpoint * 1.02], // Banda superior (+2%)
        band_lower: [setpoint * 0.98], // Banda inferior (-2%)
        // NUEVOS: Marcadores de tiempo para líneas verticales
        test_started_time: null, // Se establecerá cuando cambie a test_running (cierre de rama)
        repress_requested_time: null, // Se establecerá cuando se solicite represurización
        repress_started_time: null, // Se establecerá cuando inicie la represurización
        repress_completed_time: null, // Se establecerá cuando termine la represurización
        logs: [],
      };
      tests.set(id, entry);
      console.log('Test creado:', id, 'setpoint:', testData.setpoint_bar, 'con datos iniciales y marcadores');
      console.log('Marcadores creados:', {
        test_started_time: entry.test_started_time,
        repress_requested_time: entry.repress_requested_time
      });
      addLog(entry, `Ensayo ${id} creado (rama ${entry.branch_id || 'N/A'}), Pe=${entry.setpoint_bar || 0}bar`);
    } else {
      Object.assign(entry, testData);
    }
    console.log('[DEBUG] Test recibido:', entry.test_id, entry.state, entry.duration_seconds);
    if (!wasExistingEntry) {
      const recovered = entry.state === 'test_running' && (entry.duration_seconds ?? 0) > 0;
      if (recovered || !activeTestId || activeTestId === '__system__') {
        setActiveTest(entry.test_id);
      }
    }
    return entry;
  }

  function pushSample(entry) {
    const ts = Date.now();
    entry.times.push(ts);
    entry.setpoints.push(entry.setpoint_bar ?? null);
    entry.press.push(entry.pressure_bar ?? null);
    
    // Mantener solo puntos dentro de la ventana de memoria dinámica
    const testType = entry.test_type || '6m';
    const maxPoints = Math.floor(currentDataWindowMs / (1000 / getCurrentFrequency(testType)));
    while (entry.times.length > maxPoints) {
      entry.times.shift();
      entry.setpoints.shift();
      entry.press.shift();
    }
  }

  function addLog(entry, message) {
    const stamp = new Date().toLocaleTimeString();
    // ✅ REMOVER HORA DEL FINAL: Solo guardar mensaje con timestamp al inicio
    entry.logs.push(`[${stamp}] ${message}`);
    if (entry.logs.length > 50) entry.logs.shift();
    if (entry.test_id === activeTestId) {
      const el = document.createElement('div');
      // ✅ SOLO MOSTRAR TIMESTAMP UNA VEZ AL INICIO
      el.textContent = `[${stamp}] ${message}`;
      logs?.prepend(el);
      while (logs && logs.childElementCount > 100) logs.lastChild.remove();
    }
  }

  function removeMissingTests(currentIds) {
    const ids = new Set(currentIds);
    for (const id of tests.keys()) {
      if (!ids.has(id)) {
        tests.delete(id);
        
        // ✅ Si el test eliminado era el activo, cambiar a sistema
        if (activeTestId === id) {
          console.log(`[UI] Test ${id} eliminado - Cambiando a vista de sistema`);
          setActiveTest('__system__');
        }
      }
    }
    // No resetear activeTestId si es '__system__' (pestaña especial)
    if (activeTestId && activeTestId !== '__system__' && !tests.has(activeTestId)) {
      // ✅ El test activo ya no existe, cambiar a sistema
      console.log(`[UI] Test activo ${activeTestId} no existe - Cambiando a vista de sistema`);
      setActiveTest('__system__');
    }
  }

  function renderTabs() {
    if (!tabsBar) return;
    tabsBar.innerHTML = '';
    
    // Pestaña de Sistema (siempre visible)
    const systemBtn = document.createElement('button');
    systemBtn.type = 'button';
    systemBtn.className = 'tab-btn' + (activeTestId === '__system__' ? ' active' : '');
    systemBtn.textContent = '🖥️ Sistema';
    systemBtn.onclick = () => setActiveTest('__system__');
    tabsBar.appendChild(systemBtn);
    
    // Pestañas de tests/ramas
    const ids = Array.from(tests.values()).sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
    ids.forEach((test) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tab-btn' + (test.test_id === activeTestId ? ' active' : '');
      // ✅ ELIMINAR lógica de status - la pestaña permanecerá visible durante todos los estados intermedios
      btn.textContent = `${test.test_id} · Rama ${test.branch_id || '-'}`;
      btn.onclick = () => setActiveTest(test.test_id);
      tabsBar.appendChild(btn);
    });
    
    // Mostrar tabs bar siempre (por la pestaña de sistema)
    tabsBar.style.display = 'flex';
    
    // Si no hay test activo, seleccionar Sistema por defecto
    if (!activeTestId) {
      activeTestId = '__system__';
    }
  }

  function setActiveTest(testId) {
    // Permitir '__system__' o tests existentes
    if (testId !== '__system__' && !tests.has(testId)) return;
    activeTestId = testId;
    // Reset rápido de KPIs al cambiar de pestaña (evita arrastre visual)
    const kpiTimerEl = document.getElementById('kpi-timer');
    if (kpiTimerEl) kpiTimerEl.textContent = '--';
    renderTabs();
    renderActiveTest();
  }

  function renderActiveTest() {
    // Si está seleccionada la pestaña de Sistema
    if (activeTestId === '__system__') {
      renderSystemView();
      return;
    }
    
    // ✅ Mostrar todos los elementos del header que se ocultan en vista Sistema
    const dividerTestInfo = document.getElementById('divider-test-info');
    const labelTest = document.getElementById('label-test');
    const activeTest = document.getElementById('active-test');
    const dividerDesignacion = document.getElementById('divider-designacion');
    const labelDesignacion = document.getElementById('label-designacion');
    const activeDesignacion = document.getElementById('active-designacion');
    const dividerLote = document.getElementById('divider-lote');
    const labelLote = document.getElementById('label-lote');
    const activeLote = document.getElementById('active-lote');
    const headerSubline = document.getElementById('header-subline');
    
    // Mostrar elementos
    if (dividerTestInfo) dividerTestInfo.style.display = '';
    if (labelTest) labelTest.style.display = '';
    if (activeTest) activeTest.style.display = '';
    if (dividerDesignacion) dividerDesignacion.style.display = '';
    if (labelDesignacion) labelDesignacion.style.display = '';
    if (activeDesignacion) activeDesignacion.style.display = '';
    if (dividerLote) dividerLote.style.display = '';
    if (labelLote) labelLote.style.display = '';
    if (activeLote) activeLote.style.display = '';
    if (headerSubline) headerSubline.style.display = '';
    
    // Mostrar botón de abortar cuando no estamos en vista de sistema
    const abortBtn = document.getElementById('btn-abort');
    if (abortBtn) {
      abortBtn.style.display = 'block';
      // Actualizar estado del botón según el estado del test
      updateAbortButtonState();
    }
    
    const active = activeTestId ? tests.get(activeTestId) : null;
    if (!active) {
      grid.classList.add('hidden');
      emptyState.classList.remove('hidden');
      activeTestLabel.textContent = '--';
      activeOperator.textContent = '--';
      activeType.textContent = '--';
      updateUnitLabel('bar');
      activeBranch.textContent = '--';
      if (kpiP) kpiP.textContent = '--';
      if (kpiSP) kpiSP.textContent = '--';
      const kpiTemp = document.getElementById('kpi-temp');
      if (kpiTemp) kpiTemp.textContent = '--';
      const kpiTimer = document.getElementById('kpi-timer');
      if (kpiTimer) kpiTimer.textContent = '--';
      controlsPanel?.classList.remove('hidden');
      grid?.classList.remove('no-controls');
      if (logs) logs.innerHTML = '';
      if (uplot) uplot.setData([[], [], [], [], []]);
      return;
    }

    grid.classList.remove('hidden');
    emptyState.classList.add('hidden');
    
    // Restaurar charts y logs si venimos de vista de Sistema
    const chartPanel = document.querySelector('.chart-panel');
    if (chartPanel) chartPanel.style.display = '';
    const logsSection = document.querySelector('.logs');
    if (logsSection) logsSection.style.display = '';
    
    // Restaurar panel de indicadores si fue modificado por vista de Sistema
    const indicatorsSection = document.querySelector('.indicators');
    if (indicatorsSection && document.getElementById('system-panel-content')) {
      indicatorsSection.innerHTML = `
        <h3>Indicadores</h3>
        <div class="indicator-grid">
          <div class="indicator">
            <span class="indicator-label">Presion colector</span>
            <span class="indicator-value"><span id="kpi-colector">--</span> bar</span>
          </div>
          <div class="indicator">
            <span class="indicator-label">Presion actual</span>
            <span class="indicator-value"><span id="kpi-pressure">--</span> <span id="indicator-unit">bar</span></span>
          </div>
          <div class="indicator">
            <span class="indicator-label">Presion setpoint</span>
            <span class="indicator-value"><span id="kpi-setpoint">--</span> bar</span>
          </div>
          <div class="indicator">
            <span class="indicator-label">Temperatura fluido</span>
            <span class="indicator-value"><span id="kpi-temp">--</span> °C</span>
          </div>
          <div class="indicator">
            <span class="indicator-label">Tiempo transcurrido</span>
            <span class="indicator-value"><span id="kpi-timer">--</span></span>
          </div>
          <div class="indicator">
            <span class="indicator-label">Estado valvula rama</span>
            <span class="indicator-value"><span id="kpi-valve">--</span></span>
          </div>
        </div>
      `;
      // Re-obtener referencias
      kpiP = document.getElementById('kpi-pressure');
      kpiSP = document.getElementById('kpi-setpoint');
      const kpiTemp = document.getElementById('kpi-temp');
      const kpiTimer = document.getElementById('kpi-timer');
      console.log('[DEBUG] renderActiveTest - kpiTimer element after recreation:', kpiTimer);
    }

    activeTestLabel.textContent = active.test_id;
    activeOperator.textContent = active.operator || '--';
    activeType.textContent = active.test_type || '--';
    activeBranch.textContent = active.branch_id || '--';
    if (activeDesignacion) activeDesignacion.textContent = active.designacion_tubo || '--';
    if (activeLote) activeLote.textContent = active.nro_lote || '--';
    updateUnitLabel(active.unit || 'bar');

    // Usar datos de sensores para presión (más confiable que datos del test)
    if (kpiP) {
      let pressureValue = null;
      
      // Determinar qué rama usar según el test
      const branchId = (active.branch_id || '').toLowerCase().trim();
      if (lastSystemData && lastSystemData.sensors) {
        if (branchId === 'rama_a' || branchId === 'a') {
          pressureValue = lastSystemData.sensors.p_rama_a;
        } else if (branchId === 'rama_b' || branchId === 'b') {
          pressureValue = lastSystemData.sensors.p_rama_b;
        }
      }
      
      // Fallback a datos del test si están disponibles
      if (pressureValue == null && active.pressure_bar != null) {
        pressureValue = active.pressure_bar;
      }
      
      // ✅ MODIFICADO: Solo mostrar '--' si realmente no hay ningún dato disponible
      // Si hay datos previos en el DOM, mantenerlos
      if (pressureValue != null) {
        kpiP.textContent = Number(pressureValue).toFixed(2);
      } else if (kpiP.textContent === '--' || kpiP.textContent === '') {
        // Solo establecer '--' si el elemento está vacío o ya tiene '--'
        kpiP.textContent = '--';
      }
      // Si ya tiene un valor numérico, mantenerlo
    }
    
    // Temperatura del fluido - manejada por updateTestIndicators en tiempo real
    // No actualizar aquí para evitar sobrescribir la temperatura actualizada en tiempo real
    
    // Setpoint siempre del test
    const setpointValue = active.setpoint_bar ?? active.pe_bar ?? 0;
    if (kpiSP) {
      // ✅ MODIFICADO: Solo actualizar si hay valor válido, sino mantener el último
      if (setpointValue > 0) {
        kpiSP.textContent = Number(setpointValue).toFixed(2);
      } else if (kpiSP.textContent === '--' || kpiSP.textContent === '') {
        // Solo establecer '--' si el elemento está vacío o ya tiene '--'
        kpiSP.textContent = '--';
      }
      // Si ya tiene un valor numérico, mantenerlo
    }
    
    // Identificar modo
    const rawMode = (active.mode ?? active.control_mode ?? '').toString().trim();
    const normalizedMode = rawMode.toLowerCase();
    const testType = (active.test_type ?? '').toString().trim().toLowerCase();

    const modeKey = (() => {
      if (normalizedMode === 'manual' || testType === 'manual' || Boolean(active.manual_mode)) return 'manual';
      return 'automatico';
    })();

    const isManualMode = modeKey === 'manual';

    // Ocultar controles si no es modo manual
    if (controlsPanel) {
      controlsPanel.style.display = isManualMode ? '' : 'none';
    }
    if (grid) {
      grid.classList.toggle('no-controls', !isManualMode);
    }

    if (logs) {
      logs.innerHTML = '';
      active.logs.slice().reverse().forEach((msg) => {
        const el = document.createElement('div');
        el.textContent = msg;
        logs.appendChild(el);
      });
    }

    // Actualizar gráfica con marcadores verticales - SIEMPRE mostrar, incluso con datos vacíos
    if (uplot) {
      const timesMs = (active.times || []).map((t) => t / 1000);
      const press = active.press || [];
      const setpoints = active.setpoints || [];
      const bandUpper = active.band_upper || [];
      const bandLower = active.band_lower || [];
      
      console.log(`Actualizando gráfica: ${press.length} puntos, última P=${press[press.length-1]?.toFixed(2)}bar`);
      
      // Actualizar la gráfica (sin líneas verticales)
      uplot.setData([
        timesMs, 
        press, 
        setpoints, 
        bandUpper, 
        bandLower
      ]);
    }
  }

  function handleSsePayload(data) {
    // Actualizar ventana de datos si se proporciona información
    if (data.memory_window_ms) {
      currentDataWindowMs = data.memory_window_ms;
      console.log(`Ventana de memoria recibida del servidor: ${currentDataWindowMs / (60 * 1000)} minutos`);
    }

    const systemInfo = data.system || {};
    const hardwareStatus = systemInfo.hardware_status || {};
    const testsList = Array.isArray(data.tests) ? data.tests : [];
    let sensorsOk = systemInfo.sensors_ok !== false;
    if (testsList.some((t) => t && t.sensors_ok === false)) {
      sensorsOk = false;
    }
    const valveOk = hardwareStatus.valve_ok !== false;
    const safeModeActive = systemInfo.safe_mode_active === true;
    updateNewTestButton(sensorsOk, valveOk, safeModeActive);
    // ✅ Detectar modo seguro activo
    if (safeModeActive) {
      const errorType = systemInfo.safe_mode_type || 'sensor_read';
      showSafeModeAlert(systemInfo.safe_mode_triggered_at, errorType);
    } else {
      hideSafeModeAlert();
    }
    
    // ✅ Asegurar que el popup de hardware por intentos fallidos esté oculto
    // Solo se mostrará el popup del modo seguro cuando se alcance el timeout de 3s
    hideHardwareAlert();
    
    // DEBUG: Log de datos recibidos para temperatura
    if (data.sensors) {
      console.log('[DEBUG] Datos de sensores recibidos:', {
        temperatura: data.sensors.temperatura,
        p_rama_a: data.sensors.p_rama_a,
        p_rama_b: data.sensors.p_rama_b
      });
    }
    
    // Manejar datos de sensores y actuadores para pestaña sistema
    if (data.sensors && data.actuators) {
      updateSystemPanel(data.sensors, data.actuators, hardwareStatus);
      // CORREGIR: Guardar datos de sensores en lastSystemData para que estén disponibles en las pestañas de test
      lastSystemData = { sensors: data.sensors, actuators: data.actuators, system: systemInfo, hardware_status: hardwareStatus };
      console.log('[DEBUG] lastSystemData actualizado con temperatura:', lastSystemData.sensors.temperatura);
    } else {
      console.log('[DEBUG] No hay datos de sensores/actuadores en el payload');
    }
    
    const ids = [];
    testsList.forEach((testData) => {
      
      
      const entry = ensureTestEntry(testData);
      
      // PROCESAR DATOS DEL TEST PARA GRÁFICA EN TIEMPO REAL
      // Solo procesar si es el test activo visible
      if (entry.test_id === activeTestId) {
        let pressureValue = null;
        const branchId = (entry.branch_id || '').toLowerCase().trim();
        
        if (sensorsOk && data.sensors) {
          if (branchId === 'rama_a' || branchId === 'a') {
            pressureValue = data.sensors.p_rama_a;
          } else if (branchId === 'rama_b' || branchId === 'b') {
            pressureValue = data.sensors.p_rama_b;
          }
        }
        
        if (sensorsOk && pressureValue == null && entry.pressure_bar != null) {
          pressureValue = entry.pressure_bar;
        }
        
        const setpointValue = entry.setpoint_bar ?? entry.pe_bar ?? 0;
        const bandUpper = setpointValue * 1.02;
        const bandLower = setpointValue * 0.98;
        const ts = Date.now();
        entry.times = entry.times || [];
        entry.press = entry.press || [];
        entry.setpoints = entry.setpoints || [];
        entry.band_upper = entry.band_upper || [];
        entry.band_lower = entry.band_lower || [];
        
        entry.times.push(ts);
        entry.press.push(sensorsOk && pressureValue != null ? pressureValue : null);
        entry.setpoints.push(setpointValue);
        entry.band_upper.push(bandUpper);
        entry.band_lower.push(bandLower);
        
        const maxPoints = Math.floor(currentDataWindowMs / (1000 / getCurrentFrequency(entry.test_type)));
        while (entry.times.length > maxPoints) {
          entry.times.shift();
          entry.setpoints.shift();
          entry.press.shift();
          entry.band_upper.shift();
          entry.band_lower.shift();
        }
        
        if (uplot && entry.times && entry.times.length > 0) {
          const timesMs = entry.times.map((t) => t / 1000);
          const logPressure = sensorsOk && pressureValue != null ? `${pressureValue.toFixed(2)}bar` : '--';
          console.log(`Gráfica actualizada en tiempo real: Test=${entry.test_id}, Puntos=${entry.times.length}, P=${logPressure}`);
          uplot.setData([
            timesMs, 
            entry.press, 
            entry.setpoints, 
            entry.band_upper, 
            entry.band_lower
          ]);
        }
      }
      
      // DETECCIÓN DE EVENTOS IMPORTANTES PARA LOGS
      // Solo procesar si es el test activo visible
      if (entry.test_id === activeTestId) {
        // ACTUALIZAR INDICADORES EN TIEMPO REAL
        // Usar función segura para evitar problemas de cache
        updateTestIndicators(entry, data, sensorsOk);
        // DEBUG: Log del estado para entender por qué no se detectan eventos
        console.log(`[DEBUG] Test ${entry.test_id} - Estado: ${entry.state}, Presión: ${entry.pressure_bar}, Setpoint: ${entry.setpoint_bar}, TestStarted: ${entry._testStartedLogged}`);
        
        // 1. Detectar inicio del cronómetro (depressurizing_colector - cuando se cierra la válvula)
        // Detección principal por estado
        if (entry.state === 'depressurizing_colector' && !entry._testStartedLogged) {
          const rama = entry.branch_id || 'N/A';
          const presion = entry.pressure_bar || 0;
          const setpoint = entry.setpoint_bar || 0;
          addLog(entry, `🟢 ENSAYO INICIADO - Rama ${rama}, P=${presion.toFixed(1)}bar, SP=${setpoint.toFixed(1)}bar`);
          entry._testStartedLogged = true;
        }
        // Detección alternativa por primera presión válida (fallback)
        else if (entry.pressure_bar > 0 && !entry._testStartedLogged && entry.setpoint_bar > 0) {
          const rama = entry.branch_id || 'N/A';
          const presion = entry.pressure_bar || 0;
          const setpoint = entry.setpoint_bar || 0;
          addLog(entry, `🟢 ENSAYO INICIADO - Rama ${rama}, P=${presion.toFixed(1)}bar, SP=${setpoint.toFixed(1)}bar`);
          entry._testStartedLogged = true;
        }
        
        // 2. Detectar solicitud de represurización por caída de presión
        // ✅ SOLUCIÓN COMBINADA: Estado + Tiempo + Histórico de presión máxima
        if (entry._testStartedLogged) {
          const minTestRunningTime = 10; // Mínimo 10 segundos para estabilización
          const elapsedSeconds = entry.duration_seconds || 0;  // ✅ Usar duration_seconds (tiempo transcurrido)
          
          // Solo detectar represurización si:
          // 1. Estado es test_running (no depressurizing_colector)
          // 2. Ha pasado tiempo suficiente desde inicio del cronómetro
          // 3. Tenemos datos válidos de presión
          if (entry.state === 'test_running' && 
              elapsedSeconds > minTestRunningTime &&
              entry.pressure_bar && entry.setpoint_bar) {
            
            // Usar datos de sensores para presión (más confiable)
            let pressureValue = null;
            const branchId = (entry.branch_id || '').toLowerCase().trim();
            
            if (data.sensors) {
              if (branchId === 'rama_a' || branchId === 'a') {
                pressureValue = data.sensors.p_rama_a;
              } else if (branchId === 'rama_b' || branchId === 'b') {
                pressureValue = data.sensors.p_rama_b;
              }
            }
            
            // Fallback a datos del test si están disponibles
            if (pressureValue == null) {
              pressureValue = entry.pressure_bar;
            }
            
            if (pressureValue && !entry._repressRequestedLogged) {
              // ✅ Inicializar presión máxima alcanzada si es la primera vez
              if (!entry._maxPressureReached) {
                entry._maxPressureReached = pressureValue;
              }
              
              // ✅ Actualizar presión máxima si la actual es mayor
              if (pressureValue > entry._maxPressureReached) {
                entry._maxPressureReached = pressureValue;
              }
              
              // ✅ Detectar caída desde presión máxima alcanzada (más preciso que setpoint)
              const pressureDrop = ((entry._maxPressureReached - pressureValue) / entry._maxPressureReached) * 100;
              if (pressureDrop > 1.5) {
                addLog(entry, `🟡 REPRESURIZACIÓN SOLICITADA - Caída de presión ${pressureDrop.toFixed(1)}%`);
                entry._repressRequestedLogged = true;
              }
            }
          }
        }
        
        // 3. Detectar inicio de represurización (ahora mediante waiting_for_colector con purpose repressurizing)
        if (entry.state === 'waiting_for_colector' && entry.wait_purpose === 'repressurizing' && !entry._repressStartedLogged) {
          addLog(entry, `🔴 REPRESURIZACIÓN INICIADA - Esperando colector`);
          entry._repressStartedLogged = true;
        }
        
        // 4. Detectar fin de represurización (vuelve a test_running después de represurización)
        if (entry.state === 'test_running' && entry._repressStartedLogged && !entry._repressCompletedLogged) {
          addLog(entry, `🔵 REPRESURIZACIÓN COMPLETADA - Test continúa`);
          entry._repressCompletedLogged = true;
        }
        
        // 5. Detectar inicio de aborto (aborting_phase1)
        if (entry.state === 'aborting_phase1' && !entry._abortingStartedLogged) {
          console.log(`[UI] Test ${entry.test_id} iniciando proceso de aborto (aborting_phase1)`);
          addLog(entry, `❌ ABORTO INICIADO - Procesando secuencia de aborto`);
          entry._abortingStartedLogged = true;
        }
        
        // 7. Detectar finalización completa del test (cleanup)
        if (entry.state === 'completed_cleanup' && !entry._testCompletedLogged) {
          console.log(`[UI] Test ${entry.test_id} completado completamente - Mostrando popup de cleanup`);
          addLog(entry, `✅ DESPRESURIZACIÓN COMPLETADA - Ensayo finalizado completamente`);
          entry._testCompletedLogged = true;
          
          // ✅ MOSTRAR POPUP cuando llega a completed_cleanup
          showCleanupCompletedPopup(entry, 'completed');
        }
        
        // 8. Detectar aborto completo (cleanup)
        if (entry.state === 'aborted_cleanup' && !entry._abortedLogged) {
          console.log(`[UI] Test ${entry.test_id} abortado completamente - Mostrando popup de cleanup`);
          addLog(entry, `❌ ENSAYO ABORTADO Y LIMPIEZA COMPLETADA`);
          entry._abortedLogged = true;
          
          // ✅ MOSTRAR POPUP cuando llega a aborted_cleanup
          showCleanupCompletedPopup(entry, 'aborted');
        }
      }
      
      // ✅ CERRAR PESTAÑA SOLO cuando el estado sea cleanup completo
      // Marcar para eliminación - el popup se mostrará y al cerrarlo se eliminará
      if (entry.state === 'aborted_cleanup' || entry.state === 'completed_cleanup') {
        if (!entry._cleanupCompleted) {
          entry._cleanupCompleted = true;
          console.log(`[UI] Test ${entry.test_id} en estado ${entry.state} - Marcado para cierre`);
        }
        // NO agregar a ids para que removeMissingTests lo elimine después del popup
        return; // No agregar a ids
      }
      
      // ✅ ELIMINAR lógica antigua que cerraba por status === 'aborted'
      // Ya no se usa - el cierre depende del estado del controlador
      
      ids.push(testData.test_id);
    });
    removeMissingTests(ids);
    // Solo auto-seleccionar si no hay ninguna pestaña activa (ni Sistema ni rama)
    if (!activeTestId && tests.size) {
      const fallbackIds = ids.length ? ids : Array.from(tests.keys());
      activeTestId = fallbackIds[fallbackIds.length - 1] || '__system__';
    }
    
    // Actualizar panel de hardware si hay datos del simulador
    if (data.hardware) {
      updateHardwarePanel(data.hardware);
    }
    if (data.system) {
      updateSystemState(data.system);
    }
    
    renderTabs();
    renderActiveTest();
    // ✅ Actualizar estado del botón abortar después de renderizar
    updateAbortButtonState();
  }
  
  // Variable global para almacenar datos del hardware
  let lastHardwareData = null;
  let lastSystemData = null;
  
  // Render vista de Sistema (pestaña especial)
  function renderSystemView() {
    // Ocultar empty state y mostrar grid
    if (grid) grid.classList.remove('hidden');
    if (emptyState) emptyState.classList.add('hidden');
    
    // ✅ Ocultar todos los indicadores de ensayo en el header, solo mostrar estado de conexión
    const dividerTestInfo = document.getElementById('divider-test-info');
    const labelTest = document.getElementById('label-test');
    const activeTest = document.getElementById('active-test');
    const dividerDesignacion = document.getElementById('divider-designacion');
    const labelDesignacion = document.getElementById('label-designacion');
    const activeDesignacion = document.getElementById('active-designacion');
    const dividerLote = document.getElementById('divider-lote');
    const labelLote = document.getElementById('label-lote');
    const activeLote = document.getElementById('active-lote');
    const headerSubline = document.getElementById('header-subline');
    
    // Ocultar elementos
    if (dividerTestInfo) dividerTestInfo.style.display = 'none';
    if (labelTest) labelTest.style.display = 'none';
    if (activeTest) activeTest.style.display = 'none';
    if (dividerDesignacion) dividerDesignacion.style.display = 'none';
    if (labelDesignacion) labelDesignacion.style.display = 'none';
    if (activeDesignacion) activeDesignacion.style.display = 'none';
    if (dividerLote) dividerLote.style.display = 'none';
    if (labelLote) labelLote.style.display = 'none';
    if (activeLote) activeLote.style.display = 'none';
    if (headerSubline) headerSubline.style.display = 'none';
    
    // Ocultar botón de abortar en vista de sistema
    const abortBtn = document.getElementById('btn-abort');
    if (abortBtn) {
      abortBtn.style.display = 'none';
    }
    
    // Crear HTML para panel de sistema si no existe
    if (!document.getElementById('system-panel-content')) {
      const indicatorsSection = document.querySelector('.indicators');
      if (indicatorsSection) {
        indicatorsSection.innerHTML = `
          <h3>📊 Estado del Hardware</h3>
          <div id="system-panel-content" class="system-grid">
            <div class="system-item">
              <span class="system-label">Estado Sistema:</span>
              <span id="sys-state" class="system-value badge-info">--</span>
            </div>
            <div class="system-item">
              <span class="system-label">Motor:</span>
              <span id="sys-motor" class="system-value">--</span>
            </div>
            <div class="system-item">
              <span class="system-label">Colector:</span>
              <span id="sys-p-colector" class="system-value system-pressure">-- bar</span>
            </div>
            <div class="system-item">
              <span class="system-label">Rama A:</span>
              <span id="sys-p-rama-a" class="system-value system-pressure">-- bar</span>
            </div>
            <div class="system-item">
              <span class="system-label">Rama B:</span>
              <span id="sys-p-rama-b" class="system-value system-pressure">-- bar</span>
            </div>
            <div class="system-item">
              <span class="system-label">Temperatura fluido:</span>
              <span id="sys-temperatura" class="system-value">-- °C</span>
            </div>
            <div class="system-item">
              <span class="system-label">Válvula Prop.:</span>
              <span id="sys-valve-prop" class="system-value">-- mA</span>
            </div>
            <div class="system-item">
              <span class="system-label">Válv. ON/OFF Rama A:</span>
              <span id="sys-valve-a" class="system-value">--</span>
            </div>
            <div class="system-item">
              <span class="system-label">Válv. ON/OFF Rama B:</span>
              <span id="sys-valve-b" class="system-value">--</span>
            </div>
          </div>
        `;
      }
    }
    
    // Actualizar con últimos datos disponibles
    if (lastSystemData) {
      // Usar datos de lastSystemData si están disponibles
      if (lastSystemData.sensors && lastSystemData.actuators) {
        const hwStatus = lastSystemData.hardware_status || (lastSystemData.system && lastSystemData.system.hardware_status) || null;
        updateSystemPanel(lastSystemData.sensors, lastSystemData.actuators, hwStatus);
      }
      // ✅ MODIFICADO: Solo actualizar estado si hay estado nuevo
      if (lastSystemData.state) {
        updateElement('sys-state', lastSystemData.state);
      }
    }
    
    // Ocultar controles y gráfica (no aplicables para vista de sistema)
    if (controlsPanel) controlsPanel.classList.add('hidden');
    if (grid) grid.classList.add('no-controls');
    const chartPanel = document.querySelector('.chart-panel');
    if (chartPanel) chartPanel.style.display = 'none';
    const logsSection = document.querySelector('.logs');
    if (logsSection) logsSection.style.display = 'none';
  }
  
  // Actualizar panel de sistema con datos del controlador
  function updateSystemPanel(sensors, actuators, hardwareStatus = null) {
    // ✅ MODIFICADO: Mostrar '--' cuando se recibe null explícitamente (Arduino desconectado)
    // Mantener último valor cuando no hay datos nuevos (undefined)
    
    // Actualizar elementos de la pestaña sistema con datos del controlador
    if ('p_colector' in sensors) {
      // Si la clave existe en el objeto, actualizar (incluso si es null)
      if (sensors.p_colector != null) {
        updateElement('sys-p-colector', `${sensors.p_colector.toFixed(2)} bar`);
      } else {
        updateElement('sys-p-colector', '-- bar');
      }
    }
    // Si no está en el objeto, mantener el valor actual del DOM
    
    if ('p_rama_a' in sensors) {
      if (sensors.p_rama_a != null) {
        updateElement('sys-p-rama-a', `${sensors.p_rama_a.toFixed(2)} bar`);
      } else {
        updateElement('sys-p-rama-a', '-- bar');
      }
    }
    
    if ('p_rama_b' in sensors) {
      if (sensors.p_rama_b != null) {
        updateElement('sys-p-rama-b', `${sensors.p_rama_b.toFixed(2)} bar`);
      } else {
        updateElement('sys-p-rama-b', '-- bar');
      }
    }
    
    if ('temperatura' in sensors) {
      if (sensors.temperatura != null) {
        updateElement('sys-temperatura', `${sensors.temperatura.toFixed(1)} °C`);
      } else {
        updateElement('sys-temperatura', '-- °C');
      }
    }
    
    if (actuators.motor_on !== undefined && actuators.motor_on !== null) {
      updateElement('sys-motor', actuators.motor_on ? 'ON' : 'OFF');
    }
    // Si no hay dato nuevo, mantener el valor actual del DOM
    
    if (actuators.valve_prop_ma != null) {
      let valvePropText = actuators.valve_prop_pct != null 
        ? `${actuators.valve_prop_ma.toFixed(1)} mA (${actuators.valve_prop_pct.toFixed(0)}% abierta)`
        : `${actuators.valve_prop_ma.toFixed(1)} mA`;
      if (hardwareStatus && hardwareStatus.valve_ok === false) {
        valvePropText += ' ⚠️';
      }
      updateElement('sys-valve-prop', valvePropText);
    } else if (hardwareStatus && hardwareStatus.valve_ok === false) {
      updateElement('sys-valve-prop', '⚠️ Error de comunicación');
    }
    // Si no hay dato nuevo, mantener el valor actual del DOM
    
    if (actuators.valve_rama_a !== undefined && actuators.valve_rama_a !== null) {
      updateElement('sys-valve-a', actuators.valve_rama_a ? 'ABIERTA' : 'CERRADA');
    }
    // Si no hay dato nuevo, mantener el valor actual del DOM
    
    if (actuators.valve_rama_b !== undefined && actuators.valve_rama_b !== null) {
      updateElement('sys-valve-b', actuators.valve_rama_b ? 'ABIERTA' : 'CERRADA');
    }
    // Si no hay dato nuevo, mantener el valor actual del DOM
  }
  
  // Funciones para actualizar panel de hardware (ahora solo guarda datos)
  function updateHardwarePanel(hardware) {
    lastHardwareData = hardware;
    // NOTA: Ya no actualizamos el panel de sistema aquí
    // Los datos de sensores y actuadores ahora vienen del controlador a través de handleSsePayload
    
    // Si estamos en vista de sistema, ya está actualizado
    if (activeTestId === '__system__') {
      return;
    }
    
    // NOTA: Ya no usamos hardware.sensors directamente
    // Los datos de presión ahora vienen del controlador a través de active.pressure_bar
    // La detección de eventos se hace en handleSsePayload cuando se reciben los datos del test
  }
  
  function updateSystemState(system) {
    lastSystemData = system;
    // Si estamos en vista de sistema, actualizar
    if (activeTestId === '__system__') {
      // ✅ MODIFICADO: Solo actualizar si hay estado nuevo, sino mantener el último
      if (system.state) {
        updateElement('sys-state', system.state);
      }
      // Si no hay estado nuevo, mantener el valor actual del DOM
    }
  }
  
  function updateElement(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  }
  
  // Función para actualizar indicadores de forma segura
  function updateTestIndicators(entry, data, globalSensorsOk = true) {
    // Verificar que estamos en la pestaña del test y no en sistema
    if (activeTestId === '__system__' || !activeTestId) {
      return;
    }
    
    // Verificar que el test activo coincide
    if (entry.test_id !== activeTestId) {
      return;
    }
    
    const sensorsOk = (globalSensorsOk !== false) && (entry.sensors_ok !== false);
    
    
    // Actualizar presión actual
    const kpiP = document.getElementById('kpi-pressure');
    if (kpiP) {
      let pressureValue = null;
      const branchId = (entry.branch_id || '').toLowerCase().trim();
      
      if (sensorsOk && data.sensors) {
        if (branchId === 'rama_a' || branchId === 'a') {
          pressureValue = data.sensors.p_rama_a;
        } else if (branchId === 'rama_b' || branchId === 'b') {
          pressureValue = data.sensors.p_rama_b;
        }
      }
      
      // Fallback a datos del test si están disponibles
      if (sensorsOk && pressureValue == null && entry.pressure_bar != null) {
        pressureValue = entry.pressure_bar;
      }
      
      if (sensorsOk && pressureValue != null) {
        kpiP.textContent = Number(pressureValue).toFixed(2);
      } else if (!sensorsOk) {
        kpiP.textContent = '--';
      }
    }
    
    // Actualizar temperatura
    const kpiTemp = document.getElementById('kpi-temp');
    if (kpiTemp) {
      let temperatureValue = null;
      let hasExplicitValue = false;
      
      // ✅ Verificar si hay un valor explícito (incluso si es null) en data.sensors
      if (data.sensors && 'temperatura' in data.sensors) {
        temperatureValue = data.sensors.temperatura;
        hasExplicitValue = true;
      } else if (entry.temperature != null) {
        temperatureValue = entry.temperature;
        hasExplicitValue = true;
      }
      
      // ✅ Si hay valor explícito, actualizar (mostrar '--' si es null)
      if (hasExplicitValue) {
        if (temperatureValue != null) {
          kpiTemp.textContent = temperatureValue.toFixed(1);
        } else {
          kpiTemp.textContent = '--';
        }
      }
      // Si no hay valor explícito, mantener el valor actual del DOM
    }
    
    // Actualizar setpoint
    const kpiSP = document.getElementById('kpi-setpoint');
    if (kpiSP) {
      const setpointValue = entry.setpoint_bar ?? entry.pe_bar ?? 0;
      // ✅ MODIFICADO: Solo actualizar si hay valor válido, sino mantener el último
      if (setpointValue > 0) {
        kpiSP.textContent = Number(setpointValue).toFixed(2);
      }
      // Si no hay valor válido, mantener el valor actual del DOM
    }
    
    // Actualizar cronómetro del test (no preservar valor anterior si no hay tiempo de este test)
    const kpiTimer = document.getElementById('kpi-timer');
    if (kpiTimer) {
      const elapsedDisplay = entry.elapsed_time_display;
      kpiTimer.textContent = (elapsedDisplay && elapsedDisplay !== '--') ? elapsedDisplay : '--';
    }
    
    // Actualizar presión del colector
    const kpiColector = document.getElementById('kpi-colector');
    if (kpiColector) {
      let colectorPressure = null;
      let hasExplicitValue = false;
      
      // ✅ Verificar si hay un valor explícito (incluso si es null) en data.sensors
      if (data.sensors && 'p_colector' in data.sensors) {
        colectorPressure = data.sensors.p_colector;
        hasExplicitValue = true;
      }
      
      // ✅ Si hay valor explícito, actualizar (mostrar '--' si es null)
      if (hasExplicitValue) {
        if (colectorPressure != null) {
          kpiColector.textContent = Number(colectorPressure).toFixed(2);
        } else {
          kpiColector.textContent = '--';
        }
      }
      // Si no hay valor explícito, mantener el valor actual del DOM
    }
    
    // Actualizar estado de válvula de la rama
    const kpiValve = document.getElementById('kpi-valve');
    if (kpiValve) {
      let valveState = null;  // ✅ MODIFICADO: Inicializar como null en lugar de '--'
      const branchId = (entry.branch_id || '').toLowerCase().trim();
      
      if (data.actuators) {
        if (branchId === 'rama_a' || branchId === 'a') {
          valveState = data.actuators.valve_rama_a ? 'ABIERTA' : 'CERRADA';
        } else if (branchId === 'rama_b' || branchId === 'b') {
          valveState = data.actuators.valve_rama_b ? 'ABIERTA' : 'CERRADA';
        }
      }
      
      // ✅ MODIFICADO: Solo actualizar si hay valor nuevo, sino mantener el último
      if (valveState != null) {
        kpiValve.textContent = valveState;
      }
      // Si no hay valor nuevo, mantener el valor actual del DOM
    }
    
    // Actualizar estado del ensayo
    const kpiStatus = document.getElementById('kpi-status');
    if (kpiStatus) {
      const state = entry.state || 'unknown';
      const purpose = entry.wait_purpose || '';
      
      let statusText = '--';
      if (state === 'waiting_for_colector') {
        const purposeMap = {
          'pressurizing': 'Presurizando',
          'repressurizing': 'Represurizando',
          'completion': 'Finalizando',
          'aborting': 'Abortando'
        };
        const action = purposeMap[purpose] || 'Procesando';
        statusText = `${action} (en espera)`;
      } else {
        const stateMap = {
          'starting': 'Iniciando',
          'pressurizing_colector': 'Presurizando',
          'repressurizing': 'Represurizando',
          'fine_tuning': 'Ajuste fino',
          'holding': 'Estabilizando',
          'test_running': 'En curso',
          'completing_phase1': 'Finalizando',
          'equilibrating': 'Equilibrando',
          'completed_cleanup': 'Completado',
          'aborting_phase1': 'Abortando',
          'aborted_cleanup': 'Abortado',
          'depressurizing_colector': 'Despresurizando',
          'error': 'Fallido'
        };
        statusText = stateMap[state] || state;
      }
      
      kpiStatus.textContent = statusText;
      
      // Agregar clase CSS para estado de espera
      if (state === 'waiting_for_colector') {
        kpiStatus.classList.add('state-waiting');
      } else {
        kpiStatus.classList.remove('state-waiting');
      }
    }
  }

  function connectSSE() {
    es = new EventSource('/stream/pressure');
    es.onopen = () => {
      setConnState('connected', 'Conectado');
      if (logs) addLogMessage('SSE conectado');
    };
    es.onerror = () => {
      setConnState('reconnecting', 'Reconectando...');
    };
    es.onmessage = (ev) => {
      try {
        const payload = JSON.parse(ev.data || '{}');
        handleSsePayload(payload);
      } catch (err) {
        console.warn('SSE parse error', err);
      }
    };
  }
  connectSSE();

  function addLogMessage(message) {
    if (!logs) return;
    const el = document.createElement('div');
    el.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
    logs.prepend(el);
    while (logs.childElementCount > 100) logs.lastChild.remove();
  }

  function formatTime(seconds) {
    if (!seconds || seconds <= 0) return '--';
    const minutes = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${minutes.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  }

  function setButtonActive(btn, active) {
    if (!btn) return;
    btn.classList.toggle('btn-active', Boolean(active));
  }

  function setMotorUiState(state) {
    const normalized = (state || '').toString().toLowerCase();
    const isOn = normalized === 'on';
    setButtonActive(motorOnBtn, isOn);
    setButtonActive(motorOffBtn, !isOn);
  }

  function setVentUiState(state) {
    const normalized = (state || '').toString().toLowerCase();
    const isOpen = normalized === 'open';
    const isClosed = normalized === 'close' || normalized === 'closed';
    setButtonActive(ventOpenBtn, isOpen);
    setButtonActive(ventCloseBtn, isClosed || !isOpen);
  }

  let currentValve = parseFloat(valve?.value || '0');

  if (valve) {
    valve.addEventListener('input', (e) => {
      const target = parseFloat(e.target.value);
      if (!Number.isNaN(target) && valveLabel) valveLabel.textContent = `${target.toFixed(1)}%`;
    });
  }

  async function postJson(url, body) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? null : JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`${url} -> ${res.status}`);
    return res.json().catch(() => ({}));
  }

  let rampTimer = null;
  async function applyValve(target) {
    if (Number.isNaN(target)) return;
    const step = 1.0;
    if (rampTimer) clearInterval(rampTimer);
    rampTimer = setInterval(async () => {
      if (Math.abs(currentValve - target) <= step) currentValve = target;
      else currentValve += currentValve < target ? step : -step;
      if (valveLabel) valveLabel.textContent = `${currentValve.toFixed(1)}%`;
      try {
        await postJson('/api/valve', { value: currentValve, test_id: activeTestId });
      } catch (err) {
        console.warn(err);
      }
      if (currentValve === target) clearInterval(rampTimer);
    }, 100);
  }

  valve?.addEventListener('change', (e) => applyValve(parseFloat(e.target.value)));

  $('vent-open')?.addEventListener('click', () => {
    postJson('/api/vent', { state_value: 'open', test_id: activeTestId })
      .then(() => {
        setVentUiState('open');
        addLogMessage('Valvula de despresion abierta');
      })
      .catch(() => addLogMessage('Error al abrir valvula de despresion'));
  });

  $('vent-close')?.addEventListener('click', () => {
    postJson('/api/vent', { state_value: 'close', test_id: activeTestId })
      .then(() => {
        setVentUiState('close');
        addLogMessage('Valvula de despresion cerrada');
      })
      .catch(() => addLogMessage('Error al cerrar valvula de despresion'));
  });

  $('motor-on')?.addEventListener('click', () => {
    postJson('/api/motor', { state_value: 'on', test_id: activeTestId })
      .then(() => {
        setMotorUiState('on');
        addLogMessage('Motor ON');
      })
      .catch(() => addLogMessage('Error al encender motor'));
  });

  $('motor-off')?.addEventListener('click', () => {
    postJson('/api/motor', { state_value: 'off', test_id: activeTestId })
      .then(() => {
        setMotorUiState('off');
        addLogMessage('Motor OFF');
      })
      .catch(() => addLogMessage('Error al apagar motor'));
  });

  ackBtn?.addEventListener('click', () => banner?.classList.add('hidden'));

  const openNewTest = () => {
    window.open('/static/new_test.html', 'nuevo_test', 'width=860,height=720,resizable=yes,scrollbars=yes');
  };

  $('btn-new-test')?.addEventListener('click', openNewTest);
  $('btn-history')?.addEventListener('click', () => openPopup('/static/historicos.html', 960, 820));

  $('btn-abort')?.addEventListener('click', async () => {
    if (!activeTestId) { alert('No hay ensayo seleccionado.'); return; }
    const targetId = activeTestId;
    const confirmed = confirm(`Seguro que deseas abortar el ensayo ${targetId}?`);
    if (!confirmed) return;
    
    // ✅ Marcar el test localmente como "abortando" INMEDIATAMENTE
    const active = tests.get(targetId);
    if (active) {
      active._previousState = active.state;  // Guardar estado anterior para restaurar si falla
      active.state = 'aborting_phase1';      // Marcar localmente como abortando
    }
    
    // ✅ Usar la función para deshabilitar (mantiene consistencia y sincronización)
    updateAbortButtonState();
    
    try {
      await postJson('/api/test/abort', { test_id: targetId });
      addLogMessage(`Ensayo ${targetId} abortado por operador`);
      console.log(`[UI] Comando de aborto enviado para test ${targetId}`);
      // ✅ NO eliminar el test aquí - esperar a que el controlador confirme aborted_cleanup
      // El estado local 'aborting_phase1' mantendrá el botón deshabilitado hasta que el servidor confirme
    } catch (err) {
      console.warn(err);
      addLogMessage('Error al abortar ensayo');
      alert('No se pudo abortar el ensayo. Revisar conexion.');
      
      // ✅ Restaurar estado anterior si falló el comando
      if (active && active._previousState !== undefined) {
        active.state = active._previousState;
        delete active._previousState;
      }
      // ✅ Re-habilitar el botón usando la función (mantiene consistencia)
      updateAbortButtonState();
    }
  });

  function openPopup(path, width, height) {
    const w = Math.max(480, Math.round(width));
    const h = Math.max(360, Math.round(height));
    const features = `width=${w},height=${h},resizable=yes,scrollbars=yes`;
    window.open(path, '_blank', features);
  }

  window.addEventListener('message', (event) => {
    if (event.origin !== window.location.origin) return;
    const { data, source, origin } = event;
    if (data?.type === 'test-started' && data.test) {
      const entry = ensureTestEntry(data.test);
      activeTestId = entry.test_id;
      renderTabs();
      renderActiveTest();
      return;
    }
    if (data?.type === 'request-active-tests') {
      const payload = Array.from(tests.values()).map((test) => ({
        test_id: test.test_id,
        branch_id: test.branch_id,
        state: test.state || 'unknown',
        mode: test.mode || 'test',
      }));
      source?.postMessage({ type: 'active-tests', tests: payload }, origin);
    }
  });

  updateUnitLabel('bar');

  function showHardwareAlert(message, detail) {
    if (hardwareAlertDismissed || hardwareAlertModal) {
      return;
    }

    const modal = document.createElement('div');
    modal.className = 'hardware-alert-modal';
    modal.innerHTML = `
      <div class="modal-overlay">
        <div class="modal-content warning">
          <div class="modal-header">
            <h2>⚠️ Problemas de comunicación con hardware</h2>
          </div>
          <div class="modal-body">
            <p>${message}</p>
            ${detail ? `<p class="modal-detail">${detail}</p>` : ''}
            <p class="modal-info">La HMI continúa operativa, pero los valores de sensores y la curva de presión no se actualizarán hasta recuperar la comunicación.</p>
          </div>
          <div class="modal-footer">
            <button id="hardware-alert-close" class="btn btn-primary">Cerrar</button>
          </div>
        </div>
      </div>
    `;

    document.body.appendChild(modal);
    hardwareAlertModal = modal;

    document.getElementById('hardware-alert-close').addEventListener('click', () => {
      hardwareAlertDismissed = true;
      hideHardwareAlert({ resetDismissed: false });
    });
  }

  function hideHardwareAlert(options = {}) {
    const { resetDismissed = true } = options;
    if (hardwareAlertModal && document.body.contains(hardwareAlertModal)) {
      document.body.removeChild(hardwareAlertModal);
    }
    hardwareAlertModal = null;
    if (resetDismissed) {
      hardwareAlertDismissed = false;
    }
  }

  // ✅ Variables para popup de modo seguro
  let safeModeModal = null;
  let safeModeDismissed = false;

  function showSafeModeAlert(triggeredAt, errorType) {
    if (safeModeDismissed || safeModeModal) {
      return;
    }

    const triggeredTime = triggeredAt 
      ? new Date(triggeredAt).toLocaleString('es-ES')
      : 'recientemente';

    const modal = document.createElement('div');
    modal.className = 'safe-mode-alert-modal';
    modal.innerHTML = `
      <div class="modal-overlay">
        <div class="modal-content warning">
          <div class="modal-header">
            <h2>🛡️ Modo Seguro Activado</h2>
          </div>
          <div class="modal-body">
            <p><strong>Se perdió la comunicación con los transmisores de presión y/o la válvula proporcional por más de 3 segundos.</strong></p>
            <p>Acciones que se aplicaron automáticamente:</p>
            <ul style="margin: 12px 0; padding-left: 20px;">
              <li>Se cerraron las ramas para proteger el banco</li>
              <li>El motor quedó apagado</li>
              <li>Los ensayos quedan en su estado actual</li>
            </ul>
            <p class="modal-info" style="margin-top: 12px; font-size: 0.9em; color: #6b7280;">
              ⏱️ Activado: ${triggeredTime}<br>
              ⚠️ Revise la conexión I2C. El sistema continuará cuando se recupere la comunicación.
            </p>
          </div>
          <div class="modal-footer">
            <button id="safe-mode-alert-close" class="btn btn-primary">Entendido</button>
          </div>
        </div>
      </div>
    `;

    document.body.appendChild(modal);
    safeModeModal = modal;

    document.getElementById('safe-mode-alert-close').addEventListener('click', () => {
      safeModeDismissed = true;
      hideSafeModeAlert({ resetDismissed: false });
    });
  }

  function hideSafeModeAlert(options = {}) {
    const { resetDismissed = true } = options;
    if (safeModeModal && document.body.contains(safeModeModal)) {
      document.body.removeChild(safeModeModal);
    }
    safeModeModal = null;
    if (resetDismissed) {
      safeModeDismissed = false;
    }
  }

  // Función para mostrar popup cuando el cleanup está completo
  function showCleanupCompletedPopup(testEntry, type) {
    // ✅ PREVENIR MÚLTIPLES POPUPS: Verificar si ya existe uno
    const existingModal = document.querySelector('.test-cleanup-modal');
    if (existingModal) {
      console.log('[UI] Popup de cleanup ya existe, omitiendo duplicado');
      return;  // Ya hay un popup mostrándose
    }
    
    const isCompleted = type === 'completed';
    const title = isCompleted ? '✅ Ensayo Finalizado' : '❌ Ensayo Abortado';
    const icon = isCompleted ? '✅' : '❌';
    const message = isCompleted 
      ? 'El ensayo ha finalizado y la rama ha sido despresurizada completamente.'
      : 'El ensayo ha sido abortado y la rama ha sido despresurizada completamente.';
    
    // Crear modal de notificación
    const modal = document.createElement('div');
    modal.className = 'test-cleanup-modal';
    modal.innerHTML = `
      <div class="modal-overlay">
        <div class="modal-content">
          <div class="modal-header">
            <h2>${title}</h2>
          </div>
          <div class="modal-body">
            <p><strong>Test ID:</strong> ${testEntry.test_id}</p>
            <p><strong>Rama:</strong> ${testEntry.branch_id || 'N/A'}</p>
            <p><strong>Duración:</strong> ${testEntry.elapsed_time_display || 'N/A'}</p>
            <p class="completion-message">${message}</p>
            <p class="completion-info" style="margin-top: 12px; font-size: 0.9em; color: #6b7280;">
              ${icon} La rama ha sido liberada y está lista para el próximo ensayo.
            </p>
          </div>
          <div class="modal-footer">
            <button id="close-cleanup-modal" class="btn btn-primary">Cerrar</button>
          </div>
        </div>
      </div>
    `;
    
    // Agregar al DOM
    document.body.appendChild(modal);
    
    // ✅ Event listener: Cerrar popup Y cerrar pestaña
    document.getElementById('close-cleanup-modal').addEventListener('click', () => {
      if (document.body.contains(modal)) {
        document.body.removeChild(modal);
      }
      
      // Cerrar la pestaña del test
      const testId = testEntry.test_id;
      console.log(`[UI] Cerrando pestaña del test ${testId} después de cleanup`);
      
      tests.delete(testId);
      if (activeTestId === testId) {
        // Si era la pestaña activa, cambiar a sistema o a otro test
        if (tests.size) {
          activeTestId = Array.from(tests.keys()).pop();
        } else {
          activeTestId = '__system__';
        }
      }
      
      renderTabs();
      renderActiveTest();
      updateAbortButtonState();
    });
    
    // ✅ NO auto-cerrar - el usuario debe cerrar manualmente para cerrar la pestaña
  }
})();

