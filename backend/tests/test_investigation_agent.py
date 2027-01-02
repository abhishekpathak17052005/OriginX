import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services import investigation_agent as agent
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


async def forbidden(*args, **kwargs):
    pytest.fail("External calls forbidden for this test")


def test_demo_conflict_gap_and_duplicate_trace(client, monkeypatch):
    monkeypatch.setattr(agent, "newsapi_provider", forbidden)
    report = client.post("/analysis/investigation-agent", json={"mode": "demo"}).json()
    assert report["mode"] == "demo"
    assert [p["state"] for p in report["parts"]] == [
        "conflicting_candidates", "support_candidates_only", "insufficient"]
    assert report["coverage"] == {"parts": 3, "unique_passages": 3, "observations": 4,
        "queries_attempted": 6, "conflicting_parts": 1, "insufficient_parts": 1}
    assert report["parts"][0]["support_ids"] == ["E1"]
    assert report["parts"][0]["contradiction_ids"] == ["E3"]
    assert len(report["evidence"][0]["observations"]) == 2
    assert report["trace"][3]["evidence_ids"] == ["E3"]
    assert "correction" in report["trace"][3]["query"]
    assert "notice OR records OR evidence" in report["trace"][5]["query"]
    assert all(o["origin"] == "fictional" and o["url"] is None
               for e in report["evidence"] for o in e["observations"])
    assert all(q["status"] != "planned_only" for q in report["trace"])


def test_submitted_never_calls_provider_and_keeps_scope(client, monkeypatch):
    monkeypatch.setattr(agent, "newsapi_provider", forbidden)
    claim = "The training lasts 2 hours and 30 minutes; The room is 2.5 meters wide."
    report = client.post("/analysis/investigation-agent", json={"claim": claim, "passages": [
        "The duration of the training is 150 minutes.", "The room is 2.5 meters wide.",
    ]}).json()
    assert [p["text"] for p in report["parts"]] == ["The training lasts 2 hours and 30 minutes", "The room is 2.5 meters wide."]
    assert all(p["state"] == "support_candidates_only" for p in report["parts"])
    assert report["coverage"]["queries_attempted"] == 0
    assert report["stop_reason"] == "external_search_not_requested"
    assert all(q["status"] == "planned_only" for q in report["trace"])
    assert all(o["origin"] == "submitted" for e in report["evidence"] for o in e["observations"])


@pytest.mark.parametrize("payload", [
    {"mode": "demo", "claim": "hidden"},
    {"mode": "demo", "allow_external_search": True},
    {"mode": "demo", "passages": ["private"]},
    {"claim": ""},
    {"claim": " ; \n ; "},
    {"claim": "a;b;c;d;e"},
    {"claim": "x" * 2001},
    {"claim": "a", "passages": ["x" * 2001]},
    {"claim": "a", "passages": [" "]},
    {"claim": "a", "passages": ["x"] * 13},
    {"claim": "a", "mode": "live"},
    {"claim": "a", "mode": "live", "allow_external_search": "true"},
    {"claim": "a", "allow_external_search": True},
    {"claim": "a", "private_secret_field": "secret"},
])
def test_validation_and_consent(client, monkeypatch, payload):
    monkeypatch.setattr(agent, "newsapi_provider", forbidden)
    response = client.post("/analysis/investigation-agent", json=payload)
    assert response.status_code == 422
    assert "private_secret_field" not in response.text


def test_live_missing_key_retains_submitted_evidence(client, monkeypatch):
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "")
    response = client.post("/analysis/investigation-agent", json={
        "mode": "live", "claim": "The training lasts 150 minutes.", "allow_external_search": True,
        "passages": ["The training lasts 150 minutes."]})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    report = response.json()
    assert report["stop_reason"] == "provider_unconfigured"
    assert report["parts"][0]["state"] == "support_candidates_only"
    assert all(q["status"] == "provider_unavailable" for q in report["trace"])


def test_live_provider_failure_partial_results_and_no_passage_leak(client, monkeypatch):
    calls = []
    async def provider(query, part, round_number, page, limit):
        calls.append((query, part, round_number))
        if part == 1 and round_number == 1:
            return [{"text": "The training lasts 150 minutes.", "publisher": "Publisher", "url": "https://example.org/news?id=1", "field": "description"}]
        if part == 1:
            return [{"text": "The training lasts 120 minutes.", "url": "javascript:alert(1)", "field": "description"}]
        if round_number == 1:
            raise httpx.ConnectError("private-api-key")
        return []
    monkeypatch.setattr(agent, "newsapi_provider", provider)
    result = client.post("/analysis/investigation-agent", json={
        "mode": "live", "allow_external_search": True,
        "claim": "The training lasts 150 minutes.; The library will be closed.",
        "passages": ["Confidential pasted evidence"]})
    assert result.status_code == 200
    report = result.json()
    assert len(calls) == 4
    assert all("Confidential" not in q for q, _, _ in calls)
    assert "private-api-key" not in result.text
    assert report["parts"][0]["state"] == "conflicting_candidates"
    assert [q["status"] for q in report["trace"]] == ["completed", "provider_error", "completed", "no_usable_results"]
    assert report["evidence"][1]["observations"][0]["url"] == "https://example.org/news?id=1"
    assert report["evidence"][2]["observations"][0]["url"] is None


