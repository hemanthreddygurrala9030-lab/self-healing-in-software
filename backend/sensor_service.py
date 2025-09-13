import time
import threading
import requests
import json
import random
import statistics
import os
from collections import deque
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict, Any
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio
import logging

logger = logging.getLogger(__name__)

class SensorSimulator:
    def __init__(self, base_temp=25.0):
        self.base = base_temp
        self.noise_sigma = 0.4
        self.lock = threading.Lock()
        self.fault_mode = False
        self.fault_type = None   # 'stuck', 'nan', 'outlier'
        self.stuck_value = None

    def toggle_fault(self):
        with self.lock:
            self.fault_mode = not self.fault_mode
            if self.fault_mode:
                self.fault_type = random.choice(["stuck", "nan", "outlier"])
                if self.fault_type == "stuck":
                    self.stuck_value = round(self.base + random.gauss(0, self.noise_sigma), 2)
                logger.info(f"SIMULATED FAULT ON: {self.fault_type}")
            else:
                self.fault_type = None
                self.stuck_value = None
                logger.info("SIMULATED FAULT OFF (sensor healthy)")
            return self.fault_mode, self.fault_type

    def read(self):
        with self.lock:
            if not self.fault_mode:
                # healthy reading
                return round(self.base + random.gauss(0, self.noise_sigma), 2)
            else:
                # fault behaviours
                if self.fault_type == "stuck":
                    return self.stuck_value
                elif self.fault_type == "nan":
                    return None
                elif self.fault_type == "outlier":
                    # large outlier occasionally
                    return round(self.base + random.choice([-30, 30]) + random.gauss(0, 2.0), 2)
                else:
                    return None

class WeatherAPI:
    def __init__(self, api_key=None, city=None):
        self.key = api_key
        self.city = city
        self.cache = None
        self.cache_ts = 0

    def fetch(self, force=False, api_poll_interval=60.0):
        now = time.time()
        if (not force) and self.cache is not None and (now - self.cache_ts) < api_poll_interval:
            return self.cache, self.cache_ts, True

        if not self.key:
            return None, None, False

        try:
            params = {"appid": self.key, "units": "metric", "q": self.city}
            url = "https://api.openweathermap.org/data/2.5/weather"

            resp = requests.get(url, params=params, timeout=8.0)
            resp.raise_for_status()
            j = resp.json()
            temp = j["main"]["temp"]
            self.cache = temp
            self.cache_ts = now
            return temp, self.cache_ts, True
        except Exception as e:
            logger.error(f"Weather API error: {e}")
            # keep cache if available
            if self.cache is not None:
                return self.cache, (self.cache_ts if self.cache_ts else None), False
            else:
                return None, None, False

class Healer:
    def __init__(self, local_window=10):
        self.local_history = deque(maxlen=local_window)
        self.last_local_ts = 0
        self.last_local_value = None
        self.last_output = None
        self.fallback_engaged = False

    def push_local(self, val):
        ts = time.time()
        self.last_local_ts = ts
        self.last_local_value = val
        self.local_history.append((val, ts))

    def compute_local_health_and_conf(self, anomaly_threshold=8.0, stuck_threshold=5, no_read_timeout=5.0):
        if not self.local_history:
            return False, 0.0, "no_data"

        last_val, last_ts = self.local_history[-1]
        age = time.time() - last_ts

        if last_val is None:
            return False, 0.0, "no_read"

        vals = [v for v, t in self.local_history if v is not None]
        if not vals:
            return False, 0.0, "no_valid_values"

        med = statistics.median(vals)
        
        # check stuck: last N identical-ish values
        stuck_count = 0
        eps = 0.05
        for v in reversed(vals):
            if abs(v - vals[-1]) <= eps:
                stuck_count += 1
            else:
                break

        if stuck_count >= stuck_threshold:
            return False, 0.0, "stuck"

        if abs(last_val - med) > anomaly_threshold:
            return False, 0.0, "anomaly"

        if age > no_read_timeout * 2:
            return False, 0.0, "stale"

        # Confidence calculation
        if len(vals) >= 2:
            std = statistics.pstdev(vals)
        else:
            std = 0.0
        penalty = min(0.7, std / 5.0)
        conf = max(0.0, 1.0 - penalty)

        return True, conf, "healthy"

    def compute_api_conf(self, api_ok, api_ts):
        if not api_ok or api_ts is None:
            return 0.0
        age = time.time() - api_ts
        if age <= 60:
            return 1.0
        elif age <= 300:
            return 0.9
        elif age <= 900:
            return 0.6
        elif age <= 1800:
            return 0.3
        else:
            return 0.1

    def fuse(self, local_val, local_conf, api_val, api_conf):
        if (local_conf + api_conf) <= 0.0:
            return self.last_output, "stale"

        weighted = 0.0
        denom = 0.0
        if local_conf > 0 and local_val is not None:
            weighted += local_conf * local_val
            denom += local_conf
        if api_conf > 0 and api_val is not None:
            weighted += api_conf * api_val
            denom += api_conf
        if denom == 0:
            return self.last_output, "no_valid_source"

        out = round(weighted / denom, 2)
        self.last_output = out
        primary = "local" if local_conf >= api_conf else "api"
        return out, primary

