/*
 * Planta Hardware - Firmware I2C Esclavo
 * =======================================
 * 
 * Simula los transmisores de presión y la física del sistema hidráulico.
 * Actúa como esclavo I2C en dirección 0x08.
 * 
 * Control:
 * - GPIO: Lee 4 pines digitales (D2, D3, D4, D5) desde Raspberry Pi
 *   - D2: Válvula rama A (ON/OFF)
 *   - D3: Válvula rama B (ON/OFF)
 *   - D4: Motor (ON/OFF)
 *   - D5: Luz estado (ON/OFF) - no usado en simulación, solo lectura
 * - I2C: Recibe tensión (0-2.5V) para válvula proporcional, envía tensiones de sensores
 * 
 * Física simulada basada en MockHardwareManager del proyecto Python.
 */

#include <Wire.h>

// Comentar esta línea si no se desean logs por Serial
#define SERIAL_DEBUG 1

// ============================================================================
// CONFIGURACIÓN I2C
// ============================================================================

#define I2C_ADDRESS 0x08
#define I2C_BUFFER_SIZE 32

// ============================================================================
// CONFIGURACIÓN GPIO
// ============================================================================

// Pines digitales para leer desde Raspberry Pi
#define PIN_VALVE_RAMA_A 2        // D2: Válvula rama A (ON/OFF)
#define PIN_VALVE_RAMA_B 3        // D3: Válvula rama B (ON/OFF)
#define PIN_MOTOR 4               // D4: Motor (ON/OFF)
#define PIN_STATUS_LIGHT_COLECTOR 5  // D5: Luz estado colector (solo lectura)
#define PIN_STATUS_LIGHT_RAMA_A 6    // D6: Luz estado rama A (solo lectura)
#define PIN_STATUS_LIGHT_RAMA_B 7    // D7: Luz estado rama B (solo lectura)

// ============================================================================
// REGISTROS I2C
// ============================================================================

// Registros de lectura (sensores) - ahora contienen tensiones (0-2.5V)
#define REG_V_COLECTOR    0x00    // Tensión colector (float, 4 bytes)
#define REG_V_RAMA_A      0x04    // Tensión rama A (float, 4 bytes)
#define REG_V_RAMA_B      0x08    // Tensión rama B (float, 4 bytes)
#define REG_TEMPERATURA   0x0C    // Temperatura (float, 4 bytes)
#define REG_ERROR_STATUS  0x18    // Estado de error (uint8, 1 byte)

// Registros de escritura (comandos)
#define REG_VALVE_PROP_VOLTAGE 0x10  // Tensión válvula proporcional (float, 4 bytes) - 0-2.5V
#define REG_SYNC          0x17    // Comando de sincronización (uint8)

// ============================================================================
// CONSTANTES DE CONVERSIÓN
// ============================================================================

const float VOLTAGE_MIN_V = 0.0;
const float VOLTAGE_MAX_V = 2.5;
const float CURRENT_MIN_MA = 4.0;
const float CURRENT_MAX_MA = 20.0;
const float PRESSURE_MAX_BAR = 100.0;

// ============================================================================
// PARÁMETROS FÍSICOS (deben coincidir con protocol.py)
// ============================================================================

const float SIM_PRESSURE_RATE = 15.0;      // bar/s (tasa de cambio de presión)
const float SIM_TRANSFER_RATE = 10.0;      // bar/s (tasa de transferencia colector→rama)
const float SIM_TEMP_RATE = 0.5;           // °C/s (tasa de cambio de temperatura)
const float SIM_AMBIENT_TEMP = 25.0;       // °C (temperatura ambiente)
const float MOTOR_STARTUP_DELAY_S = 3.0;   // s (delay de arranque del motor)
const float SIM_DT = 0.01;                 // 10ms = 100Hz

// Rangos válidos
const float PRESSURE_MIN = 0.0;
const float PRESSURE_MAX = 100.0;
const float TEMP_MIN = 0.0;
const float TEMP_MAX = 100.0;

// ============================================================================
// VARIABLES DE ESTADO
// ============================================================================

// Valores físicos simulados (sin ruido)
float p_colector = 0.0;        // bar
float p_rama_a = 0.0;          // bar
float p_rama_b = 0.0;          // bar
float temperatura = 25.0;      // °C

