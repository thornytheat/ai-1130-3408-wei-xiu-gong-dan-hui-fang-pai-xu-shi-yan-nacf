from copy import deepcopy

import pytest

from receipt_split.merchant_identity.contracts import StageInputError
from receipt_split.merchant_identity.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "merchants": [
        {"account": "WX-31", "group": "WX", "allowed": True},
        {"account": "CA-55", "group": "CA", "allowed": True},
        {"account": "WX-32", "group": "WX", "allowed": True},
    ]
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_merchant_identity_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "identities.1.group") == "WX"
    assert value_at(data, "identities.2.group") == "WX"
    assert value_at(data, "excluded_accounts") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_forbidden_merchant_is_not_bucketed(inputs):
    change = {"merchants": [{"account": "WX-31", "group": "WX", "allowed": False}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "identities") == []
    assert value_at(data, "excluded_accounts") == ["WX-31"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_blank_group_not_fallback_to_account(inputs):
    change = {"merchants": [{"account": "WX-31", "group": " ", "allowed": True}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "excluded_accounts") == ["WX-31"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_empty_merchant_set_is_empty(inputs):
    change = {"merchants": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "identities") == []
    assert value_at(data, "excluded_accounts") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_merchants_is_a_contract_failure(inputs):
    inputs.pop("merchants")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "merchant_identity"
    assert invalid.value.fields == [{"field": "merchants", "kind": "missing"}]
    assert "merchants" in schema()["required"]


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
