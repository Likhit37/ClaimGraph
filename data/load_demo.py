"""Load the 35 made-up claims, with their links, into a running API.

    uv run --env-file .env python -m data.load_demo

It needs API_BEARER_TOKEN and the GEMINI_ embedding settings, and API_URL if the API is not on port 8000. Running
it again skips what is already there.
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx

CASES = Path(__file__).parents[1] / "evaluation" / "cases"
FOLDERS = (CASES, CASES / "links")
RETRIES = 4
EMBEDDING_SETTINGS = ("GEMINI_API_KEY", "GEMINI_EMBEDDING_MODEL")


def records(folder: Path, kind: str) -> list[dict]:
    return json.loads((folder / f"{kind}.json").read_text("utf-8"))


def fields(record: dict, *without: str) -> dict:
    return {k: str(v) for k, v in record.items() if k not in without and v is not None}


def pdf(folder: Path, name: str) -> tuple:
    return (name, (folder / "pdfs" / name).read_bytes(), "application/pdf")


def post(client, path: str, sleep=time.sleep, **kwargs) -> bool:
    """True when something was added, False when it was already there."""
    for attempt in range(RETRIES):
        response = client.post(path, **kwargs)
        # 502 is the embedding service dropping out; nothing was stored.
        if response.status_code != 502 or attempt == RETRIES - 1:
            break
        sleep(10 * (attempt + 1))
    if response.status_code == 409:
        return False
    if response.status_code >= 300:
        sys.exit(f"{path} answered {response.status_code}: {response.text[:200]}")
    return True


def load(client, folder: Path, **how) -> int:
    added = 0
    for claimant in records(folder, "claimants"):
        added += post(client, "/claimants", json=claimant, **how)
    for policy in records(folder, "policies"):
        files = {"file": pdf(folder, policy["document"])}
        added += post(client, "/policies", data=fields(policy, "document"), files=files, **how)
    for claim in records(folder, "claims"):
        files = [("files", pdf(folder, name)) for name in claim["documents"]]
        added += post(client, "/claims", data=fields(claim, "documents"), files=files, **how)
    return added


def main() -> None:
    token = os.getenv("API_BEARER_TOKEN", "").strip()
    if not token:
        sys.exit("API_BEARER_TOKEN is not set.")
    # Without these the API stores pages it can never search by meaning, and a
    # second load skips them as already there.
    if not all(os.getenv(name, "").strip() for name in EMBEDDING_SETTINGS):
        sys.exit(f"Set {' and '.join(EMBEDDING_SETTINGS)} first (run with --env-file .env).")
    url = os.getenv("API_URL", "http://127.0.0.1:8000")
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=url, headers=headers, timeout=120.0) as client:
        added = sum(load(client, folder) for folder in FOLDERS)
    print(f"Added {added} records. Try CLM-2001 (clean) or CLM-3001 (shared phone).")


if __name__ == "__main__":
    main()
