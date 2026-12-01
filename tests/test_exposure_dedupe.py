from copy import deepcopy

import pytest

from receipt_split.exposure_dedupe.contracts import StageInputError
from receipt_split.exposure_dedupe.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "exposures": [
        {"id": "X1", "account": "WX-31", "variant": "test"},
        {"id": "X2", "account": "CA-55", "variant": "control"},
    ],
    "assignments": [
        {"account": "CA-55", "group": "CA", "bucket": 7315, "variant": "control"},
        {"account": "WX-31", "group": "WX", "bucket": 3304, "variant": "test"},
        {"account": "WX-32", "group": "WX", "bucket": 3304, "variant": "test"},
    ],
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_exposure_dedupe_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "qualified_exposures.0.id") == "X1"
    assert value_at(data, "quarantined_exposures") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_retry_of_existing_exposure_is_not_a_second_vote(inputs):
    change = {
        "exposures": [
            {"id": "X1", "account": "WX-31", "variant": "test"},
            {"id": "X1", "account": "WX-31", "variant": "test"},
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "qualified_exposures") == [
        {"id": "X1", "account": "WX-31", "variant": "test"}
    ]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_conflicting_retries_are_quarantined(inputs):
    change = {
        "exposures": [
            {"id": "X1", "account": "WX-31", "variant": "test"},
            {"id": "X1", "account": "WX-31", "variant": "control"},
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "qualified_exposures") == []
    assert value_at(data, "quarantined_exposures.0.reason") == "event-disagreement"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_unknown_account_is_a_mismatch(inputs):
    change = {"exposures": [{"id": "X1", "account": "UNKNOWN", "variant": "test"}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "quarantined_exposures.0.reason") == "allocation-mismatch"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_exposures_is_a_contract_failure(inputs):
    inputs.pop("exposures")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "exposure_dedupe"
    assert invalid.value.fields == [{"field": "exposures", "kind": "missing"}]
    assert "exposures" in schema()["required"]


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
