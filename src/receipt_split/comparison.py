from .workflow import run


def compare(original: dict, amendment: dict) -> dict:
    baseline, revised = run(original), run(amendment)
    entries = []
    for prior, update in zip(baseline["stages"], revised["stages"], strict=True):
        if prior["output_sha256"] != update["output_sha256"]:
            entries.append(
                {
                    "stage": prior["stage"],
                    "before": prior["data"],
                    "after": update["data"],
                }
            )
    before, after = baseline["result"], revised["result"]
    return dict(
        before=before,
        after=after,
        changes=entries,
        first_changed_stage=entries[0]["stage"] if entries else None,
        decisions_differ=before["decision"] != after["decision"],
        action=business_action(before, after),
    )


def business_action(before, after):
    earlier, issued = before["handoff"], after["handoff"]
    changes = {
        arm: issued["verified_counts"][arm] - earlier["verified_counts"][arm]
        for arm in ("control", "test")
    }
    if issued["publish"]:
        ledger = "update-settlement" if earlier["publish"] else "issue-settlement"
    else:
        ledger = "withdraw-settlement" if earlier["publish"] else "defer-settlement"
    return {
        "ledger_action": ledger,
        "experiment_id": issued["experiment"],
        "counts_delta": changes,
        "quarantined_exposures": issued["quarantine"],
        "assigned_desk": issued["desk"],
    }
