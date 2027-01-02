"""Real HTTP lifecycle using five temporary analyst accounts and fictional judgments."""
import secrets
import tempfile
from pathlib import Path

from verify_investigation_http import QA,local_server

ROOT="/cases/reviews"


def verify():
    with tempfile.TemporaryDirectory(prefix="originx-human-review-") as temp:
        with local_server(Path(temp)/"qa.sqlite") as (client,store,users):
            for name in ("qa-b","qa-adj","qa-outsider"):
                users[name]=secrets.token_urlsafe(24)
                store.provision_user(name,users[name])
            qa=QA(client)
            headers={}
            for name,password in users.items():
                result=qa.call("sign_in","POST","/cases/session/login",json={"username":name,"password":password})
                headers[name]={"Authorization":"Bearer "+result["access_token"]}
            owner,first,second,adjud,outsider=(headers[n] for n in ("qa-first","qa-second","qa-b","qa-adj","qa-outsider"))
            claim="The road will be closed for 2 hours tomorrow for maintenance."
            case=qa.call("create_case","POST","/cases",expected=201,headers=owner,
                        json={"title":"Fictional review fixture","claim":claim,"authorized":True,"retention_days":7})
            for text in (claim,"The road will be closed for 3 hours tomorrow for maintenance."):
                case=qa.call("save_evidence","POST",f"/cases/{case['id']}/documents",expected=201,headers=owner,
                            json={"version":case["version"],"authorized":True,"document":{"body":text,"publisher":"Fictional source"}})
            tasks=[]
            for doc in case["documents"]:
                task=qa.call("assign","POST",ROOT+"/tasks",expected=201,headers=owner,json={
                    "case_id":case["id"],"case_version":case["version"],"document_id":doc["id"],
                    "start":0,"end":len(doc["document"]["body"]),"language":"en","reviewer_a":"qa-second","reviewer_b":"qa-b",
                    "adjudicator":"qa-adj","authorized":True})
                tasks.append(task)
            def read(task,header,expected=200):
                return qa.call("task_read","GET",ROOT+"/tasks/"+task["id"],expected=expected,headers=header)
            def judge(task,header,relation,expected=200,decision=None):
                judgment={"relation":relation,"source_fidelity":"verified","language_fidelity":"verified","clarity":"clear",
                          "dimensions":{"entity":"aligned","date":"aligned","number":"aligned","quotation":"not_applicable"},
                          "rationale":"Fictional automated QA fixture; no human annotation.","independent":True}
                if decision:judgment["decision"]=decision
                return qa.call("submit","POST",ROOT+"/tasks/"+task["id"]+("/adjudicate" if decision else "/first-pass"),
                    expected=expected,headers=header,json={"snapshot_sha256":task["snapshot_sha256"],"judgment":judgment})
            for t in tasks:
                assert read(t,adjud)["snapshot"] is None
                read(t,outsider,404)
                assert read(t,first)["first_pass"]==[]
            assert qa.call("queue","GET",ROOT+"/tasks",headers=outsider)["items"]==[]
            for t in tasks:
                label="entailment" if t["snapshot"]["passage"]==claim else "contradiction"
                judge(t,first,label)
                assert read(t,second)["first_pass"]==[]
                judge(t,first,label,409)
                judge(t,second,"entailment")
            consensus=next(t for t in tasks if t["snapshot"]["passage"]==claim)
            disagreement=next(t for t in tasks if t["snapshot"]["passage"]!=claim)
            assert read(consensus,owner)["state"]=="consensus_retain"
            conflict=read(disagreement,adjud)
            assert conflict["state"]=="needs_adjudication" and len(conflict["first_pass"])==2
            qa.call("blocked_export","GET",ROOT+"/export/"+case["id"],expected=409,headers=owner)
            qa.call("owner_isolation","GET",ROOT+"/metrics/"+case["id"],expected=404,headers=second)
            judge(disagreement,adjud,"contradiction",decision="retain")
            exported=qa.call("export","GET",ROOT+"/export/"+case["id"],headers=owner)
            assert exported["status"]=="self_attested_candidates_not_promoted" and len(exported["candidates"])==2
            metrics=exported["metrics"]
            assert metrics["paired"]==2 and metrics["relation_agreement"]==0.5
            assert metrics["rule_comparison"]["correct_directional"]==2
            qa.call("delete_case","DELETE","/cases/"+case["id"],headers=owner,json={"version":case["version"]})
            for t in tasks:read(t,first,404)
            print(f"Verified {len(qa.ids)} real HTTP responses: {dict(qa.status)}; 5 temporary accounts, 2 fictional assignments, 4 first passes and 1 adjudication. Zero actual human labels.")


if __name__=="__main__":
    verify()
