from typing import Any, Literal
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict, model_validator

from app.services.approved_evidence import configured_sources, retrieve_document, AcquisitionError
from app.services.source_provenance import build_provenance, synthetic_provenance
from app.services.evidence_reasoning import reason_passages, synthetic_reasoning
from app.services.contextual_reasoning import contextual_passages, review_model_comparison
from app.services.local_nli import score_pairs, NliUnavailable
from app.services.demo_case import build_demo_case
from app.services.investigation_brief import build_brief
from app.services.investigation_agent import decompose, investigate, MAX_PASSAGES, valid_text
from app.services.investigation_semantic_review import review_investigation
from app.services.evidence_context import review_context, MAX_RECORDS
from app.services.adaptive_discovery import discover, MAX_SEEDS, MAX_POOL
from app.services.evidence_quality import review_quality, MAX_RECORDS as MAX_QUALITY_RECORDS, MAX_ANCHORS
from app.services.domain_security import analyze_claim_urls, analyze_domain_risk
from app.services.image_ocr import extract_text_from_image_bytes
from app.services.news_verification import fetch_trending_daily_news, search_news_sources
from app.services.evidence_graph import build_evidence_graph, synthetic_evidence_graph
from datetime import datetime, timezone
from app.services.anomaly_detection import detect_anomalies
from app.services.bot_detection import detect_bots
from app.services.claim_dna import build_claim_dna
from app.services.semantic_embeddings import SemanticUnavailable
from app.services.propagation_analysis import analyze_propagation
from app.services.reddit_propagation import analyze_reddit_propagation, build_reddit_events
from app.services.narrative_evolution import build_narrative_evolution, synthetic_narrative_evolution

from app.services.media_forensics import MAX_BASE64_CHARS, analyze_media, decode_base64, synthetic_media
from app.services.risk_alerts import build_risk_alerts, synthetic_risk_alerts

router = APIRouter(prefix="/analysis", tags=["analysis"])
_media_slots = BoundedSemaphore(2)
_investigation_slots = BoundedSemaphore(2)
_semantic_review_slots = BoundedSemaphore(1)
_discovery_slots = BoundedSemaphore(2)
_brief_slots = BoundedSemaphore(2)


def _raise_internal_server_error() -> None:
    raise HTTPException(status_code=500, detail="Unexpected server error.")


def _raise_operation_failed() -> None:
    raise HTTPException(status_code=502, detail="Upstream analysis service failed.")


class PropagationEvent(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)
    claim_text: str = Field(min_length=1, max_length=10000)
    event_id: str | None = Field(default=None, max_length=200)
    parent_event_id: str | None = Field(default=None, max_length=200)
    permalink: str | None = Field(default=None, max_length=2000)
    timestamp: str | None = Field(default=None, max_length=100)
    narrative_key: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    domain: str | None = Field(default=None, max_length=253)


class PropagationRequest(BaseModel):
    events: list[PropagationEvent] = Field(min_length=1, max_length=500)


class ClaimDnaRequest(BaseModel):
    events: list[PropagationEvent] = Field(min_length=1, max_length=100)
    mode: Literal["auto", "semantic", "lexical"] = "auto"


class EvidenceGraphRequest(BaseModel):
    mode: Literal["live", "synthetic"] = "live"
    claim: str = Field(default="", max_length=5000)
    variants: list[str] = Field(default_factory=list, max_length=12)


class NarrativeObservation(BaseModel):
    platform: str = Field(default="submitted", min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    user_id: str | None = Field(default=None, max_length=200)
    event_id: str | None = Field(default=None, max_length=200)
    parent_event_id: str | None = Field(default=None, max_length=200)
    timestamp: str | None = Field(default=None, max_length=100)
    permalink: str | None = Field(default=None, max_length=2000)
    claim_text: str = Field(min_length=1, max_length=10000)


class NarrativeEvolutionRequest(BaseModel):
    mode: Literal["synthetic", "submitted", "reddit"] = "submitted"
    comparison: Literal["auto", "semantic", "lexical"] = "auto"
    events: list[NarrativeObservation] = Field(default_factory=list, max_length=200)
    query: str = Field(default="", max_length=500)
    post_limit: int = Field(default=8, ge=1, le=10)
    comments_per_post: int = Field(default=5, ge=0, le=10)
    time_filter: Literal["hour", "day", "week", "month", "year", "all"] = "week"


class RiskObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1, max_length=200)
    timestamp: str = Field(min_length=1, max_length=100)
    claim_text: str = Field(min_length=1, max_length=5000)


class RiskWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str = Field(min_length=1, max_length=100)
    coverage: Literal["complete", "partial", "missing"]
    events: list[RiskObservation] = Field(max_length=200)


class RiskAlertsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["synthetic", "submitted"] = "submitted"
    scenario: Literal["surge", "steady", "gap"] | None = None
    scope: str = Field(default="", max_length=500)
    reference_claim: str = Field(default="", max_length=5000)
    window_minutes: Literal[15, 30, 60] = 60
    windows: list[RiskWindow] = Field(default_factory=list, max_length=48)

    @model_validator(mode="before")
    @classmethod
    def limit_total_observations(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("windows"), list):
            total = sum(len(w["events"]) for w in data["windows"]
                        if isinstance(w, dict) and isinstance(w.get("events"), list))
            if total > 200:
                raise ValueError("At most 200 observations across all windows are supported.")
        return data


class MediaEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: str = Field(min_length=1, max_length=MAX_BASE64_CHARS)
    mime: Literal["image/jpeg", "image/png", "image/webp"] | None = None


class MediaForensicsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["synthetic", "submitted"] = "submitted"
    scenario: Literal["edited", "recompressed", "identical"] | None = None
    image: MediaEvidenceInput | None = None
    reference: MediaEvidenceInput | None = None


class DomainSecurityRequest(BaseModel):
    claim_text: str | None = Field(default=None, max_length=5000)
    url: str | None = Field(default=None, max_length=2000)


class RedditPropagationRequest(BaseModel):
    include_evolution: bool = False
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=20, ge=1, le=30)
    include_comments: bool = True
    comments_per_post: int = Field(default=20, ge=0, le=20)
    sort: Literal["relevance", "hot", "top", "new", "comments"] = "new"
    time_filter: Literal["hour", "day", "week", "month", "year", "all"] = "week"


class ImageOcrRequest(BaseModel):
    image_data: str = Field(min_length=1, max_length=MAX_BASE64_CHARS + 100)
    content_type: Literal["image/jpeg", "image/png", "image/webp"]


class ProvenanceDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str | None = Field(default=None, max_length=2000)
    title: str = Field(default="", max_length=300)
    publisher: str = Field(default="", max_length=150)
    author: str | None = Field(default=None, max_length=150)
    published_at: str | None = Field(default=None, max_length=100)
    modified_at: str | None = Field(default=None, max_length=100)
    role: Literal["primary", "secondary", "unknown"] = "unknown"
    body: str = Field(min_length=1, max_length=25000)
    links: list[str] = Field(default_factory=list, max_length=20)


class ProvenanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["synthetic", "submitted", "approved_fetch"] = "submitted"
    claim: str = Field(default="", max_length=2000)
    documents: list[ProvenanceDocument] = Field(default_factory=list, max_length=12)
    source_ids: list[str] = Field(default_factory=list, max_length=3)
    authorized: bool = False


@router.get("/provenance-sources")
def provenance_sources() -> dict:
    try:
        sources = configured_sources()
    except AcquisitionError:
        return {"status": "configuration_invalid", "sources": []}
    return {"status": "configured_not_verified" if sources else "not_configured",
            "sources": [{"id": key, "url": url} for key, url in sources.items()]}


