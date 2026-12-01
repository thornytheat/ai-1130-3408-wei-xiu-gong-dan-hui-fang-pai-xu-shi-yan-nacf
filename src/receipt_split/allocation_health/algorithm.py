from .contracts import AllocationHealth
from collections import Counter


def calculate(request: AllocationHealth) -> dict:
    qualified_exposures = request.qualified_exposures
    share = request.share
    min_exposures = request.min_exposures
    alpha = request.alpha
    count = Counter(r["variant"] for r in qualified_exposures)
    observed = len(qualified_exposures)
    share_test = share / 10000
    expected = [observed * share_test, observed * (1 - share_test)]
    actual = [count["test"], count["control"]]
    invalid_edge = any(
        expect == 0 and hits > 0 for hits, expect in zip(actual, expected)
    )
    chi = sum(
        (hits - expect) ** 2 / expect
        for hits, expect in zip(actual, expected)
        if expect > 0
    )
    health = (
        "unexpected-variant"
        if invalid_edge
        else "await-volume"
        if observed < min_exposures
        else "allocation-drift"
        if chi > alpha
        else "balanced"
    )
    return {
        "allocation": health,
        "chi_square": chi,
        "variant_counts": {"test": actual[0], "control": actual[1]},
    }


def make_allocation_health_receipt(request: AllocationHealth, output: dict) -> dict:
    if not (sum(output["variant_counts"].values()) == len(request.qualified_exposures)):
        raise ValueError("allocation_health 结果无法与业务输入对账")
    return {
        "sample_count": len(request.qualified_exposures),
        "required_sample_volume": request.min_exposures,
        "chi_square_cutoff": request.alpha,
        "serving_volume_deficit": max(
            0, request.min_exposures - len(request.qualified_exposures)
        ),
        "effective_promotion_ratio": output["variant_counts"]["test"]
        / len(request.qualified_exposures)
        if request.qualified_exposures
        else None,
        "chi_square_value": output["chi_square"],
        "expected_test_observations": len(request.qualified_exposures)
        * request.share
        / 10000,
    }
