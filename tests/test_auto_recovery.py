"""
Tests unitarios para AutoRecovery
"""

import unittest
from unittest.mock import Mock, patch
from datetime import datetime
from src.recovery.auto_recovery import AutoRecovery
from src.models.test_model import Test


class TestAutoRecovery(unittest.TestCase):
    """Tests para AutoRecovery"""
    
    def setUp(self):
        """Configuración inicial para cada test"""
        self.storage_manager = Mock()
        self.data_manager = Mock()
        self.auto_recovery = AutoRecovery(self.storage_manager, self.data_manager)
    
    def test_determine_recovery_strategy_continue(self):
        """Test que verifica estrategia de continuar directamente"""
        test = Test(
            id="test_001",
            operator="Test Operator",
            test_type="6min",
            branch="A",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Simular presión con caída pequeña
        with patch.object(self.auto_recovery, '_simulate_current_pressure', return_value=47.0):
            self.data_manager.should_continue_after_blackout.return_value = ('continue', 'Caída < 1.5%')
            
            action, reason = self.auto_recovery._determine_recovery_strategy(test, 60.0)
            
            self.assertEqual(action, 'continue')
            self.assertIn('1.5%', reason)
    
    def test_determine_recovery_strategy_repress(self):
        """Test que verifica estrategia de represurizar"""
        test = Test(
            id="test_002",
            operator="Test Operator",
            test_type="1h",
            branch="B",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Simular presión con caída media
        with patch.object(self.auto_recovery, '_simulate_current_pressure', return_value=40.0):
            self.data_manager.should_continue_after_blackout.return_value = ('repress', 'Caída 15%')
            
            action, reason = self.auto_recovery._determine_recovery_strategy(test, 300.0)
            
            self.assertEqual(action, 'repress')
            self.assertIn('15%', reason)
    
    def test_determine_recovery_strategy_abort(self):
        """Test que verifica estrategia de abortar"""
        test = Test(
            id="test_003",
            operator="Test Operator",
            test_type="1000h",
            branch="C",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Simular presión con caída grande
        with patch.object(self.auto_recovery, '_simulate_current_pressure', return_value=30.0):
            self.data_manager.should_continue_after_blackout.return_value = ('abort', 'Caída > 20%')
            
            action, reason = self.auto_recovery._determine_recovery_strategy(test, 3600.0)
            
            self.assertEqual(action, 'abort')
            self.assertIn('20%', reason)
    
    def test_simulate_current_pressure(self):
        """Test que verifica simulación de presión actual"""
        setpoint = 47.5
        blackout_duration = 3600  # 1 hora
        
        pressure = self.auto_recovery._simulate_current_pressure(setpoint, blackout_duration)
        
        # La presión debe ser menor que el setpoint debido a la fuga
        self.assertLess(pressure, setpoint)
        self.assertGreater(pressure, 0)
    
    def test_continue_test(self):
        """Test que verifica continuación de test"""
        test = Test(
            id="test_004",
            operator="Test Operator",
            test_type="6min",
            branch="A",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Mock storage manager
        self.storage_manager.save_test.return_value = (True, True)
        
        success = self.auto_recovery._continue_test(test, "Test reason")
        
        self.assertTrue(success)
        self.assertEqual(test.status, 'test_running')
        self.storage_manager.save_test.assert_called_once()
    
    def test_repressurize_test(self):
        """Test que verifica represurización de test"""
        test = Test(
            id="test_005",
            operator="Test Operator",
            test_type="1h",
            branch="B",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Mock storage manager
        self.storage_manager.save_test.return_value = (True, True)
        
        with patch('time.sleep'):  # Mock sleep para evitar esperas reales
            success = self.auto_recovery._repressurize_test(test, "Test reason")
        
        self.assertTrue(success)
        self.assertEqual(test.status, 'test_running')
        self.assertEqual(test.repress_count, 1)
        self.assertEqual(self.storage_manager.save_test.call_count, 2)
    
    def test_abort_test(self):
        """Test que verifica aborto de test"""
        test = Test(
            id="test_006",
            operator="Test Operator",
            test_type="1000h",
            branch="C",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        # Mock storage manager
        self.storage_manager.save_test.return_value = (True, True)
        
        success = self.auto_recovery._abort_test(test, "Test reason")
        
        self.assertTrue(success)
        self.assertEqual(test.status, 'aborted')
        self.assertIsNotNone(test.end_time)
        self.assertIsNotNone(test.duration_seconds)
        self.storage_manager.save_test.assert_called_once()
    
    def test_log_recovery_event(self):
        """Test que verifica logging de eventos de recovery"""
        test_id = "test_007"
        action = "continue"
        reason = "Test reason"
        blackout_duration = 120.0
        
        self.auto_recovery._log_recovery_event(test_id, action, reason, blackout_duration)
        
        self.storage_manager.save_event.assert_called_once()
        call_args = self.storage_manager.save_event.call_args
        self.assertEqual(call_args[0][0], test_id)
        self.assertEqual(call_args[0][1], f"blackout_recovery_{action}")
        self.assertIn(action, call_args[0][2])
        self.assertIn(str(blackout_duration), call_args[0][2])
    
    def test_handle_blackout_recovery_auto_success(self):
        """Test que verifica recovery automático exitoso"""
        test = Test(
            id="test_008",
            operator="Test Operator",
            test_type="6min",
            branch="A",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        blackout_info = {
            'interrupted_test': test,
            'blackout_duration': 60.0,
            'reason': 'Test blackout'
        }
        
        # Mock methods
        with patch.object(self.auto_recovery, '_determine_recovery_strategy', return_value=('continue', 'Test reason')):
            with patch.object(self.auto_recovery, '_execute_recovery', return_value=True):
                success = self.auto_recovery.handle_blackout_recovery_auto(blackout_info)
        
        self.assertTrue(success)
    
    def test_handle_blackout_recovery_auto_failure(self):
        """Test que verifica recovery automático fallido"""
        test = Test(
            id="test_009",
            operator="Test Operator",
            test_type="6min",
            branch="A",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now()
        )
        
        blackout_info = {
            'interrupted_test': test,
            'blackout_duration': 60.0,
            'reason': 'Test blackout'
        }
        
        # Mock methods
        with patch.object(self.auto_recovery, '_determine_recovery_strategy', return_value=('abort', 'Test reason')):
            with patch.object(self.auto_recovery, '_execute_recovery', return_value=False):
                success = self.auto_recovery.handle_blackout_recovery_auto(blackout_info)
        
        self.assertFalse(success)
    
    def test_get_recovery_status(self):
        """Test que verifica obtención de estado de recovery"""
        test_id = "test_010"
        test = Test(
            id=test_id,
            operator="Test Operator",
            test_type="6min",
            branch="A",
            pn_bar=50.0,
            pe_bar=47.5,
            start_time=datetime.now(),
            status='running',
            repress_count=2,
            blackout_events=1
        )
        
        self.storage_manager.get_test.return_value = test
        
        status = self.auto_recovery.get_recovery_status(test_id)
        
        self.assertEqual(status['test_id'], test_id)
        self.assertEqual(status['status'], 'running')
        self.assertEqual(status['repress_count'], 2)
        self.assertEqual(status['blackout_events'], 1)
        self.assertTrue(status['is_running'])
        self.assertFalse(status['is_completed'])


if __name__ == '__main__':
    unittest.main()