@router.post("/source-provenance")
def source_provenance(payload: ProvenanceRequest) -> dict:
    if payload.mode == "synthetic":
        if payload.claim or payload.documents or payload.source_ids or payload.authorized:
            raise HTTPException(status_code=422, detail="Fictional mode uses fixed source records only.")
        return synthetic_provenance()
    if not payload.authorized or not payload.claim.strip():
        raise HTTPException(status_code=422, detail="Supply a claim and acknowledge authorization to analyze these documents.")
    if payload.mode == "submitted":
        if not payload.documents or payload.source_ids or any(not d.body.strip() or any(len(link) > 2000 for link in d.links) for d in payload.documents):
            raise HTTPException(status_code=422, detail="Supply 1–12 nonblank documents with bounded references; no source IDs.")
        try:
            return build_provenance(payload.claim, [d.model_dump() for d in payload.documents], mode="submitted")
        except ValueError:
            raise HTTPException(status_code=422, detail="Documents contain invalid text or metadata.") from None
    if payload.documents or not payload.source_ids or len(set(payload.source_ids)) != len(payload.source_ids) or any(len(key) > 48 for key in payload.source_ids):
        raise HTTPException(status_code=422, detail="Choose 1–3 distinct approved source IDs; no submitted documents.")
    try:
        sources = configured_sources()
    except AcquisitionError:
        raise HTTPException(status_code=503, detail="Approved evidence configuration is unavailable.") from None
    if not sources:
        raise HTTPException(status_code=503, detail="No approved evidence sources configured.")
    if any(key not in sources for key in payload.source_ids):
        raise HTTPException(status_code=422, detail="One or more source IDs are not approved.")
    documents, failures = [], []
    for key in payload.source_ids:
        try:
            documents.append(retrieve_document(sources[key]))
        except AcquisitionError as exc:
            failures.append({"source_id": key, "reason": str(exc)})
    result = build_provenance(payload.claim, documents, mode="approved_fetch", failures=failures)
    result["acquisition_status"] = "partial" if documents and failures else "unavailable" if failures else "completed"
    return result


class EvidenceReasoningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["synthetic", "submitted"] = "submitted"
    language: Literal["en", "hi", "mr"] | None = None
    claim: str = Field(default="", max_length=2000)
    passages: list[str] = Field(default_factory=list, max_length=12)
    comparison: Literal["rules", "rules_and_nli", "contextual", "contextual_and_nli"] = "contextual"


@router.post("/evidence-reasoning")
def evidence_reasoning(payload: EvidenceReasoningRequest) -> dict[str, Any]:
    if payload.mode == "synthetic":
        if payload.claim or payload.passages or payload.comparison not in {"rules", "contextual"}:
            raise HTTPException(status_code=422, detail="Fictional mode uses fixed, offline-only fixtures.")
        demo = synthetic_reasoning(payload.language or "en")
        if payload.comparison == "contextual":
            return {**contextual_passages(demo["claim"], [row["text"] for row in demo["rows"]]), "provenance": "synthetic", "language": payload.language or "en", "nli": None}
        return demo
    claim = payload.claim.strip()
    if payload.language is not None or not valid_text(claim) or not claim or not payload.passages or any(not valid_text(p) or not p.strip() or len(p) > 2000 for p in payload.passages):
        raise HTTPException(status_code=422, detail="Provide a claim and 1–12 non-empty passages of at most 2,000 characters each.")
    passages = [p.strip() for p in payload.passages]
    contextual = payload.comparison.startswith("contextual")
    engine = contextual_passages if contextual else reason_passages
    result = {**engine(claim, passages), "provenance": "submitted", "nli": None}
    if payload.comparison in {"rules_and_nli", "contextual_and_nli"}:
        try:
            model = score_pairs(claim, passages)
            if contextual:
                result["nli_review"] = review_model_comparison(result["rows"], model["rows"])
            result["nli"] = model
        except (NliUnavailable, ValueError, KeyError, TypeError) as exc:
            if not contextual:
                raise HTTPException(status_code=503, detail=str(exc) if isinstance(exc, NliUnavailable) else "Local NLI response unavailable.") from exc
            result["nli_status"] = "unavailable"
            result["nli_message"] = "Local NLI unavailable, busy or failed. Offline results retained; no model predictions returned."
    return result


class InvestigationAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["demo", "submitted", "live"] = "submitted"
    claim: str = Field(default="", max_length=2000)
    passages: list[str] = Field(default_factory=list, max_length=12)
    allow_external_search: bool = Field(default=False, strict=True)


