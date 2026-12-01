from copy import deepcopy

import pytest

from receipt_split.experiment_bill.contracts import StageInputError
from receipt_split.experiment_bill.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "allocation": "balanced",
    "variant_counts": {"test": 1, "control": 1},
    "quarantined_exposures": [],
    "experiment": "visit-q4",
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_experiment_bill_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "decision") == "settle"
    assert value_at(data, "handoff.verified_counts.control") == 1
    assert value_at(data, "handoff.publish") == True
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_balanced_but_contaminated_cannot_settle(inputs):
    change = {"quarantined_exposures": [{"id": "X3", "reason": "allocation-mismatch"}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "freeze"
    assert value_at(data, "reason") == "contaminated-exposures"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_awaiting_support_stays_unsettled(inputs):
    change = {"allocation": "await-volume"}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "freeze"
    assert value_at(data, "handoff.desk") == "routing-review"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_healthy_bill_keeps_bucket_counts(inputs):
    change = {"variant_counts": {"test": 5, "control": 5}}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "settle"
    assert value_at(data, "handoff.verified_counts.test") == 5
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_allocation_is_a_contract_failure(inputs):
    inputs.pop("allocation")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "experiment_bill"
    assert invalid.value.fields == [{"field": "allocation", "kind": "missing"}]
    assert "allocation" in schema()["required"]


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
