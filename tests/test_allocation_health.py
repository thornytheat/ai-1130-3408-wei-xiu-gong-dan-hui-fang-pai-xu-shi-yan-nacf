from copy import deepcopy

import pytest

from receipt_split.allocation_health.contracts import StageInputError
from receipt_split.allocation_health.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "qualified_exposures": [
        {"id": "X1", "account": "WX-31", "variant": "test"},
        {"id": "X2", "account": "CA-55", "variant": "control"},
    ],
    "share": 5000,
    "min_exposures": 2,
    "alpha": 4.0,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_allocation_health_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "allocation") == "balanced"
    assert value_at(data, "variant_counts.test") == 1
    assert value_at(data, "chi_square") == 0.0
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_zero_traffic_does_not_divide_or_pass(inputs):
    change = {"qualified_exposures": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "allocation") == "await-volume"
    assert value_at(data, "chi_square") == 0.0
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_configured_zero_rejects_impossible_variant(inputs):
    change = {"share": 0}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "allocation") == "unexpected-variant"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_strict_threshold_catches_mix_imbalance(inputs):
    change = {"share": 8000, "alpha": 0.1}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "allocation") == "allocation-drift"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_qualified_exposures_is_a_contract_failure(inputs):
    inputs.pop("qualified_exposures")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "allocation_health"
    assert invalid.value.fields == [{"field": "qualified_exposures", "kind": "missing"}]
    assert "qualified_exposures" in schema()["required"]


def test_reinspection_preserves_the_original_document(inputs):
    original = deepcopy(inputs)
    first = inspect(inputs)
    reordered = dict(reversed(tuple(inputs.items())))
    second = inspect({**reordered, "unrelated_document_reference": "R-extern"})
    assert first == second
    assert inputs == original
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64


def test_result_edits_do_not_contaminate_a_second_review(inputs):
    prior = inspect(inputs)
    expected = deepcopy(prior)
    prior["data"].clear()
    prior["observations"].clear()
    assert inspect(inputs) == expected
    assert set(expected["inputs"]) == inputs.keys()
