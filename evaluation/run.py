"""Score the workflow on the test claims with the real model.

    uv run --env-file .env python evaluation/run.py

It makes a throwaway database next to the one in EVAL_DATABASE_URL (or
DATABASE_URL), uploads every test claim, assesses each one and writes a dated
report to evaluation/reports/. It needs the GEMINI_ settings and uses the free
tier: about 9 model requests for each claim. With NEO4J_URI set it replaces
everything in that graph, which the app rebuilds from PostgreSQL on its next run.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg
from sqlalchemy.engine import make_url

from evaluation.scoring import report, score

CASE_SETS = (ROOT / "evaluation" / "cases", ROOT / "evaluation" / "cases" / "links")
REPORTS = ROOT / "evaluation" / "reports"
SETTINGS = ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_EMBEDDING_MODEL")
# The free tier allows 15 requests a minute for the model in use.
SECONDS_PER_REQUEST = 4.5


def new_database(server_url: str) -> str:
    """Create an empty migrated database and return its address."""
    base = make_url(server_url)
    name = f"claimgraph_eval_{int(time.time())}"
    admin = base.set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    url = base.set(database=name).render_as_string(hide_password=False)
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        capture_output=True,
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": url},
    )
    return url


def load(folder: Path, kind: str) -> list[dict]:
    path = folder / f"{kind}.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else []


def upload(client, headers: dict, folder: Path) -> None:
    def post(path: str, **kwargs) -> None:
        for attempt in range(4):
            response = client.post(path, headers=headers, **kwargs)
            # 502 is the embedding service dropping out; nothing was stored.
            if response.status_code != 502 or attempt == 3:
                break
            time.sleep(10 * (attempt + 1))
        if response.status_code >= 300:
            sys.exit(f"{path} answered {response.status_code}: {response.text[:200]}")

    def pdf(name: str) -> tuple:
        return (name, (folder / "pdfs" / name).read_bytes(), "application/pdf")

    def fields(record: dict, *without: str) -> dict:
        return {k: str(v) for k, v in record.items() if k not in without and v is not None}

    for claimant in load(folder, "claimants"):
        post("/claimants", json=claimant)
    for policy in load(folder, "policies"):
        post("/policies", data=fields(policy, "document"), files={"file": pdf(policy["document"])})
    for claim in load(folder, "claims"):
        files = [("files", pdf(name)) for name in claim["documents"]]
        post("/claims", data=fields(claim, "documents"), files=files)


def assess(client, headers: dict, case: dict, description: str, policy_id: str) -> dict:
    from sqlalchemy import select

    from app.db.models import RunStep
    from app.db.session import SessionLocal
    from app.retrieval.embeddings import GeminiEmbedder
    from app.workflow.adapters import make_hybrid_clause_retriever

    started = time.perf_counter()
    response = client.post(f"/claims/{case['claim_id']}/runs", headers=headers)
    response.raise_for_status()
    run_id = response.json()["run_id"]
    got = client.get(f"/runs/{run_id}", headers=headers).json()
    seconds = time.perf_counter() - started

    coverage = case.get("coverage") or {}
    pages = []
    with SessionLocal() as db:
        steps = db.scalars(select(RunStep).where(RunStep.run_id == run_id)).all()
        if coverage.get("citations"):
            retrieve = make_hybrid_clause_retriever(db, GeminiEmbedder().embed_query)
            pages = [[c.file, c.page] for c in retrieve(policy_id, description)]
    return {
        "claim_id": case["claim_id"],
        "scenario": case["scenario"],
        "held_out": case.get("held_out", False),
        "expected": {
            "recommendation": case["recommendation"],
            "payable": case["payable"],
            "coverage": coverage.get("status"),
            "flags": case.get("flags", []),
            "pages": [[c["file"], c["page"]] for c in coverage.get("citations", [])],
        },
        "got": {k: got[k] for k in ("recommendation", "payable", "coverage", "flags", "reasons")},
        "pages": pages,
        "latency_s": round(seconds, 1),
        "tokens_in": sum(s.tokens_in or 0 for s in steps),
        "tokens_out": sum(s.tokens_out or 0 for s in steps),
        "tools": [s.tool for s in steps if s.tool and not s.error],
        "model_calls": 2 + sum(1 for s in steps if s.tool),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*", help="claim numbers to assess (default: all)")
    args = parser.parse_args()

    missing = [name for name in SETTINGS if not os.getenv(name, "").strip()]
    server = os.getenv("EVAL_DATABASE_URL") or os.getenv("DATABASE_URL")
    if missing or not server:
        sys.exit(f"Missing settings: {', '.join(missing) or 'DATABASE_URL'}")
    # Read now: the code may have moved on by the time a long run ends.
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], check=False,
                         capture_output=True, text=True, cwd=ROOT).stdout.strip()
    os.environ["DATABASE_URL"] = new_database(server)
    os.environ["API_BEARER_TOKEN"] = token = secrets.token_hex(16)

    from fastapi.testclient import TestClient

    from app.api.main import app

    headers = {"Authorization": f"Bearer {token}"}
    sets = [folder for folder in CASE_SETS if load(folder, "expected")]
    results = []
    with TestClient(app) as client:
        # Everything is uploaded first: links between claims need all of them.
        for folder in sets:
            upload(client, headers, folder)
        for folder in sets:
            claims = {c["id"]: c for c in load(folder, "claims")}
            for case in load(folder, "expected"):
                if args.only and case["claim_id"] not in args.only:
                    continue
                claim = claims[case["claim_id"]]
                item = assess(client, headers, case, claim["description"], claim["policy_id"])
                results.append(item)
                print(item["claim_id"], item["expected"]["recommendation"], "->",
                      item["got"]["recommendation"], flush=True)
                time.sleep(max(0.0, item["model_calls"] * SECONDS_PER_REQUEST - item["latency_s"]))

    REPORTS.mkdir(exist_ok=True)
    earlier = sorted(REPORTS.glob("*.json"))
    previous = json.loads(earlier[-1].read_text("utf-8"))["totals"] if earlier else None
    now = datetime.now()
    meta = {
        "date": now.strftime("%Y-%m-%d %H:%M"),
        "Code": sha,
        "Model": os.environ["GEMINI_MODEL"],
        "Embedding model": os.environ["GEMINI_EMBEDDING_MODEL"],
        "Claims": f"{len(results)}{' (chosen with --only)' if args.only else ''}",
    }
    totals = score(results)
    stem = now.strftime("%Y-%m-%d-%H%M")
    (REPORTS / f"{stem}.md").write_text(
        report(totals, results, meta, previous), encoding="utf-8", newline="\n"
    )
    (REPORTS / f"{stem}.json").write_text(
        json.dumps({"meta": meta, "totals": totals, "results": results}, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{totals['correct']} of {totals['total']} right. Report: evaluation/reports/{stem}.md")


if __name__ == "__main__":
    main()