@router.post("/investigation-agent")
async def investigation_agent(payload: InvestigationAgentRequest) -> dict[str, Any]:
    if payload.mode == "demo":
        if payload.claim or payload.passages or payload.allow_external_search:
            raise HTTPException(status_code=422, detail="The fictional demo only accepts its fixed fixture.")
    else:
        try:
            decompose(payload.claim)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if any(not valid_text(p) or not p.strip() or len(p) > 2000 for p in payload.passages):
            raise HTTPException(status_code=422, detail="Passages must be valid nonempty text of at most 2,000 characters.")
        if (payload.mode == "live") != payload.allow_external_search:
            raise HTTPException(status_code=422, detail="Live search requires explicit external-search consent.")
    if not _investigation_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Investigation workers are busy. Try again shortly.")
    try:
        return await investigate(payload.mode, payload.claim.strip(), payload.passages)
    finally:
        _investigation_slots.release()


class EvidenceContextRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passage: str = Field(min_length=1, max_length=2000)
    question: str = Field(default="", max_length=500)


class EvidenceContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: str = Field(min_length=1, max_length=2000)
    records: list[EvidenceContextRecord] = Field(min_length=1, max_length=MAX_RECORDS)


@router.post("/evidence-context")
def evidence_context(payload: EvidenceContextRequest) -> dict[str, Any]:
    try:
        return review_context(payload.claim, [record.model_dump() for record in payload.records])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class AdaptiveDiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["plan", "local", "live"] = "plan"
    claim: str = Field(min_length=1, max_length=2000)
    seeds: list[str] = Field(default_factory=list, max_length=MAX_SEEDS)
    pool: list[str] = Field(default_factory=list, max_length=MAX_POOL)
    allow_external_search: bool = Field(default=False, strict=True)


@router.post("/adaptive-discovery")
async def adaptive_discovery(payload: AdaptiveDiscoveryRequest) -> dict[str, Any]:
    if not _discovery_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Discovery workers are busy. Try again shortly.")
    try:
        return await discover(payload.mode, payload.claim, payload.seeds, payload.pool,
                              allow_external_search=payload.allow_external_search)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        _discovery_slots.release()


class EvidenceQualityRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passage: str = Field(min_length=1, max_length=2000)
    publisher: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=1800)
    published_on: str = Field(default="", max_length=10)


class EvidenceQualityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: str = Field(min_length=1, max_length=2000)
    records: list[EvidenceQualityRecord] = Field(min_length=1, max_length=MAX_QUALITY_RECORDS)
    anchors: list[str] = Field(default_factory=list, max_length=MAX_ANCHORS)


@router.post("/evidence-quality")
def evidence_quality(payload: EvidenceQualityRequest) -> dict[str, Any]:
    try:
        return review_quality(payload.claim, [r.model_dump() for r in payload.records], payload.anchors)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class BriefRecord(EvidenceQualityRecord):
    role: Literal["seed", "candidate"] = "candidate"


class InvestigationBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["demo", "submitted"] = "submitted"
    claim: str = Field(default="", max_length=2000)
    records: list[BriefRecord] = Field(default_factory=list, max_length=12)
    anchors: list[str] = Field(default_factory=list, max_length=MAX_ANCHORS)


@router.post("/investigation-brief")
def investigation_brief(payload: InvestigationBriefRequest) -> dict[str, Any]:
    # Run CPU-bound offline work in FastAPI's worker pool, not the ASGI event loop.
    import asyncio
    if not _brief_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Investigation workers are busy. Try again shortly.")
    try:
        return asyncio.run(build_brief(payload.mode, payload.claim,
                                       [r.model_dump() for r in payload.records], payload.anchors))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        _brief_slots.release()


class InvestigationSemanticReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: str = Field(min_length=1, max_length=2000)
    passages: list[str] = Field(min_length=1, max_length=MAX_PASSAGES)
    allow_local_model: bool = Field(default=False, strict=True)


