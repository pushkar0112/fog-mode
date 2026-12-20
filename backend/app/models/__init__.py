from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import DataSource, JourneyStatus, MonitoringState, UserRole
from app.db.session import Base, TimestampMixin, utcnow


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default=UserRole.PASSENGER.value
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Notification channels / preferences (no real email or SMS is sent locally).
    email_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sms_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    push_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    delay_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    risk_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    alternative_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    stale_data_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    safety_buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    quiet_hours_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    quiet_hours_end: Mapped[str | None] = mapped_column(String(5), nullable=True)

    journeys: Mapped[list[Journey]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    transfer_profiles: Mapped[list[TransferProfile]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("role IN ('passenger','admin')", name="valid_role"),
    )


class TransferProfile(TimestampMixin, Base):
    """Reusable, passenger-defined transfer requirements.

    ``walking_minutes`` overrides the provider's platform walking estimate. It
    covers walking only and never includes boarding allowance or safety buffer,
    so the risk engine cannot double count those values. ``None`` means "use the
    provider/platform estimate" (walking) or the system/user preference
    (boarding allowance, safety buffer).
    """

    __tablename__ = "transfer_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    profile_type: Mapped[str] = mapped_column(String(32), nullable=False, default="individual")
    walking_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    boarding_allowance_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    safety_buffer_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_children: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    travelling_with_elderly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    heavy_luggage: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reduced_mobility: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    wheelchair_assistance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship(back_populates="transfer_profiles")

    __table_args__ = (
        CheckConstraint(
            "profile_type IN ('individual','family_with_children','elderly_companion',"
            "'heavy_luggage','reduced_mobility','wheelchair_assistance','custom')",
            name="valid_profile_type",
        ),
        CheckConstraint(
            "walking_minutes IS NULL OR (walking_minutes >= 0 AND walking_minutes <= 180)",
            name="walking_minutes_range",
        ),
        CheckConstraint(
            "boarding_allowance_minutes IS NULL OR "
            "(boarding_allowance_minutes >= 0 AND boarding_allowance_minutes <= 60)",
            name="boarding_allowance_range",
        ),
        CheckConstraint(
            "safety_buffer_minutes IS NULL OR "
            "(safety_buffer_minutes >= 0 AND safety_buffer_minutes <= 60)",
            name="profile_safety_buffer_range",
        ),
        Index(
            "uq_transfer_profiles_user_default",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(10), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    platform_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    minimum_transfer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    default_transfer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    platform_transfer_matrix: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        CheckConstraint("minimum_transfer_minutes >= 0", name="minimum_transfer_non_negative"),
        CheckConstraint("default_transfer_minutes >= 0", name="default_transfer_non_negative"),
    )


class Train(Base):
    __tablename__ = "trains"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    number: Mapped[str] = mapped_column(String(12), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    operator: Mapped[str] = mapped_column(String(120), nullable=False, default="Fog Mode Demo Rail")
    source_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    destination_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    runs_on: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=lambda: list(range(7)))
    data_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DataSource.SIMULATED.value
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    source_station: Mapped[Station] = relationship(foreign_keys=[source_station_id])
    destination_station: Mapped[Station] = relationship(foreign_keys=[destination_station_id])
    stops: Mapped[list[TrainStop]] = relationship(
        back_populates="train",
        cascade="all, delete-orphan",
        order_by="TrainStop.sequence",
    )
    snapshots: Mapped[list[TrainStatusSnapshot]] = relationship(
        back_populates="train", cascade="all, delete-orphan"
    )


class TrainStop(Base):
    __tablename__ = "train_stops"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    train_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trains.id", ondelete="CASCADE"), nullable=False, index=True
    )
    station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    arrival_offset_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    departure_offset_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    day_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    platform: Mapped[str | None] = mapped_column(String(10), nullable=True)
    distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)

    train: Mapped[Train] = relationship(back_populates="stops")
    station: Mapped[Station] = relationship()

    __table_args__ = (
        UniqueConstraint("train_id", "sequence", name="uq_train_stops_train_sequence"),
        CheckConstraint("sequence >= 0", name="sequence_non_negative"),
        CheckConstraint("day_offset >= 0", name="day_offset_non_negative"),
        Index("ix_train_stops_train_station", "train_id", "station_id"),
    )


