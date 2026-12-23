"""Contratos de entrada validados pela ingestão (cópia local, sem biblioteca compartilhada).

A fonte de verdade dos contratos é docs/contracts.md. Cada serviço valida o que consome.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Envelope(BaseModel):
    event_id: UUID
    device_id: str = Field(min_length=1, max_length=100)
    session_id: UUID


class RawEvent(Envelope):
    schema_: Literal["eeg.raw.v1"] = Field(alias="schema")
    device_model: str | None = None
    connection_id: UUID
    seq: int = Field(ge=0)
    first_sample_index: int = Field(ge=0)
    acquired_at: datetime
    sample_rate_hz: int = Field(gt=0, le=10_000)
    channels: list[str] = Field(min_length=1)
    samples: list[list[float]]

    @model_validator(mode="after")
    def check_shape(self):
        if len(self.samples) != len(self.channels):
            raise ValueError("samples deve ter uma lista por canal")
        lengths = {len(ch) for ch in self.samples}
        if len(lengths) != 1 or 0 in lengths:
            raise ValueError("todos os canais devem ter o mesmo número (>0) de amostras")
        return self


class MetricsEvent(Envelope):
    schema_: Literal["eeg.metrics.v1"] = Field(alias="schema")
    device_model: str | None = None
    connection_id: UUID
    seq: int = Field(ge=0)
    acquired_at: datetime
    vendor: str = "neurosky"
    poor_signal: int | None = Field(default=None, ge=0, le=255)
    attention: int | None = Field(default=None, ge=0, le=100)
    meditation: int | None = Field(default=None, ge=0, le=100)
    blink_strength: int | None = Field(default=None, ge=0, le=255)
    bands: dict[str, int] | None = None


class FeaturesEvent(Envelope):
    schema_: Literal["eeg.features.v1"] = Field(alias="schema")
    window_start_sample: int
    window_end_sample: int
    window_start_at: datetime
    window_end_at: datetime
    sample_rate_hz: int
    processing_version: str
    processing_params: dict
    quality: dict
    features: dict


class CommandEvent(BaseModel):
    schema_: Literal["device.command.v1"] = Field(alias="schema")
    event_id: UUID
    device_id: str
    session_id: UUID | None = None
    issued_at: datetime
    target: str
    state: str
    color: str
    intensity: float = Field(ge=0, le=1)
    transition_ms: int
    ttl_ms: int
    confidence: float | None = None
    reason: str
    decision_version: str
    inputs: dict = {}
