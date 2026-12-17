"""Snapshot the W2 corpus: public DigitalOcean docs pages for a fixed product list.

Writes workloads/w2/corpus/docs/<doc_id>.md (gitignored: the docs licence is unconfirmed)
and workloads/w2/corpus/manifest.json (committed: doc_id, source URL, lastmod, sha256, bytes).

  python -m scripts.snapshot_w2_corpus            # fetch and write manifest
  python -m scripts.snapshot_w2_corpus --verify   # check local files against the manifest
"""
import argparse, hashlib, json, re, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "workloads/w2/corpus"
DOCS = CORPUS / "docs"
MANIFEST = CORPUS / "manifest.json"
INDEX_URL = "https://docs.digitalocean.com/llms-index.json"
UA = {"User-Agent": "agentloop-latency-snapshot/1.0"}
PRODUCTS = ["Knowledge Bases", "Inference", "Droplets", "Spaces Object Storage",
            "Volumes Block Storage", "Container Registry"]


def doc_id(url):
    path = url.replace("https://docs.digitalocean.com/", "").strip("/")
    return path.removeprefix("products/").replace("/", "--")


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()


def clean(text):
    # drop the per-page "For AI agents" note, which is identical on every page
    return re.sub(r"\n> \*\*For AI agents:\*\*[^\n]*\n", "\n", text, count=1)


def snapshot():
    index = json.loads(get(INDEX_URL))
    pages = [p for p in index if p.get("product") in PRODUCTS and "/reference/api/" not in p["url"]]
    DOCS.mkdir(parents=True, exist_ok=True)
    entries = []
    for p in sorted(pages, key=lambda p: p["url"]):
        text = clean(get(p["markdown_url"]).decode("utf-8"))
        did = doc_id(p["url"])
        b = text.encode("utf-8")
        (DOCS / f"{did}.md").write_bytes(b)
        entries.append({"doc_id": did, "title": p.get("title"), "product": p["product"], "url": p["url"],
                        "lastmod": p.get("lastmod"), "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)})
        time.sleep(0.25)
    MANIFEST.write_text(json.dumps({
        "snapshot_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_index": INDEX_URL, "products": PRODUCTS, "excluded": "/reference/api/ pages",
        "n_docs": len(entries), "total_bytes": sum(e["bytes"] for e in entries), "docs": entries}, indent=1))
    print(f"{len(entries)} docs, {sum(e['bytes'] for e in entries)} bytes -> {MANIFEST}")


def verify():
    m = json.loads(MANIFEST.read_text())
    bad = [e["doc_id"] for e in m["docs"]
           if not (DOCS / f"{e['doc_id']}.md").exists()
           or hashlib.sha256((DOCS / f"{e['doc_id']}.md").read_bytes()).hexdigest() != e["sha256"]]
    print(f"{m['n_docs']} docs in manifest; {len(bad)} missing or changed")
    for b in bad[:20]:
        print("  ", b)
    return not bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    sys.exit(0 if verify() else 1) if a.verify else snapshot()
