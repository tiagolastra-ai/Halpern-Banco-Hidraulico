/*
 * Arduino Digital Twin - Firmware I2C Esclavo
 * ============================================
 * 
 * Simula los transmisores de presión y la física del sistema hidráulico.
 * Actúa como esclavo I2C en dirección 0x08.
 * 
 * Física simulada basada en MockHardwareManager del proyecto Python.
 */

#include <Wire.h>

// ============================================================================
// CONFIGURACIÓN I2C
// ============================================================================

#define I2C_ADDRESS 0x08
#define I2C_BUFFER_SIZE 32

// ============================================================================
// REGISTROS I2C
// ============================================================================

// Registros de lectura (sensores)
#define REG_P_COLECTOR    0x00    // Presión colector (float, 4 bytes)
#define REG_P_RAMA_A      0x04    // Presión rama A (float, 4 bytes)
#define REG_P_RAMA_B      0x08    // Presión rama B (float, 4 bytes)
#define REG_TEMPERATURA   0x0C    // Temperatura (float, 4 bytes)
#define REG_ERROR_STATUS  0x18    // Estado de error (uint8, 1 byte)

// Registros de escritura (comandos)
#define REG_VALVE_PROP_MA 0x10    // Comando válvula proporcional (float, 4 bytes)
#define REG_MOTOR_STATE   0x14    // Estado motor (uint8: 0=OFF, 1=ON)
#define REG_VALVE_RAMA_A  0x15    // Estado válvula rama A (uint8: 0=cerrada, 1=abierta)
#define REG_VALVE_RAMA_B  0x16    // Estado válvula rama B (uint8: 0=cerrada, 1=abierta)
#define REG_SYNC          0x17    // Comando de sincronización (uint8)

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
const float VALVE_MIN_MA = 4.0;
const float VALVE_MAX_MA = 20.0;

// ============================================================================
// VARIABLES DE ESTADO
// ============================================================================

// Valores físicos simulados (sin ruido)
float p_colector = 0.0;        // bar
float p_rama_a = 0.0;          // bar
float p_rama_b = 0.0;          // bar
float temperatura = 25.0;      // °C

// Comandos recibidos
float valve_prop_ma = 4.0;     // mA (4-20)
uint8_t motor_state = 0;       // 0=OFF, 1=ON
uint8_t valve_rama_a = 0;      // 0=cerrada, 1=abierta
uint8_t valve_rama_b = 0;      // 0=cerrada, 1=abierta

// Estado del motor
unsigned long motor_start_time = 0;  // ms
bool motor_ready = false;

// Estado de error
uint8_t error_status = 0;      // 0=OK, 1=error

// Registro solicitado para lectura I2C
uint8_t last_requested_register = REG_P_COLECTOR;  // Por defecto, leer sensores

// Timers para física
unsigned long last_physics_update = 0;  // ms

// ============================================================================
// FUNCIONES HELPER
// ============================================================================

float clamp_float(float value, float min_val, float max_val) {
  if (value < min_val) return min_val;
  if (value > max_val) return max_val;
  return value;
}

