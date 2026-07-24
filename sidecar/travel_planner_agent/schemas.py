from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator


PreferenceTag = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
]

TimeOfDay = Annotated[
    str,
    StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$"),
]


class PlanRequest(BaseModel):
    departure_city: str = Field(min_length=1, max_length=50)
    destination_city: str = Field(min_length=1, max_length=50)
    departure_date: date
    return_date: date
    outbound_departure_time_start: TimeOfDay
    outbound_departure_time_end: TimeOfDay
    return_departure_time_start: TimeOfDay
    return_departure_time_end: TimeOfDay
    budget_min: int = Field(ge=0)
    budget_max: int = Field(ge=0)
    preference_tags: list[PreferenceTag] = Field(default_factory=list, max_length=10)
    freeform_requirements: str = Field(default="", max_length=1000)

    @field_validator("departure_city", "destination_city")
    @classmethod
    def city_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("city must not be blank")
        return stripped

    @model_validator(mode="after")
    def validate_ranges(self) -> "PlanRequest":
        if self.return_date < self.departure_date:
            raise ValueError("return_date must be on or after departure_date")
        if (self.return_date - self.departure_date).days + 1 > 30:
            raise ValueError("trip duration must not exceed 30 days")
        if self.budget_max < self.budget_min:
            raise ValueError("budget_max must be greater than or equal to budget_min")
        if self.outbound_departure_time_start >= self.outbound_departure_time_end:
            raise ValueError("outbound departure time start must be earlier than end")
        if self.return_departure_time_start >= self.return_departure_time_end:
            raise ValueError("return departure time start must be earlier than end")
        return self


class Overview(BaseModel):
    destination: str
    date_range: str
    trip_days: int = Field(ge=1)
    budget_range: str
    preference_fit: str


class TransportOption(BaseModel):
    direction: Literal["outbound", "return"]
    train_no: str
    departure_station: str
    arrival_station: str
    departure_time: str
    arrival_time: str
    duration: str
    seat_summary: str
    price_summary: str
    reason: str
    realtime_verified: bool
    outside_requested_time_window: bool = False


class WeatherSection(BaseModel):
    mode: Literal["real_forecast", "seasonal_guidance", "unavailable"]
    summary: str
    packing_notes: list[str]


class Recommendation(BaseModel):
    name: str
    reason: str
    location_note: str = ""
    realtime_verified: bool = False


class AccommodationOption(BaseModel):
    name: str
    reason: str
    location_note: str = ""
    realtime_verified: bool = False
    hotel_id: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""


class TrainCandidateBundle(BaseModel):
    outbound: list[TransportOption] = Field(default_factory=list, max_length=3)
    return_: list[TransportOption] = Field(
        default_factory=list,
        max_length=3,
        alias="return",
        serialization_alias="return",
    )
    evidence_status: Literal["available", "partial", "unavailable"]
    message: str = ""

    model_config = {"populate_by_name": True}

    @field_validator("outbound", "return_", mode="before")
    @classmethod
    def limit_train_candidates(cls, value: list[TransportOption]) -> list[TransportOption]:
        return value[:3]


class HotelCandidateOption(AccommodationOption):
    evidence_level: Literal[
        "search_only",
        "search_and_detail",
        "unavailable_fallback",
    ] = "search_only"


class HotelCandidateBundle(BaseModel):
    candidates: list[HotelCandidateOption] = Field(default_factory=list, max_length=6)
    evidence_status: Literal["available", "partial", "unavailable"]
    message: str = ""

    @field_validator("candidates", mode="before")
    @classmethod
    def limit_hotel_candidates(
        cls, value: list[HotelCandidateOption]
    ) -> list[HotelCandidateOption]:
        return value[:6]


class DayPlan(BaseModel):
    day: int = Field(ge=1)
    date: str
    morning: str
    afternoon: str
    evening: str
    notes: list[str] = Field(default_factory=list)


class BudgetItem(BaseModel):
    category: str
    min_amount: int = Field(ge=0)
    max_amount: int = Field(ge=0)
    note: str


class PlanReport(BaseModel):
    overview: Overview
    transport: list[TransportOption]
    weather: WeatherSection
    accommodations: list[AccommodationOption]
    attractions: list[Recommendation]
    daily_itinerary: list[DayPlan]
    budget_estimate: list[BudgetItem]
    practical_reminders: list[str]


class ProtocolRequest(BaseModel):
    id: str
    type: Literal["generate_plan"]
    payload: PlanRequest


class ProgressEvent(BaseModel):
    id: str
    type: Literal["progress"] = "progress"
    stage: str
    message: str


class ResultEvent(BaseModel):
    id: str
    type: Literal["result"] = "result"
    payload: PlanReport


class ErrorEvent(BaseModel):
    id: str
    type: Literal["error"] = "error"
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
