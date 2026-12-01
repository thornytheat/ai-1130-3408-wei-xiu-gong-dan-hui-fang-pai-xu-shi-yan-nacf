from .contracts import ExposureDedupe
from collections import defaultdict


def calculate(request: ExposureDedupe) -> dict:
    exposures = request.exposures
    assignments = request.assignments
    account_variant = {r["account"]: r["variant"] for r in assignments}
    by_id = defaultdict(set)
    for row in exposures:
        by_id[row["id"]].add((row["account"], row["variant"]))
    qualified, blocked = [], []
    for key, choices in sorted(by_id.items()):
        if len(choices) != 1:
            blocked.append({"id": key, "reason": "event-disagreement"})
            continue
        account, variant = next(iter(choices))
        if account_variant.get(account) != variant:
            blocked.append({"id": key, "reason": "allocation-mismatch"})
            continue
        qualified.append({"id": key, "account": account, "variant": variant})
    return {"qualified_exposures": qualified, "quarantined_exposures": blocked}


def make_exposure_dedupe_receipt(request: ExposureDedupe, output: dict) -> dict:
    if not (
        len(output["qualified_exposures"]) + len(output["quarantined_exposures"])
        == len({row["id"] for row in request.exposures})
    ):
        raise ValueError("exposure_dedupe 结果无法与业务输入对账")
    return {
        "qualified": len(output["qualified_exposures"]),
        "raw_logs": len(request.exposures),
        "number_repeated_logs": len(request.exposures)
        - len({row["id"] for row in request.exposures}),
        "double_served_ids": [
            r["id"]
            for r in output["quarantined_exposures"]
            if r["reason"] == "event-disagreement"
        ],
        "misserved_accounts": [
            r["id"]
            for r in output["quarantined_exposures"]
            if r["reason"] == "allocation-mismatch"
        ],
        "experimental_exposure_ids": [
            r["id"] for r in output["qualified_exposures"] if r["variant"] == "test"
        ],
        "store_reach": len({r["account"] for r in output["qualified_exposures"]}),
    }
