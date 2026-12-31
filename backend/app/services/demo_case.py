"""Reproducible, provider-free investigation of five separate fictional datasets."""
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

from app.services.evidence_graph import synthetic_evidence_graph
from app.services.media_forensics import synthetic_media
from app.services.narrative_evolution import synthetic_narrative_evolution
from app.services.source_provenance import synthetic_provenance
from app.services.risk_alerts import synthetic_risk_alerts


def build_demo_case() -> dict[str, Any]:
    started = perf_counter()
    evidence = synthetic_evidence_graph(comparison="lexical")
    narrative = synthetic_narrative_evolution(comparison="lexical")
    risk = synthetic_risk_alerts("surge")
    media = synthetic_media("edited")
    source_trail = synthetic_provenance()
    return {
        "version": "demo-case-v1",
        "provenance": "synthetic",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case_title": "The fictional metro maintenance rumour",
        "claim": next(node["text"] for node in evidence["nodes"] if node["kind"] == "claim"),
        "comparison_mode": "lexical",
        "evidence": evidence,
        "narrative": narrative,
        "risk": risk,
        "media": media,
        "source_trail": source_trail,
        "runtime_ms": round((perf_counter() - started) * 1000, 1),
        "limitations": [
            "All records, accounts, notices and timestamps are fictional. No live provider, database or model is used.",
            "The five datasets share a theme, not a verified chain of custody or a common collection stream.",
            "Lexical similarity does not establish cross-language equivalence, origin, truth, or causation.",
            "Activity alerts are review priorities. Image differences are not proof of manipulation or authenticity.",
            "The runtime is server computation for this fixed sample, not end-to-end latency or a real-world accuracy benchmark.",
        ],
    }
