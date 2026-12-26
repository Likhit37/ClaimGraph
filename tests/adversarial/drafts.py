"""Makes unmerged code importable without adding it to this branch.

Both drafts only add new files, so each file is read straight from its commit
into a temporary folder. Once a file is merged, the real one is used instead.
"""

import subprocess
import tempfile
from pathlib import Path

import app.retrieval
import app.workflow

ROOT = Path(__file__).resolve().parents[2]

DRAFTS = {
    "95b458a": ["app/workflow/explain.py"],  # likhit/stage-2-explain, not pushed
    "246379e": [  # pull request 33, which includes pull request 4
        "app/workflow/llm.py",
        "app/workflow/extract.py",
        "app/workflow/validate.py",
        "app/workflow/coverage.py",
        "app/workflow/adapters.py",
        "app/retrieval/search.py",
        "app/retrieval/embeddings.py",
    ],
}


def load() -> None:
    overlay = Path(tempfile.mkdtemp(prefix="claimgraph-draft-"))
    for commit, paths in DRAFTS.items():
        for path in paths:
            if (ROOT / path).exists():
                continue
            shown = subprocess.run(
                ["git", "show", f"{commit}:{path}"], cwd=ROOT, capture_output=True, check=False
            )
            if shown.returncode:
                raise RuntimeError(f"Draft commit {commit} is not available: {path}")
            target = overlay / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(shown.stdout)
    app.workflow.__path__.append(str(overlay / "app" / "workflow"))
    app.retrieval.__path__.append(str(overlay / "app" / "retrieval"))


load()