// Comandos recibidos
float valve_prop_voltage = 0.0;  // V (0-2.5V) - tensión recibida por I2C
float valve_prop_ma = 4.0;       // mA (4-20) - calculada desde tensión
uint8_t motor_state = 0;         // 0=OFF, 1=ON (leído de GPIO)
uint8_t valve_rama_a = 0;        // 0=cerrada, 1=abierta (leído de GPIO)
uint8_t valve_rama_b = 0;        // 0=cerrada, 1=abierta (leído de GPIO)
uint8_t status_light_colector = 0;  // 0=OFF, 1=ON (leído de GPIO)
uint8_t status_light_rama_a = 0;    // 0=OFF, 1=ON (leído de GPIO)
uint8_t status_light_rama_b = 0;    // 0=OFF, 1=ON (leído de GPIO)

// Estado del motor
unsigned long motor_start_time = 0;  // ms
bool motor_ready = false;

// Estado de error
uint8_t error_status = 0;      // 0=OK, 1=error

// Registro solicitado para lectura I2C
uint8_t last_requested_register = REG_V_COLECTOR;  // Por defecto, leer sensores

// Timers para física
unsigned long last_physics_update = 0;  // ms

// Estado para logs serie fuera de interrupciones
#ifdef SERIAL_DEBUG
unsigned long last_serial_log_ms = 0;
const unsigned long SERIAL_LOG_INTERVAL_MS = 1000;
volatile uint8_t last_i2c_received_reg = 0;
volatile float last_i2c_valve_voltage = 0.0f;
volatile uint8_t last_i2c_error_status = 0;
#endif

// ============================================================================
// FUNCIONES HELPER
// ============================================================================

float clamp_float(float value, float min_val, float max_val) {
  if (value < min_val) return min_val;
  if (value > max_val) return max_val;
  return value;
}

// Convierte tensión (0-2.5V) → corriente (4-20mA)
// Simula: Tensión digital → MCP4725 (digital→analógico) → Convertidor V→A → Corriente
float voltage_to_current_ma(float voltage) {
  voltage = clamp_float(voltage, VOLTAGE_MIN_V, VOLTAGE_MAX_V);
  // Conversión lineal: 0V → 4mA, 2.5V → 20mA
  float current_ma = (voltage / VOLTAGE_MAX_V) * (CURRENT_MAX_MA - CURRENT_MIN_MA) + CURRENT_MIN_MA;
  return clamp_float(current_ma, CURRENT_MIN_MA, CURRENT_MAX_MA);
}

// Convierte presión (bar) → tensión (0-2.5V)
// Simula: Presión → Corriente 4-20mA → Tensión (salida convertidor A→V)
float pressure_to_voltage(float pressure) {
  pressure = clamp_float(pressure, PRESSURE_MIN, PRESSURE_MAX);
  // Convertir presión → corriente (lineal: 0 bar = 4mA, 100 bar = 20mA)
  float current_ma = (pressure / PRESSURE_MAX_BAR) * (CURRENT_MAX_MA - CURRENT_MIN_MA) + CURRENT_MIN_MA;
  // Convertir corriente → tensión (lineal: 4mA = 0V, 20mA = 2.5V)
  float voltage = ((current_ma - CURRENT_MIN_MA) / (CURRENT_MAX_MA - CURRENT_MIN_MA)) * VOLTAGE_MAX_V;
  return clamp_float(voltage, VOLTAGE_MIN_V, VOLTAGE_MAX_V);
}

float get_valve_opening_percent(float ma) {
  // Convierte mA a porcentaje de apertura (0-100%)
  // 4mA = 0% (pero físicamente 100% abierta para válvula NO)
  // 20mA = 100% (pero físicamente 0% abierta/cerrada)
  float normalized = (ma - CURRENT_MIN_MA) / (CURRENT_MAX_MA - CURRENT_MIN_MA);
  return normalized * 100.0;
}

// Generador de ruido gaussiano simple (Box-Muller aproximado)
float random_gauss(float mean, float stddev) {
  // Aproximación simple usando random()
  float u1 = random(0, 1000) / 1000.0;
  float u2 = random(0, 1000) / 1000.0;
  float z = sqrt(-2.0 * log(u1 + 0.0001)) * cos(2.0 * PI * u2);
  return mean + z * stddev;
}

// ============================================================================
// LECTURA GPIO
// ============================================================================

