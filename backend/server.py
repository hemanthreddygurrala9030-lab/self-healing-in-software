from fastapi import FastAPI, APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import json
import asyncio
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Dict, Any
import uuid
from datetime import datetime

from sensor_models import (
    SensorReading, SensorReadingCreate, SensorStatus, 
    SensorCommand, SystemConfig
)
from sensor_service import SensorService

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Initialize sensor service
sensor_service = SensorService(client, os.environ['DB_NAME'])

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_text(json.dumps(message))
            except:
                # Remove dead connections
                self.active_connections.remove(connection)

manager = ConnectionManager()

# Define Models for existing functionality
class StatusCheck(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class StatusCheckCreate(BaseModel):
    client_name: str

# Existing routes
@api_router.get("/")
async def root():
    return {"message": "Sensor Monitoring System API"}

@api_router.post("/status", response_model=StatusCheck)
async def create_status_check(input: StatusCheckCreate):
    status_dict = input.dict()
    status_obj = StatusCheck(**status_dict)
    _ = await db.status_checks.insert_one(status_obj.dict())
    return status_obj

@api_router.get("/status", response_model=List[StatusCheck])
async def get_status_checks():
    status_checks = await db.status_checks.find().to_list(1000)
    return [StatusCheck(**status_check) for status_check in status_checks]

# New sensor monitoring routes
@api_router.get("/sensor/current")
async def get_current_sensor_data():
    """Get current sensor reading data"""
    data = sensor_service.get_current_status()
    if not data:
        raise HTTPException(status_code=404, detail="No sensor data available")
    return data

@api_router.get("/sensor/readings")
async def get_sensor_readings(limit: int = 100):
    """Get recent sensor readings"""
    readings = await sensor_service.get_recent_readings(limit)
    return {"readings": readings, "count": len(readings)}

@api_router.post("/sensor/command")
async def execute_sensor_command(command: SensorCommand):
    """Execute sensor commands like toggle fault, get status, etc."""
    if command.command == "toggle_fault":
        result = sensor_service.toggle_fault()
        # Broadcast status change to WebSocket clients
        current_status = sensor_service.get_current_status()
        await manager.broadcast({
            "type": "fault_toggle",
            "data": result,
            "current_status": current_status
        })
        return result
    elif command.command == "get_status":
        return sensor_service.get_current_status()
    elif command.command == "start_monitoring":
        sensor_service.start_monitoring()
        return {"message": "Monitoring started", "status": "success"}
    elif command.command == "stop_monitoring":
        sensor_service.stop_monitoring()
        return {"message": "Monitoring stopped", "status": "success"}
    else:
        raise HTTPException(status_code=400, detail=f"Unknown command: {command.command}")

@api_router.get("/sensor/config")
async def get_system_config():
    """Get current system configuration"""
    return {
        "sample_interval": sensor_service.sample_interval,
        "api_poll_interval": sensor_service.api_poll_interval,
        "city": os.environ.get('CITY', 'Telangana,IN'),
        "api_key_configured": bool(os.environ.get('OPENWEATHERMAP_API_KEY'))
    }

@api_router.get("/sensor/health")
async def get_sensor_health():
    """Get detailed sensor health information"""
    current = sensor_service.get_current_status()
    recent_readings = await sensor_service.get_recent_readings(10)
    
    return {
        "current": current,
        "recent_count": len(recent_readings),
        "monitoring_active": sensor_service.running,
        "health_summary": {
            "local_healthy": current.get('local_status') == 'healthy' if current else False,
            "api_available": current.get('api_confidence', 0) > 0 if current else False,
            "fallback_active": current.get('fallback_engaged', False) if current else False
        }
    }

# WebSocket endpoint for real-time updates
@app.websocket("/ws/sensor")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        # Send initial data
        current_data = sensor_service.get_current_status()
        await websocket.send_text(json.dumps({
            "type": "initial_data",
            "data": current_data
        }))
        
        # Keep connection alive and send periodic updates
        while True:
            await asyncio.sleep(2)  # Send updates every 2 seconds
            current_data = sensor_service.get_current_status()
            await websocket.send_text(json.dumps({
                "type": "sensor_update",
                "data": current_data,
                "timestamp": datetime.utcnow().isoformat()
            }))
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logging.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)

# Background task to start sensor monitoring
@app.on_event("startup")
async def startup_event():
    """Start sensor monitoring when the application starts"""
    sensor_service.start_monitoring()
    logging.info("Sensor monitoring started automatically")

@app.on_event("shutdown")
async def shutdown_event():
    """Clean shutdown of sensor monitoring and database"""
    sensor_service.stop_monitoring()
    client.close()
    logging.info("Application shutdown complete")

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)