class Journey(TimestampMixin, Base):
    __tablename__ = "journeys"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    travel_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=JourneyStatus.ACTIVE.value
    )
    monitoring_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default=MonitoringState.NOT_MONITORED.value
    )
    last_monitored_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    transfer_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transfer_profiles.id", ondelete="SET NULL"), nullable=True, index=True
    )

    user: Mapped[User] = relationship(back_populates="journeys")
    transfer_profile: Mapped[TransferProfile | None] = relationship(
        foreign_keys=[transfer_profile_id]
    )
    replans: Mapped[list[JourneyReplan]] = relationship(
        back_populates="journey", cascade="all, delete-orphan"
    )
    legs: Mapped[list[JourneyLeg]] = relationship(
        back_populates="journey",
        cascade="all, delete-orphan",
        order_by="JourneyLeg.sequence",
    )
    analyses: Mapped[list[ConnectionAnalysis]] = relationship(
        back_populates="journey", cascade="all, delete-orphan"
    )
    notifications: Mapped[list[Notification]] = relationship(back_populates="journey")

    __table_args__ = (
        CheckConstraint("status IN ('active','completed','cancelled')", name="valid_status"),
        CheckConstraint(
            "monitoring_state IN ('not_monitored','active','paused','completed','disrupted')",
            name="valid_monitoring_state",
        ),
        Index("ix_journeys_user_status", "user_id", "status"),
        Index("ix_journeys_monitoring_state", "status", "monitoring_state"),
        Index("ix_journeys_travel_date", "travel_date"),
    )


class JourneyLeg(Base):
    __tablename__ = "journey_legs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    journey_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    train_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trains.id", ondelete="RESTRICT"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    from_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    to_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    booking_class: Mapped[str | None] = mapped_column(String(8), nullable=True)
    booking_coach: Mapped[str | None] = mapped_column(String(8), nullable=True)
    booking_seat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    booking_reference: Mapped[str | None] = mapped_column(String(40), nullable=True)
    boarding_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    journey: Mapped[Journey] = relationship(back_populates="legs")
    train: Mapped[Train] = relationship()
    from_station: Mapped[Station] = relationship(foreign_keys=[from_station_id])
    to_station: Mapped[Station] = relationship(foreign_keys=[to_station_id])

    __table_args__ = (
        UniqueConstraint("journey_id", "sequence", name="uq_journey_legs_journey_sequence"),
        CheckConstraint("scheduled_arrival >= scheduled_departure", name="arrival_after_departure"),
        CheckConstraint(
            "booking_class IS NULL OR booking_class IN ('3A')", name="valid_booking_class"
        ),
        CheckConstraint(
            "booking_seat IS NULL OR (booking_seat >= 1 AND booking_seat <= 64)",
            name="valid_booking_seat_range",
        ),
    )


class TrainStatusSnapshot(Base):
    __tablename__ = "train_status_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    train_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trains.id", ondelete="CASCADE"), nullable=False, index=True
    )
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="on_time")
    current_station_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("stations.id", ondelete="SET NULL"), nullable=True
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.9)
    data_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DataSource.SIMULATED.value
    )
    is_live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stale_after_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    stop_delays: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    train: Mapped[Train] = relationship(back_populates="snapshots")
    current_station: Mapped[Station | None] = relationship()

    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        CheckConstraint("delay_minutes >= 0", name="delay_non_negative"),
        CheckConstraint(
            "status IN ('on_time','delayed','cancelled','unknown')", name="valid_status"
        ),
        Index("ix_snapshots_train_date_captured", "train_id", "service_date", "captured_at"),
    )


class ConnectionAnalysis(Base):
    __tablename__ = "connection_analyses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    journey_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_leg_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journey_legs.id", ondelete="CASCADE"), nullable=False
    )
    to_leg_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journey_legs.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feasibility: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    confidence: Mapped[str] = mapped_column(String(20), nullable=False, default="low")

    connection_buffer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    available_transfer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    required_transfer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    usable_transfer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    boarding_cutoff_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=10)
    transfer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    safety_buffer_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=8)
    uncertainty_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=0)

    data_freshness_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_data_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False, default="")
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    journey: Mapped[Journey] = relationship(back_populates="analyses")
    from_leg: Mapped[JourneyLeg] = relationship(foreign_keys=[from_leg_id])
    to_leg: Mapped[JourneyLeg] = relationship(foreign_keys=[to_leg_id])
    alternatives: Mapped[list[AlternativeRecommendation]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="AlternativeRecommendation.rank",
    )

    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="risk_score_range"),
        Index("ix_analyses_journey_created", "journey_id", "created_at"),
    )