void read_gpio_states() {
  // Leer estados de pines digitales desde Raspberry Pi
  // Los pines son controlados directamente por la Raspberry Pi (3.3V).
  // HIGH (3.3V) = activo (ON), LOW (0V) = inactivo (OFF).
  
  uint8_t new_motor_state = (digitalRead(PIN_MOTOR) == HIGH) ? 1 : 0;
  uint8_t new_valve_rama_a = (digitalRead(PIN_VALVE_RAMA_A) == HIGH) ? 1 : 0;
  uint8_t new_valve_rama_b = (digitalRead(PIN_VALVE_RAMA_B) == HIGH) ? 1 : 0;
  uint8_t new_status_light_colector = (digitalRead(PIN_STATUS_LIGHT_COLECTOR) == HIGH) ? 1 : 0;
  uint8_t new_status_light_rama_a = (digitalRead(PIN_STATUS_LIGHT_RAMA_A) == HIGH) ? 1 : 0;
  uint8_t new_status_light_rama_b = (digitalRead(PIN_STATUS_LIGHT_RAMA_B) == HIGH) ? 1 : 0;
  
  // Detectar cambios en motor para resetear timer
  if (new_motor_state != motor_state) {
    motor_state = new_motor_state;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D4 (Motor): "));
    Serial.println(motor_state ? F("ON") : F("OFF"));
    #endif
    if (motor_state == 1) {
      motor_start_time = millis();
      motor_ready = false;
    }
  }
  
  if (new_valve_rama_a != valve_rama_a) {
    valve_rama_a = new_valve_rama_a;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D2 (Válvula rama A): "));
    Serial.println(valve_rama_a ? F("Abierta") : F("Cerrada"));
    #endif
  }
  
  if (new_valve_rama_b != valve_rama_b) {
    valve_rama_b = new_valve_rama_b;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D3 (Válvula rama B): "));
    Serial.println(valve_rama_b ? F("Abierta") : F("Cerrada"));
    #endif
  }
  
  if (new_status_light_colector != status_light_colector) {
    status_light_colector = new_status_light_colector;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D5 (Luz colector): "));
    Serial.println(status_light_colector ? F("ON") : F("OFF"));
    #endif
  }

  if (new_status_light_rama_a != status_light_rama_a) {
    status_light_rama_a = new_status_light_rama_a;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D6 (Luz rama A): "));
    Serial.println(status_light_rama_a ? F("ON") : F("OFF"));
    #endif
  }

  if (new_status_light_rama_b != status_light_rama_b) {
    status_light_rama_b = new_status_light_rama_b;
    #ifdef SERIAL_DEBUG
    Serial.print(F("[GPIO] D7 (Luz rama B): "));
    Serial.println(status_light_rama_b ? F("ON") : F("OFF"));
    #endif
  }
}

// ============================================================================
// SIMULACIÓN FÍSICA
// ============================================================================

void simulate_colector_pressure(float dt) {
  // Solo el motor puede generar presión
  if (motor_state == 0) {
    // Motor OFF: fuga más rápida cuando válvula está abierta
    float leak_rate;
    if (valve_prop_ma <= 8.0) {
      leak_rate = 2.0;  // bar/s (fuga rápida)
    } else {
      leak_rate = 0.5;  // bar/s (fuga normal)
    }
    p_colector = clamp_float(p_colector - leak_rate * dt, PRESSURE_MIN, PRESSURE_MAX);
    return;
  }
  
  // Motor ON pero en startup (primeros 3s): sin presión todavía
  if (!motor_ready) {
    unsigned long motor_uptime = millis() - motor_start_time;
    if (motor_uptime >= (MOTOR_STARTUP_DELAY_S * 1000)) {
      motor_ready = true;
    } else {
      return;
    }
  }
  
  // Motor ON y listo: presión depende de válvula proporcional
  float valve_opening_pct = get_valve_opening_percent(valve_prop_ma);
  
  // Target pressure: más "opening_pct" → más presión (porque cierra la válvula)
  // Válvula NO: 4mA=abierta=0bar, 20mA=cerrada=60bar
  float target_p = 60.0 * (valve_opening_pct / 100.0);
  
  // Acercar presión al target gradualmente
  float error = target_p - p_colector;
  float delta_p = error * SIM_PRESSURE_RATE * dt / 3.0;
  
  // Clamp delta para evitar cambios bruscos
  float max_delta = SIM_PRESSURE_RATE * dt;
  delta_p = clamp_float(delta_p, -max_delta, max_delta);
  
  p_colector = clamp_float(p_colector + delta_p, PRESSURE_MIN, PRESSURE_MAX);
}

