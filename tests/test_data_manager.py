"""
Tests unitarios para DataManager
"""

import unittest
import time
from src.persistence.data_manager import DataManager
from src.config import DEADBAND_ABS, WATCHDOG_TIME


class TestDataManager(unittest.TestCase):
    """Tests para DataManager"""
    
    def setUp(self):
        """Configuración inicial para cada test"""
        self.data_manager = DataManager()
    
    def test_should_save_data_deadband_abs(self):
        """Test que verifica guardado por deadband absoluto"""
        test_id = "test_001"
        test_type = "6min"
        current_time = time.time()
        
        # Primera llamada - debe guardar
        should_save = self.data_manager.should_save_data(
            test_id, test_type, 10.0, current_time
        )
        self.assertTrue(should_save, "Primera llamada debe guardar")
        
        # Segunda llamada con cambio pequeño - no debe guardar
        should_save = self.data_manager.should_save_data(
            test_id, test_type, 10.02, current_time + 1
        )
        self.assertFalse(should_save, "Cambio pequeño no debe guardar")
        
        # Tercera llamada con cambio grande - debe guardar
        should_save = self.data_manager.should_save_data(
            test_id, test_type, 10.1, current_time + 2
        )
        self.assertTrue(should_save, "Cambio grande debe guardar")
    
    def test_should_save_data_watchdog(self):
        """Test que verifica guardado por watchdog temporal"""
        test_id = "test_002"
        test_type = "6min"
        current_time = time.time()
        
        # Primera llamada
        self.data_manager.should_save_data(test_id, test_type, 10.0, current_time)
        
        # Llamada después del watchdog - debe guardar
        watchdog_time = WATCHDOG_TIME[test_type]
        should_save = self.data_manager.should_save_data(
            test_id, test_type, 10.0, current_time + watchdog_time + 1
        )
        self.assertTrue(should_save, "Debe guardar por watchdog")
    
    def test_should_continue_after_blackout(self):
        """Test que verifica lógica de recovery post-blackout"""
        test_id = "test_003"
        
        # Test con caída pequeña - debe continuar
        action, reason = self.data_manager.should_continue_after_blackout(
            test_id, 47.0, 47.5  # Caída < 1.5%
        )
        self.assertEqual(action, 'continue')
        self.assertIn('1.5%', reason)
        
        # Test con caída media - debe represurizar
        action, reason = self.data_manager.should_continue_after_blackout(
            test_id, 40.0, 47.5  # Caída ~15%
        )
        self.assertEqual(action, 'repress')
        self.assertIn('represurizar', reason)
        
        # Test con caída grande - debe abortar
        action, reason = self.data_manager.should_continue_after_blackout(
            test_id, 30.0, 47.5  # Caída > 20%
        )
        self.assertEqual(action, 'abort')
        self.assertIn('20%', reason)
    
    def test_create_sensor_data(self):
        """Test que verifica creación de SensorData"""
        test_id = "test_004"
        pressure = 45.2
        temperature = 23.5
        
        sensor_data = self.data_manager.create_sensor_data(
            test_id=test_id,
            pressure_bar=pressure,
            temperature_c=temperature,
            valve_state="50%",
            motor_state=True
        )
        
        self.assertEqual(sensor_data.test_id, test_id)
        self.assertEqual(sensor_data.pressure_bar, pressure)
        self.assertEqual(sensor_data.temperature_c, temperature)
        self.assertEqual(sensor_data.valve_state, "50%")
        self.assertEqual(sensor_data.motor_state, True)
    
    def test_get_deadband_config(self):
        """Test que verifica obtención de configuración deadband"""
        config = self.data_manager.get_deadband_config("6min")
        
        self.assertIn('deadband_abs', config)
        self.assertIn('deadband_percent', config)
        self.assertIn('watchdog_time', config)
        self.assertEqual(config['deadband_abs'], DEADBAND_ABS['6min'])
    
    def test_reset_test_state(self):
        """Test que verifica reset de estado de test"""
        test_id = "test_005"
        current_time = time.time()
        
        # Usar el test
        self.data_manager.should_save_data(test_id, "1h", 10.0, current_time)
        
        # Verificar que tiene estado
        state = self.data_manager.get_test_state(test_id)
        self.assertIsNotNone(state['last_pressure'])
        
        # Reset
        self.data_manager.reset_test_state(test_id)
        
        # Verificar que se limpió
        state = self.data_manager.get_test_state(test_id)
        self.assertIsNone(state['last_pressure'])


if __name__ == '__main__':
    unittest.main()

