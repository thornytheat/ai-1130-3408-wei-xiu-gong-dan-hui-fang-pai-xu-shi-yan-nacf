from .contracts import ExperimentBill


def calculate(request: ExperimentBill) -> dict:
    allocation = request.allocation
    variant_counts = request.variant_counts
    quarantined_exposures = request.quarantined_exposures
    experiment = request.experiment
    contaminated = bool(quarantined_exposures)
    approved = allocation == "balanced" and not contaminated
    reason = (
        "qualified"
        if approved
        else "contaminated-exposures"
        if contaminated
        else allocation
    )
    handoff = {
        "experiment": experiment,
        "verified_counts": variant_counts,
        "publish": approved,
        "quarantine": quarantined_exposures,
        "desk": "analytics" if approved else "routing-review",
    }
    return {
        "decision": "settle" if approved else "freeze",
        "reason": reason,
        "handoff": handoff,
    }


def make_experiment_bill_receipt(request: ExperimentBill, output: dict) -> dict:
    if not (
        (output["decision"] == "settle")
        == (request.allocation == "balanced" and not request.quarantined_exposures)
    ):
        raise ValueError("experiment_bill 结果无法与业务输入对账")
    return {
        "held": len(request.quarantined_exposures),
        "reconciled_experiment": request.experiment,
        "trial_sample_bill": request.variant_counts["test"],
        "control_receipts": request.variant_counts["control"],
        "exposure_rejection_ids": [r["id"] for r in request.quarantined_exposures],
        "can_settle": output["handoff"]["publish"],
        "main_hold_reason": output["reason"]
        if output["decision"] == "freeze"
        else None,
    }
