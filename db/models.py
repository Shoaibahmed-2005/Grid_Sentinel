from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB

from db.session import Base


class Feeder(Base):
    __tablename__ = "feeder"
    id = Column(String, primary_key=True)
    substation = Column(String, nullable=False)
    name = Column(String, nullable=False)
    geom = Column(Geometry("LINESTRING", srid=4326), nullable=True)


class DT(Base):
    __tablename__ = "dt"
    id = Column(String, primary_key=True)
    feeder_id = Column(String, ForeignKey("feeder.id"), nullable=False)
    kva_rating = Column(Float, nullable=False)
    cooling = Column(String, nullable=False, default="ONAN")
    design_std = Column(String, nullable=False, default="IS1180")
    install_year = Column(Integer, nullable=False, default=2018)
    geom = Column(Geometry("POINT", srid=4326), nullable=False)
    has_dt_meter = Column(Boolean, nullable=False, default=False)
    is_control = Column(Boolean, nullable=False, default=False)


class Consumer(Base):
    __tablename__ = "consumer"
    id = Column(String, primary_key=True)
    dt_id_gis = Column(String, ForeignKey("dt.id"), nullable=False)
    phase_gis = Column(String, nullable=False)
    dt_id_inferred = Column(String, ForeignKey("dt.id"), nullable=True)
    phase_inferred = Column(String, nullable=True)
    dt_id_true = Column(String, nullable=True)
    phase_true = Column(String, nullable=True)
    pole_id = Column(String, nullable=False)
    available_phases = Column(String, nullable=False, default="RYB")
    map_confidence = Column(Float, nullable=False, default=0.0)
    gis_status = Column(String, nullable=False, default="matched")
    pv_kw = Column(Float, nullable=False, default=0.0)
    flex_loads = Column(JSONB, nullable=False, default=list)
    critical = Column(Boolean, nullable=False, default=False)
    language = Column(String, nullable=False, default="ta")
    phone_hash = Column(String, nullable=True)
    consent = Column(Boolean, nullable=False, default=True)
    lat = Column(Float, nullable=True)
    lon = Column(Float, nullable=True)


class ConsumerReading(Base):
    __tablename__ = "consumer_reading"
    consumer_id = Column(String, primary_key=True)
    ts = Column(DateTime(timezone=True), primary_key=True)
    v = Column(Float)
    i = Column(Float)
    kw = Column(Float)
    kvar = Column(Float)
    kwh_imp = Column(Float)
    kwh_exp = Column(Float)
    quality = Column(SmallInteger, nullable=False, default=0)


class DTReading(Base):
    __tablename__ = "dt_reading"
    dt_id = Column(String, primary_key=True)
    ts = Column(DateTime(timezone=True), primary_key=True)
    source = Column(String, primary_key=True, default="meter")
    v_r = Column(Float)
    v_y = Column(Float)
    v_b = Column(Float)
    i_r = Column(Float)
    i_y = Column(Float)
    i_b = Column(Float)
    kw_r = Column(Float)
    kw_y = Column(Float)
    kw_b = Column(Float)
    kvar_r = Column(Float)
    kvar_y = Column(Float)
    kvar_b = Column(Float)
    i_neutral = Column(Float)


class Weather(Base):
    __tablename__ = "weather"
    ts = Column(DateTime(timezone=True), primary_key=True)
    kind = Column(String, primary_key=True, default="obs")
    issued_at = Column(DateTime(timezone=True), primary_key=True)
    temp_c = Column(Float)
    rh = Column(Float)
    ghi = Column(Float)
    cloud = Column(Float)


class VirtualDT(Base):
    __tablename__ = "virtual_dt"
    dt_id = Column(String, primary_key=True)
    ts = Column(DateTime(timezone=True), primary_key=True)
    kva_r = Column(Float)
    kva_y = Column(Float)
    kva_b = Column(Float)
    total_kva = Column(Float)
    pct_rating = Column(Float)
    imbalance_pct = Column(Float)
    reverse_flow_min = Column(Integer, default=0)
    over_voltage_min = Column(Integer, default=0)
    loss_est_kw = Column(Float, default=0.0)


class ThermalState(Base):
    __tablename__ = "thermal_state"
    dt_id = Column(String, primary_key=True)
    ts = Column(DateTime(timezone=True), primary_key=True)
    top_oil_c = Column(Float)
    hotspot_c = Column(Float)
    ageing_v = Column(Float)
    lol_min = Column(Float)


class Forecast(Base):
    __tablename__ = "forecast"
    dt_id = Column(String, primary_key=True)
    issued_at = Column(DateTime(timezone=True), primary_key=True)
    ts = Column(DateTime(timezone=True), primary_key=True)
    p10_kva = Column(Float)
    p50_kva = Column(Float)
    p90_kva = Column(Float)
    pv_kw = Column(Float)
    hotspot_p50 = Column(Float)
    hotspot_p90 = Column(Float)


class RiskScore(Base):
    __tablename__ = "risk_score"
    dt_id = Column(String, primary_key=True)
    for_date = Column(Date, primary_key=True)
    score = Column(Float, nullable=False)
    band = Column(String, nullable=False)
    p_overload = Column(Float)
    ageing_factor = Column(Float)
    consumers_weighted = Column(Float)
    confidence = Column(String, nullable=False, default="high")
    drivers = Column(JSONB, nullable=False, default=list)
    recommended_action = Column(Text)


class WorkOrder(Base):
    __tablename__ = "work_order"
    id = Column(String, primary_key=True)
    dt_id = Column(String, ForeignKey("dt.id"), nullable=False)
    type = Column(String, nullable=False)
    status = Column(String, nullable=False, default="draft")
    payload = Column(JSONB, nullable=False, default=dict)
    assignee = Column(String, nullable=True)
    photo_url = Column(String, nullable=True)
    gps_lat = Column(Float, nullable=True)
    gps_lon = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(JSONB, nullable=True)


class DREvent(Base):
    __tablename__ = "dr_event"
    id = Column(String, primary_key=True)
    dt_id = Column(String, ForeignKey("dt.id"), nullable=False)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    target_kw = Column(Float, nullable=False)
    status = Column(String, nullable=False, default="scheduled")
    openadr_json = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class DRParticipation(Base):
    __tablename__ = "dr_participation"
    id = Column(Integer, primary_key=True, autoincrement=True)
    dr_event_id = Column(String, ForeignKey("dr_event.id"), nullable=False)
    consumer_id = Column(String, ForeignKey("consumer.id"), nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    acked_at = Column(DateTime(timezone=True), nullable=True)
    ack_status = Column(String, nullable=True)
    delivered_kwh = Column(Float, default=0.0)
    credit_inr = Column(Float, default=0.0)


class AppUser(Base):
    __tablename__ = "app_user"
    id = Column(String, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    consumer_id = Column(String, nullable=True)
    language = Column(String, default="en")


class AlertLog(Base):
    __tablename__ = "alert_log"
    id = Column(String, primary_key=True)
    consumer_id = Column(String, ForeignKey("consumer.id"), nullable=False)
    dr_event_id = Column(String, nullable=True)
    channel = Column(String, nullable=False)
    language = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="sent")
    sent_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    acked_at = Column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ts = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    username = Column(String, nullable=True)
    role = Column(String, nullable=True)
    action = Column(String, nullable=False)
    entity_type = Column(String, nullable=True)
    entity_id = Column(String, nullable=True)
    details = Column(JSONB, nullable=True)