void simulate_branch_pressure_transfer(float dt, bool valve_open, float* p_branch) {
  if (valve_open) {
    // Válvula abierta: presiones se equilibran
    float delta_p = (p_colector - *p_branch) * SIM_TRANSFER_RATE * dt;
    
    // Limitar velocidad de transferencia
    float max_transfer = SIM_TRANSFER_RATE * dt;
    delta_p = clamp_float(delta_p, -max_transfer, max_transfer);
    
    *p_branch = clamp_float(*p_branch + delta_p, PRESSURE_MIN, PRESSURE_MAX);
    
    // El colector pierde presión al transferir (conservación)
    p_colector = clamp_float(p_colector - delta_p * 0.1, PRESSURE_MIN, PRESSURE_MAX);
  } else {
    // Válvula cerrada: pequeña fuga natural (muy lenta)
    float leak_rate = 0.005;  // bar/s
    *p_branch = clamp_float(*p_branch - leak_rate * dt, PRESSURE_MIN, PRESSURE_MAX);
  }
}

void simulate_temperature(float dt) {
  if (motor_state == 1 && motor_ready) {
    // Motor ON: sube temperatura
    float target_t = SIM_AMBIENT_TEMP + 15.0;  // +15°C sobre ambiente
    float delta_t = (target_t - temperatura) * SIM_TEMP_RATE * dt / 10.0;
    temperatura = clamp_float(temperatura + delta_t, TEMP_MIN, TEMP_MAX);
  } else {
    // Motor OFF: baja hacia ambiente
    float delta_t = (SIM_AMBIENT_TEMP - temperatura) * SIM_TEMP_RATE * dt / 5.0;
    temperatura = clamp_float(temperatura + delta_t, TEMP_MIN, TEMP_MAX);
  }
}

void update_physics() {
  unsigned long now = millis();
  unsigned long elapsed = now - last_physics_update;
  
  // Actualizar física a 100Hz (cada 10ms)
  if (elapsed >= 10) {
    float dt = elapsed / 1000.0;  // Convertir a segundos
    dt = clamp_float(dt, 0.0, 0.1);  // Limitar dt máximo a 100ms
    
    // 1. Leer estados GPIO
    read_gpio_states();
    
    // 2. Actualizar corriente de válvula proporcional desde tensión recibida
    valve_prop_ma = voltage_to_current_ma(valve_prop_voltage);
    
    // 3. Simular presión del colector
    simulate_colector_pressure(dt);
    
    // 4. Simular transferencia de presión ramas
    simulate_branch_pressure_transfer(dt, valve_rama_a == 1, &p_rama_a);
    simulate_branch_pressure_transfer(dt, valve_rama_b == 1, &p_rama_b);
    
    // 5. Simular temperatura
    simulate_temperature(dt);
    
    last_physics_update = now;
  }
}

// Aplicar ruido realista a sensores
float add_sensor_noise(float true_value, bool motor_on, bool flow_active, float vibration_level) {
  // 1. Ruido de medición (electrónico) - siempre presente
  float measurement_noise = random_gauss(0.0, 0.01);
  
  // 2. Ruido de vibración (solo si motor está ON)
  float vibration_noise = 0.0;
  if (motor_on) {
    vibration_noise = random_gauss(0.0, 0.02 * vibration_level);
  }
  
  // 3. Pulsaciones del sistema (solo si hay flujo activo)
  float pulsation_noise = 0.0;
  if (flow_active) {
    float pulsation_freq = 10.0;  // Hz
    float pulsation_amplitude = 0.03;  // ±0.03 bar
    pulsation_noise = pulsation_amplitude * sin(millis() * pulsation_freq * 2.0 * PI / 1000.0);
  }
  
  // 4. Ruido de alta frecuencia
  float hf_noise = random_gauss(0.0, 0.005);
  
  float total_noise = measurement_noise + vibration_noise + pulsation_noise + hf_noise;
  return clamp_float(true_value + total_noise, PRESSURE_MIN, PRESSURE_MAX);
}

// ============================================================================
// CALLBACKS I2C
// ============================================================================

