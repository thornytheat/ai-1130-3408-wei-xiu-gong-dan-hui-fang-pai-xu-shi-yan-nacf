from copy import deepcopy

import pytest

from receipt_split.callback_buckets.contracts import StageInputError
from receipt_split.callback_buckets.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "identities": [
        {"account": "CA-55", "group": "CA"},
        {"account": "WX-31", "group": "WX"},
        {"account": "WX-32", "group": "WX"},
    ],
    "experiment": "visit-q4",
    "salt": "region-west",
    "share": 5000,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_callback_buckets_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "assignments.1.group") == "WX"
    assert value_at(data, "assignments.2.group") == "WX"
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_zero_basis_points_admits_no_test(inputs):
    change = {"share": 0}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "assignments.0.variant") == "control"
    assert value_at(data, "assignments.1.variant") == "control"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_maximum_share_routes_every_group(inputs):
    change = {"share": 10000}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "assignments.0.variant") == "test"
    assert value_at(data, "assignments.2.variant") == "test"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_empty_identity_has_no_default_assignment(inputs):
    change = {"identities": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "assignments") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_identities_is_a_contract_failure(inputs):
    inputs.pop("identities")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "callback_buckets"
    assert invalid.value.fields == [{"field": "identities", "kind": "missing"}]
    assert "identities" in schema()["required"]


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
