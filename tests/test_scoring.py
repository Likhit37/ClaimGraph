from evaluation.scoring import report, score


def result(claim_id, want, got, **more):
    return {
        "claim_id": claim_id,
        "scenario": "x",
        "held_out": False,
        "expected": {"recommendation": want, "payable": None, "coverage": None, "flags": []},
        "got": {"recommendation": got, "payable": None, "coverage": None, "flags": [], "reasons": []},
        "pages": [],
        "latency_s": 1.0,
        "tokens_in": 0,
        "tokens_out": 0,
        "tools": [],
        **more,
    }


def test_wrong_approvals_are_counted_on_their_own():
    totals = score([result("A", "reject", "approve"), result("B", "approve", "review")])

    assert totals["correct"] == 0
    assert totals["wrong_approvals"] == ["A"]
    assert totals["confusion"]["reject"]["approve"] == 1
    assert totals["confusion"]["approve"]["review"] == 1


def test_a_run_with_no_answer_is_wrong_and_listed():
    broken = result("A", "approve", None)
    broken["got"]["reasons"] = []
    failed = result("B", "review", "review")
    failed["got"]["reasons"] = ["The documents could not be read."]

    totals = score([broken, failed])

    assert totals["correct"] == 1
    assert totals["errored"] == ["A", "B"]


def test_payable_coverage_pages_and_flags_are_counted():
    good = result("A", "approve", "approve")
    good["expected"].update(payable=100, coverage="covered", flags=["shared_contact"])
    good["got"].update(payable=100.0, coverage="covered", flags=["repeat_vehicle"])
    good["expected"]["pages"] = [["policy.pdf", 2]]
    good["pages"] = [["policy.pdf", 1], ["policy.pdf", 2]]

    totals = score([good])

    assert totals["payable"] == [1, 1]
    assert totals["coverage"] == [1, 1]
    assert totals["recall_at_5"] == [1, 1]
    assert totals["flags"] == {"true": 0, "false": 1, "missed": 1}


def test_skipped_checks_are_counted():
    every = ["claimant_history", "shared_contacts", "vehicle_history", "garage_links",
             "similar_descriptions"]
    full = result("A", "approve", "approve", tools=[*every, "finish"])

    totals = score([full, result("B", "approve", "review", tools=every[:2])])

    assert totals["required_tools"] == [1, 2]


def test_the_report_compares_with_the_last_one():
    totals = score([result("A", "approve", "approve")])

    text = report(totals, [result("A", "approve", "approve")], {"date": "d"}, {"correct": 0, "total": 1})

    assert "1 of 1" in text
    assert "Last report: 0 of 1" in text
