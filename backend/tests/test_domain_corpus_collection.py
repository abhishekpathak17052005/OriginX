"""Synthetic fixtures for workflow tests only; never real annotations."""
import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_release_corpus as intake
import prepare_domain_candidates as pilot
import prepare_public_practice as practice
import review_release_corpus as review


def candidate_case(key, *, partition="train_candidate", location="IN", answer_type="Extractive"):
    return {"case_id": "averitec-train-" + key, "case_group_id": "group-" + key,
            "research_partition": partition, "claim": "Unit test claim " + key,
            "claim_date": "1-1-2026", "location_iso_as_supplied": location,
            "original_claim_url": "https://example.invalid/claim/" + key,
            "cached_original_claim_url": None, "fact_checking_article_url": "https://example.invalid/article/" + key,
            "case_verdict": "Refuted",
            "questions": [{"question": "Synthetic question?", "answers": [
                {"answer": "Synthetic unit test extractive answer, deliberately not real evidence. " + key * 10,
                 "answer_type": answer_type, "source_url": "https://example.invalid/source/" + key,
                 "cached_source_url": None}]}]}


def draft(key="one", lang="en", split="heldout"):
    return {"id": key, "event_id": "event-" + key, "family_id": "family-" + key,
            "language": lang, "split": split, "premise": "Synthetic premise " + key,
            "hypothesis": "Synthetic claim " + key, "claim_url": "https://example.invalid/claim/" + key,
            "evidence_urls": ["https://example.invalid/evidence/" + key], "observed_date": "2026-01-01",
            "rights_reference": "fixture", "reviews": [], "adjudication": None}


def assignments():
    return {lang: [f"{lang}-one", f"{lang}-two", f"{lang}-three"] for lang in intake.LANGUAGES}


def make_session(tmp_path):
    c, e = tmp_path/"corpus", tmp_path/"exposure"
    c.write_text(""); e.write_text("")
    return review.new_session(c,e,assignments()), c, e


def opinion(who, relation="entailment", *, fidelity="verified", date="2026-01-02"):
    return {"reviewer_id":who,"relation":relation,"source_fidelity":fidelity,
            "language_fidelity":"verified","independent":True,"reviewed_date":date,
            "rationale":"Synthetic unit test rationale only."}


def fill(packets, relation="entailment"):
    return [{**p, "responses":{t["task_id"]:opinion(who,relation) for t in p["tasks"]}}
            for who,p in packets.items()]


def test_public_candidates_never_gold_or_release():
    a = candidate_case("a")
    same_group = candidate_case("b")
    same_group["case_group_id"] = a["case_group_id"]
    rows = pilot.candidates([a,same_group,candidate_case("c",partition="development_diagnostic"),
                             candidate_case("d",answer_type="Abstractive")])
    assert len(rows)==1
    r=rows[0]
    assert r["pair_relation"] is None and r["eligible_for_private_release"] is False
    assert "case_verdict" not in r and r["source_rights_status"]=="not_independently_checked"
    with pytest.raises(ValueError):
        intake.validate_row(r)


def test_inventory_includes_quarantine_and_claim_markers():
    a=candidate_case("a",partition="quarantine")
    b=candidate_case("b",partition="development_diagnostic",answer_type="Abstractive")
    rows,skipped=pilot.exposure_inventory([a,b])
    assert not skipped and len(rows)==4
    assert sum(r["id"].endswith("-claim") for r in rows)==2
    assert all(intake.exposure_record(r)==r for r in rows)


def test_pinned_inventory_rejects_missing_and_tampered(monkeypatch):
    rows,_=pilot.exposure_inventory([candidate_case("a")])
    monkeypatch.setattr(intake,"PUBLIC_EXPOSURE_ROWS",len(rows))
    monkeypatch.setattr(intake,"PUBLIC_EXPOSURE_DIGEST",intake.digest(sorted(rows,key=lambda r:r["id"])))
    assert intake.public_exposure_complete(rows[::-1])
    assert not intake.public_exposure_complete(rows[:1])
    changed=copy.deepcopy(rows);changed[0]["premise"]="Changed"
    assert not intake.public_exposure_complete(changed)
    report,_=intake.audit([],[])
    assert "missing_or_modified_pinned_averitec_exposure" in report["blockers"]
    report,_=intake.audit([],rows)
    assert report["pinned_averitec_exposure_complete"] is True


def test_packets_are_blind_and_distinct(tmp_path):
    session,_,_=make_session(tmp_path)
    en,hi=draft("one"),draft("two","hi")
    hi.update(family_id=en["family_id"],event_id=en["event_id"])
    expected,index=review.packets(session,[en,hi])
    assert len(expected)==4 and len(index)==4
    for p in expected.values():
        assert not ({"secret","assignments","corpus_sha256","exposure_sha256"} & p.keys())
        assert not p["responses"]
        for task in p["tasks"]:
            assert not ({"id","split","event_id","family_id","rights_reference","reviews","adjudication","label"} & task.keys())
            if task["language"]=="hi":
                assert task["english_reference"]["premise"]==en["premise"]
    assert expected["en-one"]["tasks"][0]["task_id"]!=expected["en-two"]["tasks"][0]["task_id"]


