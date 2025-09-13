import React, { useState, useEffect, useRef } from 'react';
import './App.css';
import axios from 'axios';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;
const WS_URL = BACKEND_URL.replace('https://', 'wss://').replace('http://', 'ws://');

console.log('Backend URL:', BACKEND_URL);
console.log('WebSocket URL:', WS_URL);

// Components
const StatusIndicator = ({ status, label }) => {
  const getColor = () => {
    switch (status) {
      case 'healthy': return 'bg-green-500';
      case 'stuck': return 'bg-red-500';
      case 'anomaly': return 'bg-orange-500';
      case 'no_read': return 'bg-gray-500';
      case 'stale': return 'bg-yellow-500';
      default: return 'bg-gray-400';
    }
  };

  return (
    <div className="flex items-center space-x-2">
      <div className={`w-3 h-3 rounded-full ${getColor()}`}></div>
      <span className="text-sm font-medium">{label}</span>
    </div>
  );
};

const MetricCard = ({ title, value, unit, confidence, status }) => (
  <div className="bg-white rounded-lg shadow-md p-6 border-l-4 border-blue-500">
    <div className="flex justify-between items-start mb-2">
      <h3 className="text-lg font-semibold text-gray-700">{title}</h3>
      {status && <StatusIndicator status={status} label={status} />}
    </div>
    <div className="flex items-end space-x-2">
      <span className="text-3xl font-bold text-gray-900">
        {value !== null && value !== undefined ? value : '--'}
      </span>
      <span className="text-lg text-gray-500">{unit}</span>
    </div>
    {confidence !== undefined && (
      <div className="mt-2">
        <div className="flex justify-between text-xs text-gray-600">
          <span>Confidence</span>
          <span>{(confidence * 100).toFixed(1)}%</span>
        </div>
        <div className="w-full bg-gray-200 rounded-full h-2 mt-1">
          <div 
            className="bg-blue-600 h-2 rounded-full transition-all duration-300"
            style={{ width: `${confidence * 100}%` }}
          ></div>
        </div>
      </div>
    )}
  </div>
);

const HistoryChart = ({ readings }) => {
  if (!readings || readings.length === 0) {
    return (
      <div className="bg-white rounded-lg shadow-md p-6">
        <h3 className="text-lg font-semibold text-gray-700 mb-4">Temperature History</h3>
        <div className="text-center text-gray-500">No data available</div>
      </div>
    );
  }

  const maxTemp = Math.max(...readings.map(r => r.fused_value || 0));
  const minTemp = Math.min(...readings.map(r => r.fused_value || 0));
  const range = maxTemp - minTemp || 1;

  return (
    <div className="bg-white rounded-lg shadow-md p-6">
      <h3 className="text-lg font-semibold text-gray-700 mb-4">Temperature History (Last 50 readings)</h3>
      <div className="relative h-40 bg-gray-50 rounded">
        <svg className="w-full h-full" viewBox="0 0 400 120">
          <defs>
            <linearGradient id="tempGradient" x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor="#3B82F6" stopOpacity="0.8"/>
              <stop offset="100%" stopColor="#3B82F6" stopOpacity="0.2"/>
            </linearGradient>
          </defs>
          
          {/* Grid lines */}
          {[0, 1, 2, 3, 4].map(i => (
            <line 
              key={i}
              x1="0" 
              y1={i * 30} 
              x2="400" 
              y2={i * 30}
              stroke="#E5E7EB" 
              strokeWidth="1"
              strokeDasharray="2,2"
            />
          ))}
          
          {/* Temperature line */}
          {readings.length > 1 && (
            <polyline
              fill="url(#tempGradient)"
              stroke="#3B82F6"
              strokeWidth="2"
              points={readings.slice(0, 50).map((reading, index) => {
                const x = (index / (readings.length - 1)) * 400;
                const y = 120 - ((reading.fused_value - minTemp) / range) * 100;
                return `${x},${y}`;
              }).join(' ')}
            />
          )}
          
          {/* Data points */}
          {readings.slice(0, 50).map((reading, index) => {
            const x = (index / (readings.length - 1)) * 400;
            const y = 120 - ((reading.fused_value - minTemp) / range) * 100;
            return (
              <circle
                key={index}
                cx={x}
                cy={y}
                r="2"
                fill="#1E40AF"
              />
            );
          })}
        </svg>
        
        {/* Y-axis labels */}
        <div className="absolute left-0 top-0 h-full flex flex-col justify-between text-xs text-gray-500 -ml-8">
          <span>{maxTemp.toFixed(1)}°C</span>
          <span>{((maxTemp + minTemp) / 2).toFixed(1)}°C</span>
          <span>{minTemp.toFixed(1)}°C</span>
        </div>
      </div>
    </div>
  );
};

