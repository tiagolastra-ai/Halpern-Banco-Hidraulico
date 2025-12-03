import time
import board
import busio
import adafruit_ads1x15.ads1115 as ADS
from adafruit_ads1x15.analog_in import AnalogIn
import adafruit_mcp4725
import RPi.GPIO as GPIO

print("=" * 60)
print("PRUEBA DE PROTOTIPO - COMPONENTES 3.3V")
print("=" * 60)

try:
    # I2C
    print("\n[1/4] Inicializando I2C...")
    i2c = busio.I2C(board.SCL, board.SDA)
    print("✓ I2C inicializado (Pines 3 y 5)")

    # ADS1115 (ADC)
    print("\n[2/4] Inicializando ADS1115 (ADC)...")
    ads = ADS.ADS1115(i2c, gain=1)  # Gain=1 para ±4.096V (3.3V max)
    chan0 = AnalogIn(ads, ADS.P0)  # Potenciómetro 1
    chan1 = AnalogIn(ads, ADS.P1)  # Potenciómetro 2
    chan2 = AnalogIn(ads, ADS.P2)  # Potenciómetro 3
    print("✓ ADS1115 inicializado")

    # MCP4725 (DAC)
    print("\n[3/4] Inicializando MCP4725 (DAC)...")
    dac = adafruit_mcp4725.MCP4725(i2c, address=0x62)
    print("✓ MCP4725 inicializado")

    # GPIO
    print("\n[4/4] Inicializando GPIO...")
    GPIO.setmode(GPIO.BCM)
    MOTOR_PIN = 17
    VALVE_A_PIN = 27
    VALVE_B_PIN = 22
    GPIO.setup(MOTOR_PIN, GPIO.OUT)
    GPIO.setup(VALVE_A_PIN, GPIO.OUT)
    GPIO.setup(VALVE_B_PIN, GPIO.OUT)
    print("✓ GPIO inicializado")

    print("\n" + "=" * 60)
    print("PRUEBAS EN VIVO")
    print("=" * 60)

    # Test 1: Potenciómetros
    print("\n[TEST 1] POTENCIOMETROS B50K (5 lecturas):")
    print("  Girar los potenciómetros para ver cambios...")
    for i in range(5):
        v0 = chan0.voltage
        v1 = chan1.voltage
        v2 = chan2.voltage
        
        p0 = (v0 / 3.3) * 100  # Convertir a porcentaje
        p1 = (v1 / 3.3) * 100
        p2 = (v2 / 3.3) * 100
        
        print(f"  #{i+1}: Pot1={v0:.2f}V ({p0:.0f}%), Pot2={v1:.2f}V ({p1:.0f}%), Pot3={v2:.2f}V ({p2:.0f}%)")
        time.sleep(1)

    # Test 2: DAC
    print("\n[TEST 2] DAC (salida analógica):")
    voltages = [0.0, 1.0, 2.0, 3.0, 3.3]
    for v in voltages:
        dac_value = int((v / 3.3) * 4095)
        dac.raw_value = dac_value
        print(f"  DAC = {v:.1f}V (raw: {dac_value})")
        time.sleep(1)

    # Test 3: Motor
    print("\n[TEST 3] MOTOR (GPIO 17):")
    GPIO.output(MOTOR_PIN, GPIO.HIGH)
    print("  Motor ON (2 segundos)")
    time.sleep(2)
    GPIO.output(MOTOR_PIN, GPIO.LOW)
    print("  Motor OFF")

    # Test 4: Válvulas
    print("\n[TEST 4] VALVULAS ON/OFF:")
    GPIO.output(VALVE_A_PIN, GPIO.HIGH)
    print("  Válvula A ON (1 segundo)")
    time.sleep(1)
    GPIO.output(VALVE_A_PIN, GPIO.LOW)
    print("  Válvula A OFF")
    
    GPIO.output(VALVE_B_PIN, GPIO.HIGH)
    print("  Válvula B ON (1 segundo)")
    time.sleep(1)
    GPIO.output(VALVE_B_PIN, GPIO.LOW)
    print("  Válvula B OFF")

    print("\n" + "=" * 60)
    print("✓ TODAS LAS PRUEBAS COMPLETADAS EXITOSAMENTE")
    print("=" * 60)

except Exception as e:
    print(f"\n✗ ERROR: {e}")
    print("\nVerificar:")
    print("  1. Conexiones I2C (SDA=Pin3, SCL=Pin5)")
    print("  2. Alimentación 3.3V a ADS1115 y MCP4725")
    print("  3. Direcciones I2C (ejecutar: i2cdetect -y 1)")

finally:
    GPIO.cleanup()
    print("\n✓ GPIO cleanup completado")
