"""Real loopback HTTP checks against the isolated Phase 22 QA server."""
import argparse
from pathlib import Path
import tempfile

from verify_investigation_http import QA, local_server, public_sample

ENDPOINT = "/analysis/evidence-context"


def verify(path):
    with tempfile.TemporaryDirectory(prefix="originx-evidence-context-") as temp:
        with local_server(Path(temp) / "qa.sqlite") as (client, _store, _users):
            from app.services.contextual_reasoning import contextual_pair
            qa = QA(client)
            selected, _, _ = public_sample(path)
            for row in selected:
                claim, passage, question = row["claim"], row["candidate_passage"], row["upstream_question"]
                request = {"claim": claim, "records": [{"passage": passage, "question": question}]}
                result = qa.call("public_context", "POST", ENDPOINT, json=request)
                assert result["records"][0]["passage"] == passage
                assert result["records"][0]["question"] == question
                comparison = result["parts"][0]["rows"][0]
                assert comparison["relation"] == contextual_pair(claim.strip(), passage)
                for field, text in [("answer_spans",passage), ("question_spans",question)]:
                    assert all(text[s["start"]:s["end"]] == s["text"] for s in comparison[field])
            result = qa.call("question_is_not_evidence", "POST", ENDPOINT, json={
                "claim":"The training lasts 150 minutes.", "records":[{"passage":"The cafeteria opened.", "question":"The training lasts 150 minutes."}]})
            comparison = result["parts"][0]["rows"][0]
            assert comparison["match_status"] == "question_only"
            assert comparison["relation"]["label"] == "insufficient"
            for bad in [{"claim":"x","records":[{"passage":"x","verdict":"true"}]},
                        {"claim":"x","records":[{"passage":" "}]},
                        {"claim":"x","records":[{"passage":"x"}]*13}]:
                qa.call("invalid_request", "POST", ENDPOINT, expected=422, json=bad)
            qa.call("body_limit", "POST", ENDPOINT, expected=413, content=b"x"*(512*1024+1),
                    headers={"Content-Type":"application/json"})
            print(f"Verified {len(qa.ids)} real HTTP responses: {dict(qa.status)}; 24 pinned public cases.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, required=True)
    verify(parser.parse_args().pilot)