@router.post("/investigation-semantic-review")
def investigation_semantic_review(payload: InvestigationSemanticReviewRequest) -> dict[str, Any]:
    """Explicit separate local-model review; no retrieval, verdict or storage."""
    if not payload.allow_local_model:
        raise HTTPException(status_code=422, detail="Explicit local model review is required.")
    if not _semantic_review_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Semantic review is busy. Try again shortly.")
    try:
        return review_investigation(payload.claim.strip(), payload.passages)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        _semantic_review_slots.release()


class DemoCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["synthetic"]


@router.post("/demo-case")
def demo_case(payload: DemoCaseRequest) -> dict[str, Any]:
    """Run the fixed demo locally; never contact a live provider."""
    return build_demo_case()


@router.post("/ocr-image")
def ocr_image(payload: ImageOcrRequest) -> dict[str, str]:
    try:
        extracted_text = extract_text_from_image_bytes(payload.image_data, payload.content_type)
        return {"text": extracted_text}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail="Image OCR provider unavailable or returned no text.") from exc
    except Exception as exc:
        _raise_internal_server_error()


@router.post("/claim-dna")
def claim_dna(payload: ClaimDnaRequest) -> dict[str, Any]:
    try:
        return build_claim_dna([event.model_dump() for event in payload.events], mode=payload.mode)
    except SemanticUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/evidence-graph")
def evidence_graph(payload: EvidenceGraphRequest) -> dict[str, Any]:
    if payload.mode == "synthetic":
        if payload.claim.strip() or payload.variants:
            raise HTTPException(status_code=422, detail="Synthetic mode uses the fixed fictional case only.")
        return synthetic_evidence_graph()
    claim = payload.claim.strip()
    if not claim or any(not v.strip() or len(v) > 5000 for v in payload.variants):
        raise HTTPException(status_code=422, detail="Provide a claim and up to 12 non-empty variants of at most 5000 characters.")
    try:
        lookup = search_news_sources(claim)
    except (ValueError, RuntimeError, TimeoutError):
        return build_evidence_graph(claim, [], provenance="newsapi", variants=payload.variants,
                                    provider_status="unavailable")
    return build_evidence_graph(claim, lookup.get("articles", []), provenance="newsapi",
                                variants=payload.variants, retrieved_at=datetime.now(timezone.utc).isoformat(),
                                provider_status="available")


@router.post("/narrative-evolution")
def narrative_evolution(payload: NarrativeEvolutionRequest) -> dict[str, Any]:
    try:
        if payload.mode == "synthetic":
            if payload.events or payload.query.strip():
                raise HTTPException(status_code=422, detail="Fictional mode uses the fixed sample only.")
            return synthetic_narrative_evolution(payload.comparison)
        if payload.mode == "submitted":
            if not payload.events or payload.query.strip():
                raise HTTPException(status_code=422, detail="Supply observations only for submitted mode.")
            return build_narrative_evolution([e.model_dump() for e in payload.events], provenance="submitted",
                                             comparison=payload.comparison,
                                             collection={"scope": "user-submitted records; metadata not independently verified"})
        if payload.events or not payload.query.strip():
            raise HTTPException(status_code=422, detail="Supply a query only for Reddit mode.")
        collection = {"query": payload.query.strip(), "requested_posts": payload.post_limit,
                      "requested_comments_per_post": payload.comments_per_post, "time_filter": payload.time_filter,
                      "scope": "bounded Reddit search results and top-level comments only; not exhaustive",
                      "started_at": datetime.now(timezone.utc).isoformat()}
        try:
            events = build_reddit_events(query=payload.query.strip(), limit=payload.post_limit,
                                         include_comments=payload.comments_per_post > 0,
                                         comments_per_post=payload.comments_per_post, sort="new",
                                         time_filter=payload.time_filter, collection_report=collection)
        except (ValueError, RuntimeError, TimeoutError):
            collection["completed_at"] = datetime.now(timezone.utc).isoformat()
            return build_narrative_evolution([], provenance="reddit", comparison=payload.comparison,
                                             provider_status="unavailable", collection=collection)
        collection["completed_at"] = datetime.now(timezone.utc).isoformat()
        status = "partial" if collection.get("comment_requests_failed") or collection.get("comment_requests_skipped") else "available"
        return build_narrative_evolution(events, provenance="reddit", comparison=payload.comparison,
                                         provider_status=status, collection=collection)
    except SemanticUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/risk-alerts")