def test_packet_tampering_cross_reviewer_and_missing(tmp_path):
    session,_,_=make_session(tmp_path)
    rows=[draft()]
    expected,index=review.packets(session,rows)
    filled=fill(expected)
    bad=copy.deepcopy(filled)
    bad[0]["tasks"][0]["premise"]="Modified fixture"
    with pytest.raises(ValueError,match="changed"):
        review.ingest(bad,expected,index)
    bad=copy.deepcopy(filled)
    token=next(iter(bad[0]["responses"]))
    bad[0]["responses"][token]["reviewer_id"]="en-two"
    with pytest.raises(ValueError,match="opinion"):
        review.ingest(bad,expected,index)
    bad=copy.deepcopy(filled)
    bad[0]["responses"][token]["reviewed_date"]="2025-12-31"
    with pytest.raises(ValueError,match="predates"):
        review.ingest(bad,expected,index)
    with pytest.raises(ValueError,match="missing"):
        review.assemble(rows,session,filled[:1],[])
    with pytest.raises(ValueError,match="duplicate"):
        review.ingest(filled+[filled[0]],expected,index)


def test_consensus_exports_only_reviewed_schema(tmp_path):
    session,_,_=make_session(tmp_path)
    rows=[draft()]
    expected,_=review.packets(session,rows)
    final,summary=review.assemble(rows,session,fill(expected),[])
    assert summary["resolved_rows"]==1 and summary["contested_rows"]==0
    assert intake.validate_row(final[0])=="entailment"
    assert set(final[0])==intake.ROW_FIELDS


def test_adjudication_binds_exact_first_pass_and_anonymizes(tmp_path):
    session,_,_=make_session(tmp_path)
    rows=[draft()]
    expected,_=review.packets(session,rows)
    first=fill(expected)
    first[1]["responses"][next(iter(first[1]["responses"]))]["relation"]="neutral"
    _,contested,missing=review.completed_first_pass(rows,session,first)
    assert not missing and len(contested)==1
    adjudication,_=review.packets(session,rows,first_pass=contested)
    task=adjudication["en-three"]["tasks"][0]
    assert all("reviewer_id" not in v for v in task["first_pass"])
    adjud=fill(adjudication,"contradiction")
    result,summary=review.assemble(rows,session,first,adjud)
    assert intake.validate_row(result[0])=="contradiction" and summary["unresolved_rows"]==0
    changed=copy.deepcopy(first)
    changed[0]["responses"][next(iter(changed[0]["responses"]))]["rationale"]="Altered synthetic first-pass rationale."
    with pytest.raises(ValueError,match="changed"):
        review.assemble(rows,session,changed,adjud)
    result,summary=review.assemble(rows,session,first,[])
    assert summary["unresolved_rows"]==1 and intake.validate_row(result[0]) is None
    uncertain=copy.deepcopy(adjud)
    uncertain[0]["responses"][next(iter(uncertain[0]["responses"]))]["source_fidelity"]="uncertain"
    _,summary=review.assemble(rows,session,first,uncertain)
    assert summary["unresolved_rows"]==1


def test_session_drift_and_distinct_reviewers(tmp_path):
    session,c,e=make_session(tmp_path)
    review.verify_session(session,c,e)
    e.write_text("changed")
    with pytest.raises(ValueError,match="differ"):
        review.verify_session(session,c,e)
    bad=assignments();bad["hi"][2]=bad["hi"][0]
    with pytest.raises(ValueError,match="distinct"):
        review.validate_assignments(bad)


def test_private_rating_files_and_actual_snapshots(tmp_path):
    packet=tmp_path/"duplicate.json"
    packet.write_text('{"a":1,"a":2}')
    with pytest.raises(ValueError,match="Duplicate"):
        review.read_json(packet)
    data=intake.ROOT/"frontend/src/app/data"
    public=json.loads((data/"domainSourcePilotReport.json").read_text())
    audit=json.loads((data/"domainReleaseIntakeReport.json").read_text())
    assert public["pilot"]["candidate_rows"]==591 and public["pilot"]["gold_pair_labels"]==0
    assert public["exposure"]["rows"]==intake.PUBLIC_EXPOSURE_ROWS
    assert audit["pinned_averitec_exposure_complete"] is True
    assert audit["declared_exposure_rows"]==intake.PUBLIC_EXPOSURE_ROWS
    assert audit["status"]=="blocked" and audit["self_attested_reviewed_rows"]==0


def test_practice_packet_is_not_release_compatible(tmp_path):
    local = pilot.candidates([candidate_case("a")])
    packet = practice.build_packet(local, "test-person", 0, 20)
    assert packet["format"] == practice.FORMAT and packet["stage"] == "practice"
    assert packet["tasks"][0]["observed_date_as_supplied"] == "1-1-2026"
    session,_,_=make_session(tmp_path)
    expected,index = review.packets(session,[draft()])
    with pytest.raises(ValueError,match="Unknown"):
        review.ingest([packet],expected,index)
    with pytest.raises(ValueError,match="offset"):
        practice.build_packet(local,"test-person",1,20)
