"""Count how the answers compare with the expected ones. Plain code, no model."""

import re

RECOMMENDATIONS = ("approve", "reject", "review")
# The checks every investigation has to make.
REQUIRED_TOOLS = {
    "claimant_history",
    "shared_contacts",
    "vehicle_history",
    "garage_links",
    "similar_descriptions",
}
# Reasons that mean a step broke, not that the claim was judged.
BROKEN = re.compile(r"could not be read|could not be checked|step failed|did not finish")


def score(results: list[dict]) -> dict:
    confusion = {want: {got: 0 for got in (*RECOMMENDATIONS, "none")} for want in RECOMMENDATIONS}
    totals = {
        "total": len(results),
        "correct": 0,
        "wrong_approvals": [],
        "errored": [],
        "payable": [0, 0],
        "coverage": [0, 0],
        "recall_at_5": [0, 0],
        "required_tools": [0, len(results)],
        "flags": {"true": 0, "false": 0, "missed": 0},
        "confusion": confusion,
    }
    held = [0, 0]
    for item in results:
        want, got = item["expected"], item["got"]
        answer = got["recommendation"]
        right = answer == want["recommendation"]
        totals["correct"] += right
        totals["required_tools"][0] += REQUIRED_TOOLS <= set(item["tools"])
        confusion[want["recommendation"]][answer or "none"] += 1
        if answer == "approve" and not right:
            totals["wrong_approvals"].append(item["claim_id"])
        if answer is None or any(BROKEN.search(reason) for reason in got["reasons"]):
            totals["errored"].append(item["claim_id"])
        if item["held_out"]:
            held = [held[0] + right, held[1] + 1]
        if want["payable"] is not None:
            _count(totals["payable"], got["payable"] == want["payable"])
        if want["coverage"] is not None:
            _count(totals["coverage"], got["coverage"] == want["coverage"])
        for page in want.get("pages", []):
            _count(totals["recall_at_5"], page in item["pages"][:5])
        wanted, found = set(want["flags"]), set(got["flags"])
        totals["flags"]["true"] += len(wanted & found)
        totals["flags"]["false"] += len(found - wanted)
        totals["flags"]["missed"] += len(wanted - found)
    seconds = [item["latency_s"] for item in results]
    totals["held_out"] = held
    totals["seconds_average"] = round(sum(seconds) / len(seconds), 1) if seconds else 0
    totals["seconds_longest"] = round(max(seconds), 1) if seconds else 0
    tokens = sum(item["tokens_in"] + item["tokens_out"] for item in results)
    totals["tokens_per_claim"] = round(tokens / len(results)) if results else 0
    return totals


def _count(pair: list[int], right: bool) -> None:
    pair[0] += right
    pair[1] += 1


def report(totals: dict, results: list[dict], meta: dict, previous: dict | None) -> str:
    of = "{0[0]} of {0[1]}".format
    flags = totals["flags"]
    lines = [f"# Evaluation, {meta['date']}", ""]
    lines += [f"- {name}: {value}" for name, value in meta.items() if name != "date"]
    lines += [
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Right decision | {totals['correct']} of {totals['total']} |",
        f"| Wrong approvals | {len(totals['wrong_approvals'])} {totals['wrong_approvals'] or ''} |",
        f"| Held-out claims right | {of(totals['held_out'])} |",
        f"| Payable amount right | {of(totals['payable'])} |",
        f"| Coverage judged right | {of(totals['coverage'])} |",
        f"| Right clause in the top 5 (recall@5) | {of(totals['recall_at_5'])} |",
        f"| Claims where every required check ran | {of(totals['required_tools'])} |",
        f"| Fraud flags: right, wrong, missed | {flags['true']}, {flags['false']}, {flags['missed']} |",
        f"| Runs where a step broke | {len(totals['errored'])} {totals['errored'] or ''} |",
        f"| Seconds per claim: average, longest | {totals['seconds_average']}, {totals['seconds_longest']} |",
        f"| Tokens per claim | {totals['tokens_per_claim'] or 'not recorded'} |",
        "| Cost | nothing: free tier |",
        "",
        "## Expected against got",
        "",
        "| Expected | approve | reject | review | no answer |",
        "|---|---|---|---|---|",
    ]
    for want, row in totals["confusion"].items():
        lines.append(f"| {want} | {' | '.join(str(n) for n in row.values())} |")
    lines += ["", "## Each claim", "", "| Claim | Kind | Expected | Got | Why |", "|---|---|---|---|---|"]
    for item in results:
        got = item["got"]
        why = got["reasons"][0] if got["reasons"] else ""
        lines.append(
            f"| {item['claim_id']} | {item['scenario']} | {item['expected']['recommendation']} "
            f"| {got['recommendation']} | {why} |"
        )
    if previous:
        lines += ["", f"Last report: {previous['correct']} of {previous['total']} right."]
    return "\n".join(lines) + "\n"
