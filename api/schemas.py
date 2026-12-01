from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from core.constants import SLOTS_PER_DAY


class JobIn(BaseModel):
    name: str = Field(min_length=1)
    power_kw: float = Field(gt=0, le=20)
    duration_slots: int = Field(ge=1, le=SLOTS_PER_DAY)
    release: int = Field(ge=0, lt=SLOTS_PER_DAY)
    deadline: int = Field(ge=1, le=SLOTS_PER_DAY)
    interruptible: bool = False


class Weights(BaseModel):
    cost_weight: float = Field(1.0, ge=0)
    peak_weight: float = Field(0.01, ge=0)
    delay_weight: float = Field(0.0001, ge=0)


class ProfileIn(BaseModel):
    """Optional explicit profile. If omitted, a synthetic one is generated."""
    solar_kw: Optional[List[float]] = None
    price_per_kwh: Optional[List[float]] = None
    essential_kw: Optional[List[float]] = None
    cloud_noise: float = Field(0.0, ge=0, le=1)
    seed: int = 0

    @field_validator("solar_kw", "price_per_kwh", "essential_kw")
    @classmethod
    def _len48(cls, v):
        if v is not None and len(v) != SLOTS_PER_DAY:
            raise ValueError(f"must have {SLOTS_PER_DAY} values")
        return v


class ScheduleRequest(BaseModel):
    jobs: List[JobIn]
    policy: str = "cost_aware"
    grid_limit_kw: float = Field(6.0, gt=0)
    safety_margin_kw: float = Field(0.0, ge=0)
    weights: Weights = Weights()
    profile: ProfileIn = ProfileIn()


class SimulateRequest(ScheduleRequest):
    drop: float = Field(0.4, ge=0, le=1)       # systematic solar shortfall vs forecast
    noise_std: float = Field(0.05, ge=0, le=1)
    meter_seed: int = 1
    replan_step: int = Field(4, ge=1, le=SLOTS_PER_DAY)


class Reading(BaseModel):
    slot: int = Field(ge=0, lt=SLOTS_PER_DAY)
    solar_kw: float = Field(ge=0)
    usage_kw: float = Field(ge=0)


class ReadingsIn(BaseModel):
    readings: List[Reading]


class ReplanRequest(ScheduleRequest):
    """Replan the unstarted jobs of an existing schedule using metered solar so far."""
    current_schedule: Dict[str, int]
    now_slot: int = Field(ge=1, lt=SLOTS_PER_DAY)
    actual_solar_kw: List[float]

    @field_validator("actual_solar_kw")
    @classmethod
    def _len48(cls, v):
        if len(v) != SLOTS_PER_DAY:
            raise ValueError(f"must have {SLOTS_PER_DAY} values")
        return v


class Credentials(BaseModel):
    """Sign-up / log-in form."""
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=6, max_length=128)


class PasswordChange(BaseModel):
    """A user changing their own password."""
    old_password: str
    new_password: str = Field(min_length=6, max_length=128)


class PasswordReset(BaseModel):
    """An admin setting a new password for a user."""
    password: str = Field(min_length=6, max_length=128)


class RoleIn(BaseModel):
    role: Literal["admin", "customer"]


class ForecastRequest(BaseModel):
    days: int = Field(60, ge=10, le=365)
    seed: int = 0