class SensorService:
    def __init__(self, db_client: AsyncIOMotorClient, db_name: str):
        self.db = db_client[db_name]
        self.sensor = SensorSimulator(base_temp=26.0)
        
        # Get config from environment
        api_key = os.environ.get('OPENWEATHERMAP_API_KEY')
        city = os.environ.get('CITY', 'Telangana,IN')
        
        self.weather = WeatherAPI(api_key=api_key, city=city)
        self.healer = Healer()
        self.running = False
        self.loop_thread = None
        self.current_data = {}
        self.last_api_fetch_ts = 0
        
        # Configuration
        self.sample_interval = float(os.environ.get('SAMPLE_INTERVAL', 2.0))
        self.api_poll_interval = float(os.environ.get('API_POLL_INTERVAL', 60.0))

    def store_reading_sync(self, reading_data: Dict[str, Any]):
        """Store sensor reading in MongoDB (synchronous version for background thread)"""
        try:
            import pymongo
            # Use synchronous pymongo client for background thread
            sync_client = pymongo.MongoClient(os.environ['MONGO_URL'])
            sync_db = sync_client[os.environ['DB_NAME']]
            
            reading_data['timestamp'] = datetime.now(timezone.utc)
            sync_db.sensor_readings.insert_one(reading_data)
            sync_client.close()
        except Exception as e:
            logger.error(f"Error storing reading: {e}")

    def start_monitoring(self):
        """Start the sensor monitoring loop in a separate thread"""
        if not self.running:
            self.running = True
            self.loop_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
            self.loop_thread.start()
            logger.info("Sensor monitoring started")

    def stop_monitoring(self):
        """Stop the sensor monitoring loop"""
        self.running = False
        if self.loop_thread:
            self.loop_thread.join(timeout=5.0)
        logger.info("Sensor monitoring stopped")

    def _monitoring_loop(self):
        """Main monitoring loop that runs in a separate thread"""
        while self.running:
            try:
                self._process_sensor_cycle()
                time.sleep(self.sample_interval)
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                time.sleep(1.0)  # Brief pause before retrying

    def _process_sensor_cycle(self):
        """Process one cycle of sensor reading and data fusion"""
        try:
            # 1) Read local sensor
            local_val = self.sensor.read()
            self.healer.push_local(local_val)

            # 2) Fetch weather API if needed
            api_temp = None
            api_ok = False
            api_ts = None
            
            if (time.time() - self.last_api_fetch_ts) >= self.api_poll_interval:
                api_temp, api_ts, api_ok = self.weather.fetch(force=True, api_poll_interval=self.api_poll_interval)
                self.last_api_fetch_ts = time.time()
            else:
                # use cached data
                if self.weather.cache is not None and self.weather.cache_ts:
                    api_temp = self.weather.cache
                    api_ts = self.weather.cache_ts
                    api_ok = True

            # 3) Compute health & confidence
            local_ok, conf_local, local_status = self.healer.compute_local_health_and_conf()
            conf_api = self.healer.compute_api_conf(api_ok, api_ts)

            # 4) Fusion and selection
            fused_temp, primary_source = self.healer.fuse(local_val, conf_local, api_temp, conf_api)

            # 5) Determine fallback status
            conf_local_min_switch = 0.4
            conf_api_min = 0.6
            fallback = False
            if conf_local < conf_local_min_switch and conf_api >= conf_api_min:
                fallback = True

            # Check for transitions
            if fallback and not self.healer.fallback_engaged:
                logger.info("FALLBACK ENGAGED (using API)")
                self.healer.fallback_engaged = True
            if not fallback and self.healer.fallback_engaged:
                logger.info("LOCAL SENSOR RECOVERED (resuming local as primary)")
                self.healer.fallback_engaged = False

            # 6) Update current data for API access
            self.current_data = {
                'local_value': local_val,
                'api_value': api_temp,
                'fused_value': fused_temp,
                'local_confidence': conf_local,
                'api_confidence': conf_api,
                'local_status': local_status,
                'primary_source': primary_source,
                'fallback_engaged': fallback,
                'api_age_seconds': int(time.time() - api_ts) if api_ts else None,
                'fault_mode': self.sensor.fault_mode,
                'fault_type': self.sensor.fault_type
            }

            # 7) Store in database
            self.store_reading_sync(self.current_data.copy())

        except Exception as e:
            logger.error(f"Error in sensor cycle: {e}")

    def toggle_fault(self):
        """Toggle sensor fault mode"""
        fault_mode, fault_type = self.sensor.toggle_fault()
        return {
            'fault_mode': fault_mode,
            'fault_type': fault_type,
            'message': f"Fault {'ON' if fault_mode else 'OFF'}" + (f" ({fault_type})" if fault_type else "")
        }

    def get_current_status(self):
        """Get current sensor status"""
        return self.current_data.copy() if self.current_data else {}

    async def get_recent_readings(self, limit: int = 100):
        """Get recent sensor readings from database"""
        try:
            cursor = self.db.sensor_readings.find().sort("timestamp", -1).limit(limit)
            readings = await cursor.to_list(length=limit)
            
            # Convert ObjectId to string for JSON serialization
            for reading in readings:
                if '_id' in reading:
                    reading['_id'] = str(reading['_id'])
                if 'timestamp' in reading:
                    reading['timestamp'] = reading['timestamp'].isoformat()
            
            return readings
        except Exception as e:
            logger.error(f"Error fetching readings: {e}")
            return []