float get_valve_opening_percent(float ma) {
  // Convierte mA a porcentaje de apertura (0-100%)
  // 4mA = 0% (pero físicamente 100% abierta para válvula NO)
  // 20mA = 100% (pero físicamente 0% abierta/cerrada)
  float normalized = (ma - VALVE_MIN_MA) / (VALVE_MAX_MA - VALVE_MIN_MA);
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
    
    // 1. Simular presión del colector
    simulate_colector_pressure(dt);
    
    // 2. Simular transferencia de presión ramas
    simulate_branch_pressure_transfer(dt, valve_rama_a == 1, &p_rama_a);
    simulate_branch_pressure_transfer(dt, valve_rama_b == 1, &p_rama_b);
    
    // 3. Simular temperatura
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
  
  // Si solo recibimos 1 byte, es probablemente el registro solicitado para lectura
  // Guardarlo para usar en requestEvent()
  if (numBytes == 1) {
    last_requested_register = reg;
    return;
  }
  
  // Leer datos según el registro (escritura)
  if (reg == REG_VALVE_PROP_MA && numBytes >= 5) {
    // Leer float (4 bytes)
    union {
      float f;
      uint8_t b[4];
    } u;
    for (int i = 0; i < 4 && Wire.available(); i++) {
      u.b[i] = Wire.read();
    }
    valve_prop_ma = clamp_float(u.f, VALVE_MIN_MA, VALVE_MAX_MA);
  }
  else if (reg == REG_MOTOR_STATE && numBytes >= 2) {
    uint8_t new_state = Wire.read();
    if (new_state != motor_state) {
      motor_state = new_state;
      if (motor_state == 1) {
        motor_start_time = millis();
        motor_ready = false;
      }
    }
  }
  else if (reg == REG_VALVE_RAMA_A && numBytes >= 2) {
    valve_rama_a = Wire.read();
  }
  else if (reg == REG_VALVE_RAMA_B && numBytes >= 2) {
    valve_rama_b = Wire.read();
  }
  else if (reg == REG_SYNC && numBytes >= 2) {
    Wire.read();  // Leer y descartar byte de sincronización
  }
  
  // Limpiar buffer si hay bytes restantes
  while (Wire.available()) {
    Wire.read();
  }
}

// Función helper para escribir registro (no se usa en este diseño)
// void write_register(uint8_t reg, uint8_t* data, uint8_t len) {
//   Wire.write(reg);
//   Wire.write(data, len);
// }

// ============================================================================
// SETUP Y LOOP
// ============================================================================

void setup() {
  // Inicializar I2C como esclavo
  Wire.begin(I2C_ADDRESS);
  Wire.onReceive(receiveEvent);
  Wire.onRequest(requestEvent);
  
  // Inicializar semilla aleatoria
  randomSeed(analogRead(0));
  
  // Inicializar timers
  last_physics_update = millis();
  
  // Estado inicial seguro
  valve_prop_ma = VALVE_MIN_MA;  // 4mA = abierta (seguro)
  motor_state = 0;
  valve_rama_a = 0;
  valve_rama_b = 0;
  
  // No hay error inicial
  error_status = 0;
}

void loop() {
  // Actualizar física del sistema
  update_physics();
  
  // El manejo de lectura I2C se hace en requestEvent
  // pero necesitamos manejar solicitudes aquí
  // (Wire library maneja esto automáticamente)
}

// Manejo de solicitud I2C (lectura) - se llama cuando maestro solicita datos
void requestEvent() {
  // Esta función se llama cuando el maestro solicita datos
  // Usar el último registro solicitado (guardado en receiveEvent cuando se envía el comando)
  uint8_t reg = last_requested_register;
  
  // Responder según el registro solicitado
  if (reg >= REG_P_COLECTOR && reg <= REG_TEMPERATURA) {
    // Solicitud de lectura de sensores - responder con todos los sensores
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
    
    // Enviar valores (maestro lee desde registro 0x00)
    // Por simplicidad, siempre enviamos todos los sensores
    union {
      float f;
      uint8_t b[4];
    } u;
    
    // Presión colector
    u.f = p_col_measured;
    Wire.write(u.b, 4);
    
    // Presión rama A
    u.f = p_a_measured;
    Wire.write(u.b, 4);
    
    // Presión rama B
    u.f = p_b_measured;
    Wire.write(u.b, 4);
    
    // Temperatura
    u.f = temp_measured;
    Wire.write(u.b, 4);
    
    // Estado de error (último byte)
    Wire.write(error_status);
  }
  else if (reg == REG_ERROR_STATUS) {
    // Solo estado de error
    Wire.write(error_status);
  }
  else {
    // Registro desconocido - responder con error
    Wire.write(0xFF);  // Valor de error
  }
}