void receiveEvent(int numBytes) {
  if (numBytes == 0) return;
  
  int reg = Wire.read();  // Leer registro
  #ifdef SERIAL_DEBUG
  last_i2c_received_reg = reg;
  #endif
  
  // Si solo recibimos 1 byte, es probablemente el registro solicitado para lectura
  // Guardarlo para usar en requestEvent()
  if (numBytes == 1) {
    last_requested_register = reg;
    return;
  }
  
  // Leer datos según el registro (escritura)
  if (reg == REG_VALVE_PROP_VOLTAGE && numBytes >= 5) {
    // Leer float (4 bytes) - tensión 0-2.5V
    union {
      float f;
      uint8_t b[4];
    } u;
    for (int i = 0; i < 4 && Wire.available(); i++) {
      u.b[i] = Wire.read();
    }
    valve_prop_voltage = clamp_float(u.f, VOLTAGE_MIN_V, VOLTAGE_MAX_V);
    #ifdef SERIAL_DEBUG
    last_i2c_valve_voltage = valve_prop_voltage;
    #endif
    // La corriente se calculará en update_physics() desde la tensión
  }
  else if (reg == REG_SYNC && numBytes >= 2) {
    Wire.read();  // Leer y descartar byte de sincronización
  }
  
  // Limpiar buffer si hay bytes restantes
  while (Wire.available()) {
    Wire.read();
  }
}

// ============================================================================
// SETUP Y LOOP
// ============================================================================

void setup() {
  #ifdef SERIAL_DEBUG
  Serial.begin(115200);
  while (!Serial) {
    ; // Esperar a conexión serie
  }
  Serial.println(F("[FW] Inicio de firmware planta"));
  #endif
  // Inicializar I2C como esclavo
  Wire.begin(I2C_ADDRESS);
  Wire.onReceive(receiveEvent);
  Wire.onRequest(requestEvent);
  
  // Configurar pines GPIO como entradas controladas por la Raspberry Pi
  pinMode(PIN_VALVE_RAMA_A, INPUT);
  pinMode(PIN_VALVE_RAMA_B, INPUT);
  pinMode(PIN_MOTOR, INPUT);
  pinMode(PIN_STATUS_LIGHT_COLECTOR, INPUT);
  pinMode(PIN_STATUS_LIGHT_RAMA_A, INPUT);
  pinMode(PIN_STATUS_LIGHT_RAMA_B, INPUT);
  
  // Inicializar semilla aleatoria
  randomSeed(analogRead(0));
  
  // Inicializar timers
  last_physics_update = millis();
  
  // Estado inicial seguro
  valve_prop_voltage = 0.0;  // 0V = 4mA = abierta (seguro)
  valve_prop_ma = CURRENT_MIN_MA;
  motor_state = 0;
  valve_rama_a = 0;
  valve_rama_b = 0;
  
  // No hay error inicial
  error_status = 0;
}

void loop() {
  // Actualizar física del sistema
  update_physics();
  
  #ifdef SERIAL_DEBUG
  unsigned long now = millis();
  if (now - last_serial_log_ms >= SERIAL_LOG_INTERVAL_MS) {
    last_serial_log_ms = now;

    uint8_t received_reg;
    float i2c_voltage;
    uint8_t i2c_err;
    noInterrupts();
    received_reg = last_i2c_received_reg;
    i2c_voltage = last_i2c_valve_voltage;
    i2c_err = last_i2c_error_status;
    interrupts();

    Serial.println(F("------ Estado Planta ------"));
    Serial.print(F("GPIO D2 (Válvula rama A): "));
    Serial.println(valve_rama_a ? F("Abierta") : F("Cerrada"));
    Serial.print(F("GPIO D3 (Válvula rama B): "));
    Serial.println(valve_rama_b ? F("Abierta") : F("Cerrada"));
    Serial.print(F("GPIO D4 (Motor): "));
    Serial.println(motor_state ? F("ON") : F("OFF"));
    Serial.print(F("GPIO D5 (Luz colector): "));
    Serial.println(status_light_colector ? F("ON") : F("OFF"));
    Serial.print(F("GPIO D6 (Luz rama A): "));
    Serial.println(status_light_rama_a ? F("ON") : F("OFF"));
    Serial.print(F("GPIO D7 (Luz rama B): "));
    Serial.println(status_light_rama_b ? F("ON") : F("OFF"));

    Serial.print(F("Válvula proporcional: "));
    Serial.print(valve_prop_voltage, 4);
    Serial.print(F(" V ("));
    Serial.print(valve_prop_ma, 2);
    Serial.println(F(" mA)"));

    Serial.print(F("Último registro I2C recibido: 0x"));
    Serial.println(received_reg, HEX);
    Serial.print(F("Última tensión recibida: "));
    Serial.print(i2c_voltage, 4);
    Serial.println(F(" V"));

    Serial.print(F("Presiones -> Colector: "));
    Serial.print(p_colector, 2);
    Serial.print(F(" bar | Rama A: "));
    Serial.print(p_rama_a, 2);
    Serial.print(F(" bar | Rama B: "));
    Serial.print(p_rama_b, 2);
    Serial.println(F(" bar"));

    Serial.print(F("Temperatura: "));
    Serial.print(temperatura, 2);
    Serial.println(F(" °C"));

    Serial.print(F("Estado de error I2C: "));
    Serial.println(i2c_err);
    Serial.println(F("---------------------------"));
  }
  #endif
  
  // El manejo de lectura I2C se hace en requestEvent
  // (Wire library maneja esto automáticamente)
}

