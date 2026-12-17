"""Create (or tear down) the W2 knowledge base in the co-located region.

  python -m scripts.setup_w2_kb create --project <name>   # upload corpus, create KB (+ new OpenSearch DB)
  python -m scripts.setup_w2_kb status                    # indexing status
  python -m scripts.setup_w2_kb destroy                   # delete the KB and the OpenSearch DB it created

Resource IDs are written to internal/w2/kb.json (gitignored), never to config/.
Needs DIGITALOCEAN_TOKEN in the environment.
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "internal/w2/kb.json"
DOCS = ROOT / "workloads/w2/corpus/docs"
MANIFEST = ROOT / "workloads/w2/corpus/manifest.json"
API = "https://api.digitalocean.com"


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["DIGITALOCEAN_TOKEN"],
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read()
            return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} -> HTTP {e.code}: {e.read()[:500].decode(errors='replace')}")


def cfg():
    return yaml.safe_load((ROOT / "config/run.yaml").read_text())["W2"]["kb"]


def project_id(name):
    for p in api("GET", "/v2/projects?per_page=200")["projects"]:
        if p["name"] == name:
            return p["id"]
    sys.exit(f"project {name!r} not found")


def model_uuid(name):
    for m in api("GET", "/v2/gen-ai/models?usecases=MODEL_USECASE_KNOWLEDGEBASE&per_page=50")["models"]:
        if m["name"] == name:
            return m["uuid"]
    sys.exit(f"embeddings model {name!r} not found")


def upload_files(entries):
    out = []
    for i in range(0, len(entries), 50):
        batch = entries[i:i + 50]
        files = [{"file_name": f"{e['doc_id']}.md", "file_size": str(e["bytes"])} for e in batch]
        r = api("POST", "/v2/gen-ai/knowledge_bases/data_sources/file_upload_presigned_urls", {"files": files})
        by_name = {u["original_file_name"]: u for u in r["uploads"]}
        for e in batch:
            u = by_name[f"{e['doc_id']}.md"]
            data = (DOCS / f"{e['doc_id']}.md").read_bytes()
            put = urllib.request.Request(u["presigned_url"], data=data, method="PUT")
            urllib.request.urlopen(put, timeout=60).read()
            out.append({"original_file_name": u["original_file_name"], "stored_object_key": u["object_key"],
                        "size_in_bytes": str(len(data))})
        print(f"uploaded {len(out)}/{len(entries)}", flush=True)
    return out


def create(project):
    if STATE.exists():
        sys.exit(f"{STATE} exists; destroy first")
    c = cfg()
    entries = json.loads(MANIFEST.read_text())["docs"]
    pid, emb = project_id(project), model_uuid(c["embeddings_model"])   # fail before uploading
    uploads = upload_files(entries)
    ds = [{"file_upload_data_source": u, "chunking_algorithm": c["chunking_algorithm"],
           "chunking_options": {"max_chunk_size": c["max_chunk_size"]}} for u in uploads]
    body = {"name": c["name"], "embedding_model_uuid": emb,
            "project_id": pid, "region": c["region"], "tags": c["tags"], "datasources": ds}
    r = api("POST", "/v2/gen-ai/knowledge_bases", body)
    kb = r.get("knowledge_base", r)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"kb_uuid": kb["uuid"], "database_id": kb.get("database_id"),
                                 "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                 "n_datasources": len(ds)}, indent=1))
    print("created KB; state in", STATE)


def status():
    s = json.loads(STATE.read_text())
    kb = api("GET", f"/v2/gen-ai/knowledge_bases/{s['kb_uuid']}")
    k = kb.get("knowledge_base", kb)
    if k.get("database_id") and not s.get("database_id"):
        s["database_id"] = k["database_id"]; STATE.write_text(json.dumps(s, indent=1))
    job = k.get("last_indexing_job") or {}
    print(json.dumps({"database_status": kb.get("database_status"), "region": k.get("region"),
                      "job_status": job.get("status"), "phase": job.get("phase"),
                      "completed_datasources": job.get("completed_datasources"),
                      "total_datasources": job.get("total_datasources"),
                      "tokens": job.get("tokens"), "total_items_indexed": job.get("total_items_indexed"),
                      "total_items_failed": job.get("total_items_failed"),
                      "total_items_skipped": job.get("total_items_skipped")}, indent=1))


def destroy():
    s = json.loads(STATE.read_text())
    api("DELETE", f"/v2/gen-ai/knowledge_bases/{s['kb_uuid']}")
    print("KB deleted")
    if s.get("database_id"):
        api("DELETE", f"/v2/databases/{s['database_id']}")
        print("OpenSearch DB deleted")
    STATE.rename(STATE.with_suffix(".destroyed.json"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["create", "status", "destroy"])
    ap.add_argument("--project")
    a = ap.parse_args()
    {"create": lambda: create(a.project), "status": status, "destroy": destroy}[a.cmd]()
