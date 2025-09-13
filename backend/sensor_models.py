from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import uuid

class SensorReading(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    local_value: Optional[float] = None
    api_value: Optional[float] = None
    fused_value: Optional[float] = None
    local_confidence: float = 0.0
    api_confidence: float = 0.0
    local_status: str = "unknown"
    primary_source: str = "unknown"
    fallback_engaged: bool = False
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class SensorReadingCreate(BaseModel):
    local_value: Optional[float] = None
    api_value: Optional[float] = None
    fused_value: Optional[float] = None
    local_confidence: float = 0.0
    api_confidence: float = 0.0
    local_status: str = "unknown"
    primary_source: str = "unknown"
    fallback_engaged: bool = False

class SensorStatus(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    is_healthy: bool = True
    fault_mode: bool = False
    fault_type: Optional[str] = None
    last_reading_time: Optional[datetime] = None
    total_readings: int = 0
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class SensorCommand(BaseModel):
    command: str  # "toggle_fault", "get_status", "reset"
    
class SystemConfig(BaseModel):
    sample_interval: float = 2.0
    api_poll_interval: float = 60.0
    city: str = "Telangana,IN"
    anomaly_threshold: float = 8.0
    stuck_threshold: int = 5