const SensorDashboard = () => {
  const [currentData, setCurrentData] = useState({});
  const [readings, setReadings] = useState([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const wsRef = useRef(null);
  const pollingIntervalRef = useRef(null);

  // Initialize WebSocket connection
  useEffect(() => {
    const connectWebSocket = () => {
      console.log('Attempting WebSocket connection to:', `${WS_URL}/ws/sensor`);
      const ws = new WebSocket(`${WS_URL}/ws/sensor`);
      wsRef.current = ws;

      ws.onopen = () => {
        console.log('WebSocket connected successfully');
        setWsConnected(true);
      };

      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        console.log('WebSocket message received:', message.type);
        
        if (message.type === 'initial_data' || message.type === 'sensor_update') {
          setCurrentData(message.data);
          setLoading(false);
        }
      };

      ws.onclose = (event) => {
        console.log('WebSocket disconnected:', event.code, event.reason);
        setWsConnected(false);
        // Reconnect after 3 seconds
        setTimeout(connectWebSocket, 3000);
      };

      ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        setWsConnected(false);
        
        // Fallback to HTTP polling if WebSocket fails
        if (!wsConnected) {
          console.log('Falling back to HTTP polling');
          setTimeout(() => {
            fetchCurrentData();
          }, 1000);
        }
      };
    };

    const fetchCurrentData = async () => {
      try {
        const response = await axios.get(`${API}/sensor/current`);
        setCurrentData(response.data);
        setLoading(false);
        console.log('HTTP fallback data fetched');
      } catch (error) {
        console.error('Error fetching current data:', error);
      }
    };

    connectWebSocket();
    
    // Also try to fetch data immediately via HTTP as backup
    fetchCurrentData();

    // Fallback polling if WebSocket doesn't connect within 2 seconds
    const fallbackTimer = setTimeout(() => {
      if (!wsConnected) {
        console.log('WebSocket connection timeout, using HTTP fallback');
        fetchCurrentData();
        pollingIntervalRef.current = setInterval(fetchCurrentData, 2000);
      }
    }, 2000);

    return () => {
      clearTimeout(fallbackTimer);
      if (pollingIntervalRef.current) {
        clearInterval(pollingIntervalRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, []);

  // Fetch historical data
  useEffect(() => {
    const fetchReadings = async () => {
      try {
        const response = await axios.get(`${API}/sensor/readings?limit=50`);
        setReadings(response.data.readings.reverse()); // Reverse to show oldest first
      } catch (error) {
        console.error('Error fetching readings:', error);
      }
    };

    fetchReadings();
    const interval = setInterval(fetchReadings, 30000); // Update every 30 seconds
    return () => clearInterval(interval);
  }, []);

  const toggleFault = async () => {
    try {
      const response = await axios.post(`${API}/sensor/command`, { command: 'toggle_fault' });
      console.log('Fault toggled:', response.data);
    } catch (error) {
      console.error('Error toggling fault:', error);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-100 flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-500 mx-auto mb-4"></div>
          <p className="text-gray-600">Loading sensor data...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-100">
      {/* Header */}
      <div className="bg-white shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex justify-between items-center py-6">
            <div>
              <h1 className="text-3xl font-bold text-gray-900">Sensor Monitoring Dashboard</h1>
              <p className="text-gray-600">Real-time sensor health and temperature monitoring</p>
            </div>
            <div className="flex items-center space-x-4">
              <div className="flex items-center space-x-2">
                <div className={`w-3 h-3 rounded-full ${wsConnected ? 'bg-green-500' : 'bg-red-500'}`}></div>
                <span className="text-sm text-gray-600">
                  {wsConnected ? 'Connected' : 'Disconnected'}
                </span>
              </div>
              <button
                onClick={toggleFault}
                className={`px-4 py-2 rounded-md font-medium transition-colors ${
                  currentData.fault_mode 
                    ? 'bg-red-600 hover:bg-red-700 text-white'
                    : 'bg-blue-600 hover:bg-blue-700 text-white'
                }`}
              >
                {currentData.fault_mode ? 'Disable Fault' : 'Simulate Fault'}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto py-6 px-4 sm:px-6 lg:px-8">
        {/* Status Banner */}
        {currentData.fallback_engaged && (
          <div className="bg-yellow-50 border-l-4 border-yellow-400 p-4 mb-6">
            <div className="flex">
              <div className="flex-shrink-0">
                <svg className="h-5 w-5 text-yellow-400" viewBox="0 0 20 20" fill="currentColor">
                  <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
                </svg>
              </div>
              <div className="ml-3">
                <p className="text-sm text-yellow-700">
                  <strong>Fallback Mode Active:</strong> Local sensor issues detected. Using weather API data.
                </p>
              </div>
            </div>
          </div>
        )}

        {currentData.fault_mode && (
          <div className="bg-red-50 border-l-4 border-red-400 p-4 mb-6">
            <div className="flex">
              <div className="flex-shrink-0">
                <svg className="h-5 w-5 text-red-400" viewBox="0 0 20 20" fill="currentColor">
                  <path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clipRule="evenodd" />
                </svg>
              </div>
              <div className="ml-3">
                <p className="text-sm text-red-700">
                  <strong>Simulated Fault Active:</strong> {currentData.fault_type} fault is being simulated.
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Main Metrics */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-6">
          <MetricCard
            title="Local Sensor"
            value={currentData.local_value}
            unit="°C"
            confidence={currentData.local_confidence}
            status={currentData.local_status}
          />
          <MetricCard
            title="Weather API"
            value={currentData.api_value}
            unit="°C"
            confidence={currentData.api_confidence}
            status={currentData.api_confidence > 0 ? 'healthy' : 'unavailable'}
          />
          <MetricCard
            title="Fused Temperature"
            value={currentData.fused_value}
            unit="°C"
            status={currentData.primary_source === 'local' ? 'local' : 'api'}
          />
          <div className="bg-white rounded-lg shadow-md p-6 border-l-4 border-purple-500">
            <h3 className="text-lg font-semibold text-gray-700 mb-4">System Status</h3>
            <div className="space-y-2">
              <div className="flex justify-between">
                <span className="text-sm text-gray-600">Primary Source:</span>
                <span className="text-sm font-medium capitalize">{currentData.primary_source}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-sm text-gray-600">API Age:</span>
                <span className="text-sm font-medium">
                  {currentData.api_age_seconds !== null ? `${currentData.api_age_seconds}s` : 'N/A'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-sm text-gray-600">Fallback:</span>
                <span className={`text-sm font-medium ${currentData.fallback_engaged ? 'text-yellow-600' : 'text-green-600'}`}>
                  {currentData.fallback_engaged ? 'Active' : 'Inactive'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* History Chart */}
        <HistoryChart readings={readings} />

        {/* Real-time Data Table */}
        <div className="mt-6 bg-white rounded-lg shadow-md overflow-hidden">
          <div className="px-6 py-4 border-b border-gray-200">
            <h3 className="text-lg font-semibold text-gray-700">Recent Readings</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Time
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Local
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    API
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Fused
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {readings.slice(-10).reverse().map((reading, index) => (
                  <tr key={reading._id || index}>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                      {new Date(reading.timestamp).toLocaleTimeString()}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                      {reading.local_value !== null ? `${reading.local_value}°C` : '--'}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                      {reading.api_value !== null ? `${reading.api_value}°C` : '--'}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                      {reading.fused_value !== null ? `${reading.fused_value}°C` : '--'}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <StatusIndicator status={reading.local_status} label={reading.local_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};

function App() {
  return (
    <div className="App">
      <SensorDashboard />
    </div>
  );
}

export default App;