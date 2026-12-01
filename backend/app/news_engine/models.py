from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawNews:
    source: str
    title: str
    content: str
    url: str
    published_at: str
    trust_score: float
    raw_id: str = ""

    # Provenance
    source_type: str = ""
    source_name: str = ""
    source_id: str = ""


@dataclass
class ProcessedNews:
    raw_id: str
    source: str
    title: str
    content: str
    url: str
    published_at: str
    trust_score: float

    affected_symbols: list[str] = field(default_factory=list)

    sentiment_score: float = 0.0
    sentiment_label: str = "neutral"
    impact_level: str = "low"

    # Event classification
    event_type: str = "unknown"

    # Verification is separate from source trust
    verified: bool = False
    verification_status: str = "unverified"
    verification_source: str = "local"
    verification_confidence: float = 0.0

    processed_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # Provenance
    source_type: str = ""
    source_name: str = ""
    source_id: str = ""