def test_budget_query_limit_and_duplicate_observations():
    calls = []
    async def noisy(query, part, round_number, page, limit):
        calls.append(query)
        return [{"text": f"Distinct {part} {round_number} {i}"} for i in range(10)]
    report = asyncio.run(agent.investigate("live", ";".join(["x" * 499] * 4), ["duplicate", " DUPLICATE "], noisy))
    assert len(calls) == 8 and all(len(q) <= 500 for q in calls)
    assert report["coverage"]["unique_passages"] == 17
    assert len(report["evidence"][0]["observations"]) == 2
    assert all(q["returned"] <= q["candidate_limit"] and q["selected_observations"] == 2 for q in report["trace"])
    assert any(q["query_truncated"] for q in report["trace"])


def test_timeout_does_not_become_no_results(monkeypatch):
    monkeypatch.setattr(agent, "QUERY_TIMEOUT", 0.001)
    async def slow(*args):
        await asyncio.sleep(1)
        return []
    report = asyncio.run(agent.investigate("live", "One claim.", provider=slow))
    assert [q["status"] for q in report["trace"]] == ["timed_out", "timed_out"]
    assert report["parts"][0]["state"] == "insufficient"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///tmp/a", "https://user:pass@example.org", "https://example.org:1234/a", "https://bad\\host", "https://bad host"])
def test_unsafe_metadata_links(url):
    assert agent.clean_url(url) is None


def test_actual_adapter_shapes_snippets_and_fixed_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "fake-key")
    async def handler(request):
        assert request.url.host == "newsapi.org"
        assert request.url.path == "/v2/everything"
        assert request.url.params["q"] == "training"
        assert request.url.params["pageSize"] == "2"
        assert request.headers["X-Api-Key"] == "fake-key"
        assert "fake-key" not in str(request.url)
        return httpx.Response(200, json={"status": "ok", "articles": [
            {"title": "Different title", "description": "The training lasts 150 minutes.",
             "source": {"name": "Example"}, "url": "https://example.org/a"},
            {"title": "x" * 2500, "description": ""},
            {"title": "Over budget"},
        ]})
    real_client = httpx.AsyncClient
    def client(**kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        return real_client(transport=httpx.MockTransport(handler), **kwargs)
    monkeypatch.setattr(agent.httpx, "AsyncClient", client)
    results = asyncio.run(agent.newsapi_provider("training", 1, 1))
    assert len(results) == 1
    assert results[0]["text"] == "The training lasts 150 minutes."
    assert results[0]["field"] == "description"


def test_adapter_response_size_limit(monkeypatch):
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "fake-key")
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=b"x" * (agent.MAX_PROVIDER_BYTES + 1)))
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    with pytest.raises(ValueError, match="exceeds limit"):
        asyncio.run(agent.newsapi_provider("training", 1, 1))


def test_agent_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ANALYSIS_PER_WINDOW", 1)
    assert client.post("/analysis/investigation-agent", json={"mode": "demo"}).status_code == 200
    assert client.post("/analysis/investigation-agent", json={"mode": "demo"}).status_code == 429


def test_provider_rejection_stops_remaining_queries():
    calls = []
    async def limited(*args):
        calls.append(args)
        raise agent.ProviderBlocked
    report = asyncio.run(agent.investigate("live", "One claim.; Another claim.", provider=limited))
    assert len(calls) == 1
    assert report["coverage"]["queries_attempted"] == 1
    assert report["stop_reason"] == "provider_rejected_or_quota"
    assert [q["status"] for q in report["trace"]] == ["provider_blocked"] + ["provider_blocked_skipped"] * 3


@pytest.mark.parametrize("status", [401, 403, 429])
def test_actual_adapter_rejection(monkeypatch, status):
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "fake-key")
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(status))
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    with pytest.raises(agent.ProviderBlocked):
        asyncio.run(agent.newsapi_provider("training", 1, 1))

