"""Key-free local HTTP-contract smoke/latency sample; not a load or accuracy test."""
from argparse import ArgumentParser
import math
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["ORIGINX_SHARED_DEMO_HISTORY"] = "false"

from fastapi.testclient import TestClient
from app.main import app

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=10, choices=range(1, 31))
    args = parser.parse_args()
    times, sizes = [], []
    with TestClient(app) as client:
        assert client.get("/health/capabilities").json()["history_mode"] == "private"
        for _ in range(args.iterations):
            start = perf_counter()
            response = client.post("/analysis/demo-case", json={"mode": "synthetic"})
            response.raise_for_status()
            data = response.json()
            times.append((perf_counter() - start) * 1000)
            sizes.append(len(response.content))
            assert data["provenance"] == "synthetic"
            assert all(data[k]["provenance"] == "synthetic" for k in ("evidence", "narrative", "risk", "media"))
            assert data["evidence"]["review"]["state"] == "conflicting_cues"
            assert data["narrative"]["coverage"]["recorded_parent_links"] == 5
            assert sum(w["state"] == "review_now" for w in data["risk"]["windows"]) == 2
            assert data["risk"]["backtest"]["projection_mae"] == 4
            assert data["risk"]["backtest"]["persistence_mae"] == 3.75
            assert data["media"]["comparison"]["relation"] == "visual_similarity_candidate"
            assert data["source_trail"]["mode"] == "synthetic"
            assert data["source_trail"]["coverage"]["documents"] == 4
            assert len(data["source_trail"]["reference_edges"]) == 2
            assert len(data["source_trail"]["earliest_candidates"]) == 2
    p95 = sorted(times)[math.ceil(len(times) * .95) - 1]
    print(f"PASS: {len(times)} sequential in-process demo HTTP requests")
    print(f"Median {median(times):.1f} ms; nearest-rank p95 {p95:.1f} ms; largest response {max(sizes):,} bytes")
    print("Fictional fixtures only; excludes network, external models/providers and browser rendering.")

if __name__ == "__main__":
    main()