class AlternativeRecommendation(Base):
    __tablename__ = "alternative_recommendations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connection_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    train_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trains.id", ondelete="RESTRICT"), nullable=False
    )
    from_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    to_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_departure: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    estimated_arrival: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    transfer_buffer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    walking_requirement_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    boarding_allowance_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    safety_buffer_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    personalised_required_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    waiting_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_basis: Mapped[str] = mapped_column(
        String(24), nullable=False, default="timetable_only"
    )
    additional_transfers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_freshness_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    feasibility: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data_source: Mapped[str] = mapped_column(String(20), nullable=False, default="simulated")
    is_live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    analysis: Mapped[ConnectionAnalysis] = relationship(back_populates="alternatives")
    train: Mapped[Train] = relationship()
    from_station: Mapped[Station] = relationship(foreign_keys=[from_station_id])
    to_station: Mapped[Station] = relationship(foreign_keys=[to_station_id])

    __table_args__ = (
        CheckConstraint("rank >= 1", name="rank_positive"),
        Index("ix_alternatives_analysis_rank", "analysis_id", "rank", unique=True),
    )


class JourneyReplan(TimestampMixin, Base):
    """A passenger-confirmed recovery plan applied to a journey leg.

    The plan records the replaced onward service and any booking details that
    became obsolete. It never represents a ticket purchase or reservation.
    """

    __tablename__ = "journey_replans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    journey_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connection_analyses.id", ondelete="SET NULL"), nullable=True
    )
    from_leg_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journey_legs.id", ondelete="SET NULL"), nullable=True
    )
    to_leg_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journey_legs.id", ondelete="SET NULL"), nullable=True
    )
    alternative_train_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trains.id", ondelete="RESTRICT"), nullable=False
    )
    from_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    to_station_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False
    )
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_arrival: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    previous_onward: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    invalidated_booking: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    journey: Mapped[Journey] = relationship(back_populates="replans")
    alternative_train: Mapped[Train] = relationship()
    from_station: Mapped[Station] = relationship(foreign_keys=[from_station_id])
    to_station: Mapped[Station] = relationship(foreign_keys=[to_station_id])

    __table_args__ = (
        CheckConstraint("status IN ('confirmed')", name="valid_replan_status"),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journeys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("connection_analyses.id", ondelete="SET NULL"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    user: Mapped[User] = relationship(back_populates="notifications")
    journey: Mapped[Journey | None] = relationship(back_populates="notifications")
    analysis: Mapped[ConnectionAnalysis | None] = relationship()

    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
        CheckConstraint("severity IN ('info','warning','critical')", name="valid_severity"),
        CheckConstraint(
            "type IN ('delay','risk_change','alternative','stale_data','journey')",
            name="valid_type",
        ),
        Index("ix_notifications_user_read", "user_id", "read_at"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )


class RailRadarQuotaMonth(TimestampMixin, Base):
    __tablename__ = "railradar_quota_months"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    monthly_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    requests_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    live_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    other_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    header_monthly_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    header_monthly_remaining: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_request_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    request_logs: Mapped[list[RailRadarRequestLog]] = relationship(
        back_populates="quota_month", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("year", "month", name="uq_railradar_quota_months_year_month"),
        CheckConstraint("month >= 1 AND month <= 12", name="valid_month"),
        CheckConstraint("requests_used >= 0", name="requests_used_non_negative"),
    )


class RailRadarRequestLog(Base):
    __tablename__ = "railradar_request_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    quota_month_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("railradar_quota_months.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="other")
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    quota_month: Mapped[RailRadarQuotaMonth] = relationship(back_populates="request_logs")

    __table_args__ = (
        CheckConstraint(
            "category IN ('schedule','live','lookup','other')",
            name="valid_category",
        ),
    )


class MonitoringSchedulerState(Base):
    __tablename__ = "monitoring_scheduler_state"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    is_running: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_cycle_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_cycle_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_cycle_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_eligible_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_checked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_stopped_quota: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class RailRadarCacheEntry(Base):
    __tablename__ = "railradar_cache_entries"

    cache_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user: Mapped[User] = relationship(back_populates="refresh_tokens")


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    bucket_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class AwsMonitoringEvent(Base):
    __tablename__ = "aws_monitoring_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    event_type: Mapped[str] = mapped_column(
        String(80), nullable=False, default="scheduled_monitoring"
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing")
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('processing','completed','failed')",
            name="valid_aws_monitoring_event_status",
        ),
    )


class NotificationDeliveryOutbox(TimestampMixin, Base):
    __tablename__ = "notification_delivery_outbox"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    notification_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="sns")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claim_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sns_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    notification: Mapped[Notification] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "notification_id", name="uq_notification_delivery_outbox_notification_id"
        ),
        CheckConstraint(
            "status IN ('pending','processing','delivered','failed')",
            name="valid_delivery_status",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_non_negative"),
        Index("ix_notification_delivery_outbox_status_created", "status", "created_at"),
        Index(
            "ix_notification_delivery_outbox_status_claim_expires",
            "status",
            "claim_expires_at",
        ),
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    __table_args__ = (
        Index("ix_admin_audit_logs_action_created", "action", "created_at"),
    )