def risk_alerts(payload: RiskAlertsRequest) -> dict[str, Any]:
    if payload.mode == "synthetic":
        if payload.windows or payload.scope.strip() or payload.reference_claim.strip() or payload.window_minutes != 60:
            raise HTTPException(status_code=422, detail="Fictional mode uses fixed hourly fixtures only.")
        return synthetic_risk_alerts(payload.scenario or "surge")
    if payload.scenario is not None:
        raise HTTPException(status_code=422, detail="Scenario is only available in fictional mode.")
    try:
        return build_risk_alerts(scope=payload.scope, anchor=payload.reference_claim,
                                 window_minutes=payload.window_minutes,
                                 windows=[w.model_dump() for w in payload.windows])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/media-forensics")
def media_forensics(payload: MediaForensicsRequest) -> dict[str, Any]:
    if not _media_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Media analysis is busy. Please retry shortly.")
    try:
        if payload.mode == "synthetic":
            if payload.image is not None or payload.reference is not None:
                raise ValueError("Fictional mode uses fixed generated examples only.")
            return synthetic_media(payload.scenario or "edited")
        if payload.image is None or payload.scenario is not None:
            raise ValueError("Submit an image, with an optional reference; demo scenarios are separate.")
        return analyze_media(
            decode_base64(payload.image.data), image_mime=payload.image.mime,
            reference=decode_base64(payload.reference.data) if payload.reference else None,
            reference_mime=payload.reference.mime if payload.reference else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        _media_slots.release()


@router.post("/propagation")
def propagation_analysis(payload: PropagationRequest) -> dict[str, Any]:
    try:
        events = [event.model_dump() for event in payload.events]
        return analyze_propagation(events)
    except Exception as exc:
        _raise_internal_server_error()


@router.post("/anomaly-detection")
def anomaly_detection_analysis(payload: PropagationRequest) -> dict[str, Any]:
    try:
        events = [event.model_dump() for event in payload.events]
        return detect_anomalies(events)
    except Exception as exc:
        _raise_internal_server_error()


@router.post("/bot-detection")
def bot_detection_analysis(payload: PropagationRequest) -> dict[str, Any]:
    try:
        events = [event.model_dump() for event in payload.events]
        anomalies = detect_anomalies(events)
        return detect_bots(events, anomalies=anomalies)
    except Exception as exc:
        _raise_internal_server_error()


@router.post("/domain-security")
def domain_security_analysis(payload: DomainSecurityRequest) -> dict[str, Any]:
    if payload.url:
        return {"results": [analyze_domain_risk(payload.url)]}

    if payload.claim_text:
        return {"results": analyze_claim_urls(payload.claim_text)}

    raise HTTPException(status_code=422, detail="Provide either url or claim_text.")


@router.post("/reddit-propagation")
def reddit_propagation_analysis(payload: RedditPropagationRequest) -> dict[str, Any]:
    try:
        return analyze_reddit_propagation(
            query=payload.query,
            limit=payload.limit,
            include_comments=payload.include_comments,
            comments_per_post=payload.comments_per_post,
            sort=payload.sort,
            time_filter=payload.time_filter,
            include_evolution=payload.include_evolution,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        _raise_operation_failed()
    except Exception as exc:
        _raise_internal_server_error()


@router.get("/trending-news")
def trending_daily_news(
    limit: int = Query(default=12, ge=1, le=50),
    country: str = "global",
    category: str | None = None,
    local_country: str | None = None,
) -> dict[str, Any]:
    try:
        return fetch_trending_daily_news(
            limit=limit,
            country=country,
            category=category,
            local_country=local_country,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        _raise_operation_failed()
    except Exception as exc:
        _raise_internal_server_error()