// Manejo de solicitud I2C (lectura) - se llama cuando maestro solicita datos
void requestEvent() {
  // Esta función se llama cuando el maestro solicita datos
  // Usar el último registro solicitado (guardado en receiveEvent cuando se envía el comando)
  uint8_t reg = last_requested_register;
  
  // Responder según el registro solicitado
  if (reg >= REG_V_COLECTOR && reg <= REG_TEMPERATURA) {
    // Solicitud de lectura de sensores - responder con tensiones (0-2.5V)
    // Detectar flujo activo y vibración para ruido
    bool motor_on = (motor_state == 1 && motor_ready);
    bool flow_active = false;
    if (motor_on) {
      float p_diff_a = abs(p_colector - p_rama_a);
      float p_diff_b = abs(p_colector - p_rama_b);
      flow_active = ((valve_rama_a == 1 && p_diff_a > 1.0) || 
                     (valve_rama_b == 1 && p_diff_b > 1.0));
    }
    float vibration_level = motor_on ? min(1.0, p_colector / 60.0) : 0.0;
    
    // Aplicar ruido a valores reales
    float p_col_measured = add_sensor_noise(p_colector, motor_on, flow_active, vibration_level);
    float p_a_measured = add_sensor_noise(p_rama_a, motor_on, flow_active, vibration_level);
    float p_b_measured = add_sensor_noise(p_rama_b, motor_on, flow_active, vibration_level);
    float temp_measured = temperatura + random_gauss(0.0, 0.2);  // Ruido de temperatura
    temp_measured = clamp_float(temp_measured, TEMP_MIN, TEMP_MAX);
    
    // Convertir presiones → tensiones (0-2.5V)
    // Simula: Presión → Corriente 4-20mA → Tensión (salida convertidor A→V)
    float v_col = pressure_to_voltage(p_col_measured);
    float v_a = pressure_to_voltage(p_a_measured);
    float v_b = pressure_to_voltage(p_b_measured);
    
    // Enviar valores (maestro lee desde registro 0x00)
    // Por simplicidad, siempre enviamos todos los sensores
    union {
      float f;
      uint8_t b[4];
    } u;
    
    // Tensión colector
    u.f = v_col;
    Wire.write(u.b, 4);
    
    // Tensión rama A
    u.f = v_a;
    Wire.write(u.b, 4);
    
    // Tensión rama B
    u.f = v_b;
    Wire.write(u.b, 4);
    
    // Temperatura (enviada directamente, no como tensión)
    u.f = temp_measured;
    Wire.write(u.b, 4);
    
    // Estado de error (último byte)
    Wire.write(error_status);
    #ifdef SERIAL_DEBUG
    last_i2c_error_status = error_status;
    #endif
  }
  else if (reg == REG_ERROR_STATUS) {
    // Solo estado de error
    Wire.write(error_status);
    #ifdef SERIAL_DEBUG
    last_i2c_error_status = error_status;
    #endif
  }
  else {
    // Registro desconocido - responder con error
    Wire.write(0xFF);  // Valor de error
    #ifdef SERIAL_DEBUG
    last_i2c_error_status = 0xFF;
    #endif
  }
}