def test_unaligned_first_search_continues_neutral_ranking():
    calls = []
    async def provider(query, part, round_number, page, limit):
        calls.append((query, page, limit))
        return [{"text": f"Unrelated passage page {page} item {i}"} for i in range(limit)]
    report = asyncio.run(agent.investigate("live", "The road closes tomorrow.", provider=provider))
    assert calls == [("The road closes tomorrow", 1, 2), ("The road closes tomorrow", 2, 2)]
    assert report["trace"][1]["strategy"] == "neutral_continuation"
    assert report["trace"][1]["new_passages"] == 2
    assert report["coverage"]["unique_passages"] == 4
    assert report["parts"][0]["state"] == "insufficient"


def test_directional_followup_prefers_distinct_novel_snippets():
    first = "The training lasts 150 minutes."
    second = "The training lasts 120 minutes."
    calls = []
    async def provider(query, part, round_number, page, limit):
        calls.append((query, page, limit))
        if round_number == 1:
            return [{"text": first}, {"text": "Unrelated notice"}]
        return [{"text": first}, {"text": second}, {"text": second.upper()}, {"text": "Another source statement."}]
    report = asyncio.run(agent.investigate("live", first, provider=provider))
    assert "correction" in calls[1][0] and calls[1][1:] == (1, 4)
    assert report["trace"][1]["returned"] == 4
    assert report["trace"][1]["new_passages"] == 2
    assert report["trace"][1]["selected_observations"] == 2
    assert [item["text"] for item in report["evidence"]] == [first, "Unrelated notice", second, "Another source statement."]
    assert report["parts"][0]["state"] == "conflicting_candidates"


def test_no_initial_results_get_adaptive_query_not_next_page():
    calls = []
    async def provider(query, part, round_number, page, limit):
        calls.append((query, page, limit))
        return []
    report = asyncio.run(agent.investigate("live", "The library will close.", provider=provider))
    assert calls[1][1:] == (1, 4)
    assert "notice OR records OR evidence" in calls[1][0]
    assert report["trace"][1]["new_passages"] == 0


def test_repeats_are_retained_if_no_novel_candidates():
    async def provider(query, part, round_number, page, limit):
        return [{"text": "The training lasts 150 minutes.", "publisher": f"Publication {round_number}"}]
    report = asyncio.run(agent.investigate("live", "The training lasts 150 minutes.", provider=provider))
    assert report["trace"][1]["new_passages"] == 0
    assert report["trace"][1]["selected_observations"] == 1
    assert len(report["evidence"][0]["observations"]) == 2


def test_newsapi_pagination_and_followup_limit(monkeypatch):
    monkeypatch.setattr(settings, "NEWSAPI_KEY", "fake-key")
    requests = []
    def handler(request):
        requests.append((request.url.params["page"], request.url.params["pageSize"]))
        return httpx.Response(200, json={"status": "ok", "articles": [{"title": f"Notice {i}"} for i in range(8)]})
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(agent.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    assert len(asyncio.run(agent.newsapi_provider("training", 1, 2, 2, 2))) == 2
    assert len(asyncio.run(agent.newsapi_provider("training", 1, 2, 1, 4))) == 4
    assert requests == [("2", "2"), ("1", "4")]
    with pytest.raises(ValueError):
        asyncio.run(agent.newsapi_provider("training", 1, 2, 2, 4))


def test_legacy_replay_cannot_be_used_with_default_live_provider():
    with pytest.raises(ValueError):
        asyncio.run(agent.investigate("live", "One claim.", replay_legacy=True))


@pytest.mark.parametrize("passage", ["\ud800", "\udfff", "before\x00after"])
def test_malformed_passage_fails_closed_before_investigation(client, monkeypatch, passage):
    import json
    monkeypatch.setattr(agent, "newsapi_provider", forbidden)
    payload = json.dumps({"mode": "submitted", "claim": "QA fixture", "passages": [passage]})
    response = client.post("/analysis/investigation-agent", content=payload,
                           headers={"Content-Type": "application/json", "Origin": "http://localhost:5173"})
    assert response.status_code == 422
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"


def test_malformed_provider_strings_cannot_poison_valid_results(client, monkeypatch):
    async def provider(*args):
        return [
            {"text": "\ud800", "publisher": "invalid"},
            {"text": "The training lasts 150 minutes.", "publisher": "\udfff",
             "title": "bad\x00title", "published_at": "\ud800", "url": "https://example.org/\ud800", "field": []},
        ]
    monkeypatch.setattr(agent, "newsapi_provider", provider)
    r = client.post("/analysis/investigation-agent", json={"mode": "live",
                    "claim": "The training lasts 150 minutes.", "allow_external_search": True})
    assert r.status_code == 200
    report = r.json()
    assert report["coverage"]["unique_passages"] == 1
    assert report["parts"][0]["state"] == "support_candidates_only"
    for item in report["evidence"][0]["observations"]:
        assert all(item[k] is None for k in ("publisher", "title", "published_at", "url"))
        assert item["field"] == "unknown"
