"""
Shared event and result types used by the pipeline and translation engines.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TranscriptEvent:
    """Speech recognition event for partial/final transcript output."""

    segment_id: int
    is_final: bool
    text: str
    start_ms: int
    end_ms: int
    latency_ms: float


@dataclass
class TranslationEvent:
    """Translation event for partial/final translated output."""

    segment_id: int
    is_final: bool
    text: str
    engine: str
    fallback_used: bool
    start_ms: int
    end_ms: int
    latency_ms: float


@dataclass
class TranslationOutcome:
    """Detailed translation result returned by TextTranslator."""

    text: str
    engine_used: str
    fallback_used: bool = False
    fallback_from: Optional[str] = None
    error: Optional[str] = None
    elapsed_ms: float = 0.0
    attempted_engines: list[str] = field(default_factory=list)

