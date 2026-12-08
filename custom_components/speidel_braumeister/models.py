"""Pydantic v2 models for Speidel Braumeister API.

These models provide type-safe parsing and validation for all API responses.
Compatible with Home Assistant 2025.1+ which includes Pydantic v2.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


# =============================================================================
# ENUMS
# =============================================================================

class ConnectionStatus(str, Enum):
    """Device connection status."""
    ONLINE = "online"
    OFFLINE = "offline"
    INVALID_UUID = "invalid_uuid"


class BrewPhase(str, Enum):
    """Brewing phases (German terms from Braumeister)."""
    EINMAISCHEN = "Einmaischen"      # Mashing in
    RAST = "Rast"                     # Rest/mash rest
    KOCHEN = "Kochen"                 # Boiling
    ABMAISCHEN = "Abmaischen"         # Mash out
    LAEGERRUHE = "Lägerruhe"          # Resting
    HEFE = "Hefe"                     # Yeast
    IDLE = "idle"                     # Not brewing


class ProcessStatus(str, Enum):
    """Brewing process status."""
    RUNNING = "running"
    IDLE = "idle"
    FINISHED = "finished"
    ABORTED = "aborted"
    USER_ABORT = "user abort"
    PAUSED = "paused"
    UNKNOWN = "unknown"


class DeviceMode(str, Enum):
    """Device operating mode."""
    AUTOMATIK = "Automatik"           # Automatic mode
    MANUELL = "Manuell"               # Manual mode
    WARTET = "wartet"                 # Waiting
    IDLE = "idle"


class OnOffStatus(str, Enum):
    """On/Off status (German: Ein/Aus)."""
    ON = "Ein"
    OFF = "Aus"
    UNKNOWN = "unknown"
    
    @classmethod
    def from_value(cls, value: Any) -> "OnOffStatus":
        """Convert various representations to OnOffStatus."""
        if isinstance(value, bool):
            return cls.ON if value else cls.OFF
        if isinstance(value, (int, float)):
            return cls.ON if value else cls.OFF
        if isinstance(value, str):
            value_lower = value.lower()
            if value_lower in ("ein", "on", "true", "1"):
                return cls.ON
            if value_lower in ("aus", "off", "false", "0"):
                return cls.OFF
        return cls.UNKNOWN
    
    @property
    def is_on(self) -> bool:
        """Check if status is on."""
        return self == self.ON


# =============================================================================
# AUTH MODELS
# =============================================================================

class AuthResponse(BaseModel):
    """Authentication response from the API."""
    
    token: str = Field(..., description="JWT authentication token")
    user_id: str = Field(..., alias="userid", description="User ID")
    subscription_id: Optional[str] = Field(
        None, 
        alias="subscription_id",
        description="Subscription ID if user has one"
    )
    subscription_end: Optional[str] = Field(
        None,
        alias="subscription_end", 
        description="Subscription end date"
    )
    
    model_config = {
        "populate_by_name": True,
        "extra": "ignore",
    }
    
    @field_validator("user_id", mode="before")
    @classmethod
    def convert_userid_to_str(cls, v: Any) -> str:
        """Convert userid to string (API may return int)."""
        if isinstance(v, int):
            return str(v)
        if isinstance(v, str):
            return v
        return str(v) if v is not None else ""
    
    @property
    def has_subscription(self) -> bool:
        """Check if user has an active subscription."""
        return self.subscription_id is not None


# =============================================================================
# RECIPE MODELS
# =============================================================================

class RecipeSlot(BaseModel):
    """Recipe stored in a device slot (0-8)."""
    
    slot: int = Field(..., ge=0, le=4, description="Slot number")
    name: str = Field(..., description="Recipe name")
    style: Optional[str] = Field(None, description="Beer style")
    created_at: Optional[datetime] = Field(
        None,
        alias="created",
        description="Recipe creation date"
    )
    account_recipe_id: Optional[str] = Field(
        None,
        alias="recipeId",
        description="Account recipe ID if matched"
    )
    is_matched: bool = Field(
        default=False,
        alias="matched",
        description="Whether recipe matched account recipe"
    )
    
    model_config = {
        "populate_by_name": True,
        "extra": "ignore",
    }


# =============================================================================
# AGGREGATED DEVICE DATA
# =============================================================================


class DeviceDataResult(BaseModel):
    """Aggregated device data result.
    
    This is the main data structure returned by get_latest_data().
    Combines data from multiple sources into a single coherent model.
    """
    
    # Core metrics
    temperature: Optional[float] = None
    target_temperature: Optional[float] = None
    pump: OnOffStatus = OnOffStatus.UNKNOWN
    heating: OnOffStatus = OnOffStatus.UNKNOWN
    
    # Process info
    process_status: ProcessStatus = ProcessStatus.UNKNOWN
    current_phase: Optional[BrewPhase] = None
    remaining_time: Optional[int] = None
    remaining_seconds: Optional[int] = None
    brew_name: Optional[str] = None
    progress: Optional[float] = None
    
    # Device info
    device_type: Optional[str] = None
    device_name: Optional[str] = None
    device_mode: Optional[DeviceMode] = None
    current_step: Optional[str] = None
    current_stage: Optional[str] = None
    
    # Connection
    connection_status: ConnectionStatus = ConnectionStatus.OFFLINE
    uuid_valid: bool = True
    last_online: Optional[datetime] = None
    
    # Recipe info
    recipe: Optional[RecipeSlot] = None
    recipe_slot: Optional[int] = None
    recipe_matched: bool = False
    recipe_account_id: Optional[str] = None
    recipe_date: Optional[str] = None
    recipe_style: Optional[str] = None
    
    # Metadata
    payment_required: bool = False
    data_source: str = Field(
        default="unknown",
        description="Source of data (xhr, mqtt, cloud_api)"
    )
    
    model_config = {
        "populate_by_name": True,
        "extra": "ignore",
    }
    
    @field_validator("pump", "heating", mode="before")
    @classmethod
    def parse_on_off(cls, v: Any) -> OnOffStatus:
        """Parse various on/off representations."""
        return OnOffStatus.from_value(v)
    
    @property
    def is_online(self) -> bool:
        """Check if device is online."""
        return self.connection_status == ConnectionStatus.ONLINE
    
    @property
    def is_brewing(self) -> bool:
        """Check if actively brewing."""
        return self.process_status == ProcessStatus.RUNNING
    
    @property
    def remaining_time_formatted(self) -> str:
        """Format remaining time."""
        if self.remaining_time is None:
            return "--:--:--"
        hours, remainder = divmod(self.remaining_time, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    
    @property
    def progress_percent(self) -> int:
        """Get progress as integer percentage."""
        return int(self.progress or 0)
