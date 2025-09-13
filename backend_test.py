#!/usr/bin/env python3
"""
Comprehensive Backend API Testing for Sensor Monitoring System
Tests all critical endpoints and functionality
"""

import requests
import sys
import time
import json
from datetime import datetime

class SensorAPITester:
    def __init__(self, base_url="https://sensorhealer.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.tests_run = 0
        self.tests_passed = 0
        self.failed_tests = []

    def log_test(self, name, success, details=""):
        """Log test results"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name} - PASSED")
        else:
            self.failed_tests.append(f"{name}: {details}")
            print(f"❌ {name} - FAILED: {details}")
        
        if details:
            print(f"   Details: {details}")

    def test_api_root(self):
        """Test API root endpoint"""
        try:
            response = requests.get(f"{self.api_url}/", timeout=10)
            success = response.status_code == 200
            data = response.json() if success else {}
            
            self.log_test(
                "API Root Endpoint", 
                success,
                f"Status: {response.status_code}, Response: {data}"
            )
            return success
        except Exception as e:
            self.log_test("API Root Endpoint", False, f"Exception: {str(e)}")
            return False

    def test_sensor_current(self):
        """Test current sensor data endpoint"""
        try:
            response = requests.get(f"{self.api_url}/sensor/current", timeout=10)
            success = response.status_code == 200
            
            if success:
                data = response.json()
                required_fields = ['local_value', 'api_value', 'fused_value', 'local_confidence', 
                                 'api_confidence', 'local_status', 'primary_source', 'fallback_engaged']
                
                missing_fields = [field for field in required_fields if field not in data]
                if missing_fields:
                    success = False
                    details = f"Missing fields: {missing_fields}"
                else:
                    details = f"All required fields present. Local: {data.get('local_value')}°C, API: {data.get('api_value')}°C, Fused: {data.get('fused_value')}°C"
            else:
                details = f"Status: {response.status_code}, Response: {response.text[:200]}"
            
            self.log_test("Current Sensor Data", success, details)
            return success, response.json() if success else {}
        except Exception as e:
            self.log_test("Current Sensor Data", False, f"Exception: {str(e)}")
            return False, {}

    def test_sensor_readings(self):
        """Test sensor readings history endpoint"""
        try:
            response = requests.get(f"{self.api_url}/sensor/readings?limit=10", timeout=10)
            success = response.status_code == 200
            
            if success:
                data = response.json()
                if 'readings' in data and 'count' in data:
                    readings_count = len(data['readings'])
                    details = f"Retrieved {readings_count} readings, Count field: {data['count']}"
                else:
                    success = False
                    details = "Missing 'readings' or 'count' field in response"
            else:
                details = f"Status: {response.status_code}, Response: {response.text[:200]}"
            
            self.log_test("Sensor Readings History", success, details)
            return success
        except Exception as e:
            self.log_test("Sensor Readings History", False, f"Exception: {str(e)}")
            return False

    def test_sensor_health(self):
        """Test sensor health endpoint"""
        try:
            response = requests.get(f"{self.api_url}/sensor/health", timeout=10)
            success = response.status_code == 200
            
            if success:
                data = response.json()
                required_fields = ['current', 'recent_count', 'monitoring_active', 'health_summary']
                missing_fields = [field for field in required_fields if field not in data]
                
                if missing_fields:
                    success = False
                    details = f"Missing fields: {missing_fields}"
                else:
                    health_summary = data.get('health_summary', {})
                    details = f"Monitoring: {data.get('monitoring_active')}, Recent count: {data.get('recent_count')}, Health: {health_summary}"
            else:
                details = f"Status: {response.status_code}, Response: {response.text[:200]}"
            
            self.log_test("Sensor Health Status", success, details)
            return success
        except Exception as e:
            self.log_test("Sensor Health Status", False, f"Exception: {str(e)}")
            return False

    def test_sensor_config(self):
        """Test sensor configuration endpoint"""
        try:
            response = requests.get(f"{self.api_url}/sensor/config", timeout=10)
            success = response.status_code == 200
            
            if success:
                data = response.json()
                required_fields = ['sample_interval', 'api_poll_interval', 'city', 'api_key_configured']
                missing_fields = [field for field in required_fields if field not in data]
                
                if missing_fields:
                    success = False
                    details = f"Missing fields: {missing_fields}"
                else:
                    details = f"Sample interval: {data.get('sample_interval')}s, API interval: {data.get('api_poll_interval')}s, City: {data.get('city')}, API key: {data.get('api_key_configured')}"
            else:
                details = f"Status: {response.status_code}, Response: {response.text[:200]}"
            
            self.log_test("Sensor Configuration", success, details)
            return success
        except Exception as e:
            self.log_test("Sensor Configuration", False, f"Exception: {str(e)}")
            return False

    def test_fault_toggle(self):
        """Test fault simulation toggle"""
        try:
            # First get current status
            current_response = requests.get(f"{self.api_url}/sensor/current", timeout=10)
            if current_response.status_code != 200:
                self.log_test("Fault Toggle (Pre-check)", False, "Could not get current status")
                return False
            
            initial_data = current_response.json()
            initial_fault_mode = initial_data.get('fault_mode', False)
            
            # Toggle fault
            toggle_response = requests.post(
                f"{self.api_url}/sensor/command", 
                json={"command": "toggle_fault"},
                timeout=10
            )
            
            success = toggle_response.status_code == 200
            
            if success:
                toggle_data = toggle_response.json()
                expected_fault_mode = not initial_fault_mode
                
                if 'fault_mode' in toggle_data:
                    actual_fault_mode = toggle_data['fault_mode']
                    if actual_fault_mode == expected_fault_mode:
                        details = f"Fault toggled successfully: {initial_fault_mode} -> {actual_fault_mode}"
                        if actual_fault_mode:
                            details += f", Fault type: {toggle_data.get('fault_type', 'unknown')}"
                    else:
                        success = False
                        details = f"Fault mode not toggled correctly: expected {expected_fault_mode}, got {actual_fault_mode}"
                else:
                    success = False
                    details = "Response missing 'fault_mode' field"
            else:
                details = f"Status: {toggle_response.status_code}, Response: {toggle_response.text[:200]}"
            
            self.log_test("Fault Toggle Command", success, details)
            
            # Wait a moment and check if the change persisted
            time.sleep(2)
            verify_response = requests.get(f"{self.api_url}/sensor/current", timeout=10)
            if verify_response.status_code == 200:
                verify_data = verify_response.json()
                current_fault_mode = verify_data.get('fault_mode', False)
                expected_fault_mode = not initial_fault_mode
                
                verify_success = current_fault_mode == expected_fault_mode
                verify_details = f"Fault mode persisted: {current_fault_mode} (expected: {expected_fault_mode})"
                if current_fault_mode:
                    verify_details += f", Fault type: {verify_data.get('fault_type', 'unknown')}"
                
                self.log_test("Fault Toggle Persistence", verify_success, verify_details)
                return success and verify_success
            else:
                self.log_test("Fault Toggle Persistence", False, "Could not verify persistence")
                return success
                
        except Exception as e:
            self.log_test("Fault Toggle Command", False, f"Exception: {str(e)}")
            return False

    def test_data_flow_integration(self):
        """Test that data flows correctly through the system"""
        try:
            print("\n🔄 Testing data flow integration...")
            
            # Get initial reading
            initial_response = requests.get(f"{self.api_url}/sensor/current", timeout=10)
            if initial_response.status_code != 200:
                self.log_test("Data Flow Integration", False, "Could not get initial data")
                return False
            
            initial_data = initial_response.json()
            initial_fused = initial_data.get('fused_value')
            
            # Wait for a few seconds to allow new readings
            print("   Waiting 5 seconds for new sensor readings...")
            time.sleep(5)
            
            # Get new reading
            new_response = requests.get(f"{self.api_url}/sensor/current", timeout=10)
            if new_response.status_code != 200:
                self.log_test("Data Flow Integration", False, "Could not get updated data")
                return False
            
            new_data = new_response.json()
            new_fused = new_data.get('fused_value')
            
            # Check if data is updating (values might be same but should have valid readings)
            has_local = new_data.get('local_value') is not None
            has_api = new_data.get('api_value') is not None
            has_fused = new_data.get('fused_value') is not None
            
            success = has_fused and (has_local or has_api)
            details = f"Local: {new_data.get('local_value')}, API: {new_data.get('api_value')}, Fused: {new_fused}, Status: {new_data.get('local_status')}"
            
            self.log_test("Data Flow Integration", success, details)
            return success
            
        except Exception as e:
            self.log_test("Data Flow Integration", False, f"Exception: {str(e)}")
            return False

    def run_all_tests(self):
        """Run all backend tests"""
        print("🚀 Starting Comprehensive Backend API Testing")
        print(f"Testing against: {self.base_url}")
        print("=" * 60)
        
        # Basic connectivity tests
        print("\n📡 Testing Basic Connectivity...")
        self.test_api_root()
        
        # Core sensor functionality tests
        print("\n🌡️  Testing Core Sensor Functionality...")
        current_success, current_data = self.test_sensor_current()
        self.test_sensor_readings()
        self.test_sensor_health()
        self.test_sensor_config()
        
        # Advanced functionality tests
        print("\n⚙️  Testing Advanced Functionality...")
        self.test_fault_toggle()
        self.test_data_flow_integration()
        
        # Summary
        print("\n" + "=" * 60)
        print("📊 TEST SUMMARY")
        print("=" * 60)
        print(f"Total Tests: {self.tests_run}")
        print(f"Passed: {self.tests_passed}")
        print(f"Failed: {len(self.failed_tests)}")
        print(f"Success Rate: {(self.tests_passed/self.tests_run)*100:.1f}%")
        
        if self.failed_tests:
            print("\n❌ FAILED TESTS:")
            for i, failure in enumerate(self.failed_tests, 1):
                print(f"   {i}. {failure}")
        
        print("\n" + "=" * 60)
        
        return len(self.failed_tests) == 0

def main():
    """Main test execution"""
    tester = SensorAPITester()
    success = tester.run_all_tests()
    
    if success:
        print("🎉 All backend tests passed!")
        return 0
    else:
        print("💥 Some backend tests failed!")
        return 1

if __name__ == "__main__":
    sys.exit(main())