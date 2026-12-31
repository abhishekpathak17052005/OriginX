# Phase 6 — Demo readiness and deployment hardening

## Three-minute demonstration

1. Start the backend and frontend using the README quick start. Keep `ORIGINX_SHARED_DEMO_HISTORY=false` and open `/demo`. Run the fictional investigation. No API keys, downloaded model or database are required.
2. Inspect Evidence: compare support/challenge passage cues and shared-provenance groups instead of treating copied stories as independent evidence.
3. Open Narrative: inspect the changed duration (2 to 24 hours) and recorded parent references separately from similarity links. Do not call the earliest observation the true origin.
4. Open Risk replay: move from watch to review-now windows. The conditional forecast's fictional MAE is 4.00 versus 3.75 for persistence — it does not outperform the baseline.
5. Open Media: compare the generated notices and difference map.
6. Open Source trail (Phase 8): inspect the fictional notice, matching reprint, altered-duration story, unresolved date and exact passage offsets. Export the fictional report. These five datasets share a scenario, not a proven chain of custody.

## Reproducible checks

From backend, using development dependencies:

```bash
python -m pytest -q
python scripts/verify_demo.py --iterations 10
```

The smoke script runs sequential in-process HTTP requests, checks fixed invariants, and prints median and nearest-rank p95 elapsed time and response size. It is not a load test, deployed network latency, model-accuracy test or evidence of real-world predictive skill. CI runs a three-iteration smoke alongside the backend tests and frontend build.

## Hardening and safe deployment

- Request limits: 1 MiB general mutable requests, 6 MiB selected event analysis requests, format-specific OCR/media caps; 15-second body receive budget and four simultaneous analysis/data operations per process. Media compares up to two images of 6 MiB each. The decoder allows still PNG, JPEG and WebP, up to 12 megapixels. OCR normalizes and re-encodes metadata-stripped JPEG (max side 2048 px) before sending to Gemini. HEIC/HEIF and animation are not supported.
- Rate limits use the ASGI client peer rather than client-supplied forwarding headers. Buckets are bounded and expire, with per-process scope. Responses carry request IDs and no-store, nosniff and no-referrer headers for handled responses. Validation errors omit raw input and bound the number of returned issues.
- Configure exact trusted frontend origins with `BACKEND_CORS_ORIGINS`. Configure `VITE_API_BASE_URL` in the frontend build; it is public configuration, not a secret. Serve the built frontend over HTTPS with SPA fallback to index.html for paths such as /demo.
- For direct local testing or a trusted direct ingress, use:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-proxy-headers
```

  Behind a trusted reverse proxy, use only the actual trusted proxy addresses or networks in Uvicorn's forwarded-allow-ips configuration, and ensure the proxy overwrites untrusted forwarding headers. Otherwise clients behind the proxy share its peer-based limits. Never blindly trust every forwarding source.
- `GET /health` is liveness; `GET /health/capabilities` reports configuration presence, not provider connectivity or production readiness. Keep optional keys blank if unavailable. Only explicitly authorized live integrations should be exercised. No raw provider secrets belong in the frontend.
- Keep private mode. Shared history is only for a dedicated fictional demo database; it is not multi-tenant user storage. Deployment and live provider/model smoke tests must be performed separately.
- Before public production: upgrade the Phase 9 opt-in local private-case pilot to reviewed production-grade identity and durable storage, scheduled retention cleanup, a distributed quota/limiter and observability, ingress limits and worker resource isolation for native image decoding, provider cost budgets, operational incident response, real labeled multilingual evaluation and authorized live sources. Run browser E2E and deployed load/security tests. This phase is a local hardening milestone, not a production security certification.
