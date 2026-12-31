from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "OriginX backend running"}


@router.get("/health/capabilities")
def capabilities() -> dict:
    from app.config import settings
    from app.services.local_nli import model_configured
    from app.services.case_store import configured as cases_configured
    from app.services.approved_evidence import configured_sources, AcquisitionError
    try:
        approved = "configured_not_verified" if configured_sources() else "not_configured"
    except AcquisitionError:
        approved = "configuration_invalid"

    # Configuration only. No external connections or secrets in this response.
    def state(value: bool) -> str:
        return "configured_not_verified" if value else "not_configured"

    return {
        "status": "running",
        "demo": "synthetic_key_free",
        "history_mode": "shared_demo" if settings.SHARED_DEMO_HISTORY else "private",
        "providers": {
            "newsapi": state(bool(settings.NEWSAPI_KEY)),
            "gemini": state(bool(settings.GOOGLE_AI_STUDIO_API_KEY)),
            "virustotal": state(bool(settings.VIRUSTOTAL_API_KEY)),
            "openphish": state(bool(settings.OPENPHISH_FEED_URL)),
            "reddit": state(bool(settings.REDDIT_USER_AGENT)),
        },
        "approved_evidence": approved,
        "local_nli": state(model_configured()),
        "private_cases": state(cases_configured()),
        "limiter": "per_process" if settings.RATE_LIMIT_ENABLED else "disabled",
    }
