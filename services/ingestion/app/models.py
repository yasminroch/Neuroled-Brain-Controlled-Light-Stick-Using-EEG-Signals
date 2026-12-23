"""Modelo de dados PostgreSQL (SQLAlchemy 2).

Camadas separadas e explícitas:
  1. raw_eeg_chunks   -> dado bruto, IMUTÁVEL, preservado para reprocessamento
  2. device_metrics   -> métricas do fabricante (poor_signal, bandas ASIC, eSense)
  3. eeg_features     -> resultado do processamento, sempre com processing_version
  4. device_commands  -> o que foi mandado para o "LED" (auditoria)
  (predições de ML entram numa tabela própria na fase de IA)

Idempotência: cada tabela tem uma chave natural UNIQUE; reentregas viram no-op.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (BigInteger, DateTime, Float, ForeignKey, Integer, SmallInteger, String,
                        UniqueConstraint, func, Index)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AcquisitionSession(Base):
    __tablename__ = "acquisition_sessions"
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RawEegChunk(Base):
    __tablename__ = "raw_eeg_chunks"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_raw_session_seq"),
        Index("ix_raw_session_time", "session_id", "acquired_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(UUID(as_uuid=False))
    session_id: Mapped[str] = mapped_column(ForeignKey("acquisition_sessions.id"))
    connection_id: Mapped[str] = mapped_column(UUID(as_uuid=False))
    seq: Mapped[int] = mapped_column(BigInteger)
    first_sample_index: Mapped[int] = mapped_column(BigInteger)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sample_rate_hz: Mapped[int] = mapped_column(Integer)
    channels: Mapped[list[str]] = mapped_column(ARRAY(String))
    n_samples: Mapped[int] = mapped_column(Integer)
    samples: Mapped[list] = mapped_column(ARRAY(Float(precision=24), dimensions=2))  # real[][]
    schema_version: Mapped[str] = mapped_column(String(40))


class DeviceMetric(Base):
    __tablename__ = "device_metrics"
    __table_args__ = (UniqueConstraint("session_id", "seq", name="uq_metrics_session_seq"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(UUID(as_uuid=False))
    session_id: Mapped[str] = mapped_column(ForeignKey("acquisition_sessions.id"), index=True)
    connection_id: Mapped[str] = mapped_column(UUID(as_uuid=False))
    seq: Mapped[int] = mapped_column(BigInteger)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    vendor: Mapped[str] = mapped_column(String(40))
    poor_signal: Mapped[int | None] = mapped_column(SmallInteger)
    attention: Mapped[int | None] = mapped_column(SmallInteger)
    meditation: Mapped[int | None] = mapped_column(SmallInteger)
    blink_strength: Mapped[int | None] = mapped_column(SmallInteger)
    bands: Mapped[dict | None] = mapped_column(JSONB)


class EegFeature(Base):
    __tablename__ = "eeg_features"
    __table_args__ = (UniqueConstraint("session_id", "window_end_sample", "processing_version",
                                       name="uq_features_window_version"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(UUID(as_uuid=False))
    session_id: Mapped[str] = mapped_column(ForeignKey("acquisition_sessions.id"), index=True)
    window_start_sample: Mapped[int] = mapped_column(BigInteger)
    window_end_sample: Mapped[int] = mapped_column(BigInteger)
    window_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processing_version: Mapped[str] = mapped_column(String(40))
    processing_params: Mapped[dict] = mapped_column(JSONB)
    quality_score: Mapped[float] = mapped_column(Float)
    quality_usable: Mapped[bool]
    quality_flags: Mapped[dict] = mapped_column(JSONB)
    features: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeviceCommand(Base):
    __tablename__ = "device_commands"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(UUID(as_uuid=False), unique=True)
    session_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), index=True)
    device_id: Mapped[str] = mapped_column(String(100))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    target: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(60))
    color: Mapped[str] = mapped_column(String(9))
    intensity: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(200))
    decision_version: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)
