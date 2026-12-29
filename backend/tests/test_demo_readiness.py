import base64
import io
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.utils.rate_limiter import InMemoryRateLimiter, client_identifier
from app.services import claim_dna, image_ocr


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


def forbidden(*args, **kwargs):
    pytest.fail("External call is not allowed in this fixture")


def test_demo_uses_fixed_offline_datasets(client, monkeypatch):
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)
    monkeypatch.setattr(claim_dna.semantic, "embed_texts", forbidden)
    r = client.post("/analysis/demo-case", json={"mode": "synthetic"})
    assert r.status_code == 200
    report = r.json()
    assert report["provenance"] == "synthetic"
    assert report["runtime_ms"] >= 0
    assert all(report[k]["provenance"] == "synthetic" for k in ("evidence", "narrative", "risk", "media"))
    assert report["evidence"]["claim_dna"]["requested_mode"] == "lexical"
    assert report["narrative"]["claim_dna"]["requested_mode"] == "lexical"
    assert report["evidence"]["review"]["state"] == "conflicting_cues"
    assert report["evidence"]["coverage"]["citable_articles"] == 0
    assert report["narrative"]["coverage"]["recorded_parent_links"] == 5
    assert sum(w["state"] == "review_now" for w in report["risk"]["windows"]) == 2
    assert report["risk"]["backtest"]["projection_mae"] == 4
    assert report["risk"]["backtest"]["persistence_mae"] == 3.75
    assert report["media"]["comparison"]["relation"] == "visual_similarity_candidate"
    assert report["media"]["comparison"]["difference"]["changed_pixel_percent"] > 0
    assert r.headers["Cache-Control"] == "no-store"
    assert len(r.headers["X-Request-ID"]) == 32


def test_demo_rejects_live_and_extra_data(client):
    assert client.post("/analysis/demo-case", json={"mode": "live"}).status_code == 422
    value = "private-input-should-not-leak"
    response = client.post("/analysis/demo-case", json={"mode": "synthetic", value: value})
    assert response.status_code == 422
    assert value not in response.text
    assert "input" not in response.json()["detail"][0]


def test_capabilities_are_config_only(client, monkeypatch):
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "fake-secret")
    response = client.get("/health/capabilities")
    assert response.json()["history_mode"] == "private"
    assert response.json()["providers"]["newsapi"] == "configured_not_verified"
    assert "fake-secret" not in response.text


def test_rate_limit_ignores_forwarding_and_wraps_rejection_in_cors(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ANALYSIS_PER_WINDOW", 1)
    origin = settings.BACKEND_CORS_ORIGINS[0]
    headers = {"X-Forwarded-For": "1.2.3.4", "Origin": origin}
    assert client.post("/analysis/demo-case", json={}, headers=headers).status_code == 422
    headers["X-Forwarded-For"] = "5.6.7.8"
    response = client.post("/analysis/demo-case/", json={}, headers=headers)
    assert response.status_code == 429
    assert response.headers["Access-Control-Allow-Origin"] == origin
    assert int(response.headers["Retry-After"]) >= 1
    assert client_identifier("peer", "fake") == "peer"


def test_bounded_limiter_recovers_expired_buckets(monkeypatch):
    clock = [10.0]
    monkeypatch.setattr("app.utils.rate_limiter.time.monotonic", lambda: clock[0])
    limiter = InMemoryRateLimiter(max_buckets=1)
    assert limiter.check("a", 2, 10).allowed
    assert not limiter.check("b", 2, 10).allowed
    assert limiter.check("a", 2, 10).allowed
    assert not limiter.check("a", 2, 10).allowed
    clock[0] = 20
    assert limiter.check("b", 2, 10).allowed


def test_body_cap_and_redacted_validation(client):
    assert client.post("/verify-claim", content=b"x" * (1024 * 1024 + 1)).status_code == 413
    assert client.post("/verify-claim", content=iter([b"x" * 600_000, b"x" * 600_000])).status_code == 413
    r = client.post("/verify-claim", json={"text": {"secret": "private payload"}})
    assert r.status_code == 422
    assert "private payload" not in r.text
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_ocr_sends_only_sanitized_still_image(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_AI_STUDIO_API_KEY", "fake-key")
    source = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "private metadata"
    Image.new("RGB", (2200, 400), "white").save(source, "JPEG", exif=exif)
    class Response:
        status_code = 200
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "example"}]}}]}
    def post(*args, **kwargs):
        assert kwargs["allow_redirects"] is False
        inline = kwargs["json"]["contents"][0]["parts"][1]["inline_data"]
        assert inline["mime_type"] == "image/jpeg"
        with Image.open(io.BytesIO(base64.b64decode(inline["data"]))) as result:
            assert not result.getexif()
            assert max(result.size) <= 2048
        return Response()
    monkeypatch.setattr(image_ocr.requests, "post", post)
    assert image_ocr.extract_text_from_image_bytes(source.getvalue(), "image/jpeg") == "example"
    monkeypatch.setattr(image_ocr.requests, "post", forbidden)
    with pytest.raises(ValueError):
        image_ocr.extract_text_from_image_bytes(source.getvalue(), "image/png")
