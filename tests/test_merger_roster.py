from copy import deepcopy

import pytest

from receipt_split.merger_roster.algorithm import stable_variant
from receipt_split.merger_roster.contracts import StageInputError
from receipt_split.merger_roster.service import execute, inspect, schema
from conftest import value_at


ASSIGNMENTS = [
    {"account": "CA-55", "group": "CA", "bucket": 7315, "variant": "control"},
    {"account": "CA-56", "group": "CA", "bucket": 7315, "variant": "control"},
    {"account": "WX-31", "group": "WX", "bucket": 3304, "variant": "test"},
    {"account": "WX-32", "group": "WX", "bucket": 3304, "variant": "test"},
]
CONFIG = {
    "experiment": "visit-q4",
    "salt": "region-west",
    "share": 5000,
    "min_exposures": 2,
}
MERGERS = [{"merchant": "WXCA-UNIFIED", "groups": ["WX", "CA"]}]

# 与 callback_buckets 相同的稳定哈希，身份换成并户键后桶号为 2759 -> test。
MERGED_BUCKET, MERGED_VARIANT = stable_variant(
    CONFIG["experiment"], CONFIG["salt"], "CA|WX", CONFIG["share"]
)


@pytest.fixture
def inputs():
    return {
        **deepcopy(CONFIG),
        "mergers": deepcopy(MERGERS),
        "assignments": deepcopy(ASSIGNMENTS),
        "exposures": [
            {"id": "X1", "account": "WX-31", "variant": "test"},
            {"id": "X2", "account": "CA-55", "variant": "control"},
        ],
    }


def by_account(rows):
    return {row["account"]: row for row in rows}


def test_merged_merchant_keeps_one_stable_variant(inputs):
    data = execute(inputs)
    roster = value_at(data, "merged_roster.0")
    assert roster["identity"] == "CA|WX"
    assert roster["bucket"] == MERGED_BUCKET
    assert roster["variant"] == MERGED_VARIANT == "test"
    assert roster["group_variants_before_merge"] == {
        "CA": ["control"],
        "WX": ["test"],
    }
    # 并户体只有一个版次，不再随原组织分叉。
    assert len(data["merged_roster"]) == 1


def test_historical_callbacks_are_never_overturned(inputs):
    data = execute(inputs)
    held = by_account(data["held_accounts"])
    # CA-55 历史实发 control，与并户版次 test 冲突：暂缓而非改判。
    assert held["CA-55"]["action"] == "hold"
    assert held["CA-55"]["reason"] == "callback-variant-conflict"
    assert held["CA-55"]["previous_variant"] == "control"
    assert held["CA-55"]["variant"] == "control"
    # WX-31 历史版次与并户版次一致：保留原判定。
    retained = by_account(data["retained_accounts"])
    assert retained["WX-31"]["action"] == "retain"
    assert retained["WX-31"]["variant"] == "test"


def test_accounts_without_callbacks_follow_the_merge(inputs):
    data = execute(inputs)
    adjustable = by_account(data["adjustable_accounts"])
    for account in ("CA-56", "WX-32"):
        assert adjustable[account]["action"] == "adjust"
        assert adjustable[account]["previous_variant"] is None
        assert adjustable[account]["variant"] == "test"


def test_batch_is_suspended_when_an_arm_would_be_lost(inputs):
    data = execute(inputs)
    batch = value_at(data, "merger_batches.0")
    assert batch["status"] == "suspended"
    assert "arm-loss:control" in batch["reasons"]
    # 批次暂缓时，即使可调整/可保留的账户也不得发号。
    assert data["issuable_accounts"] == []
    assert set(data["suspended_accounts"]) == {"CA-56", "WX-31", "WX-32"}
    # 账户级暂缓（有历史冲突）与批次级暂缓分开列示。
    assert [row["account"] for row in data["held_accounts"]] == ["CA-55"]


def test_batch_below_minimum_exposures_is_suspended(inputs):
    inputs["exposures"] = [
        {"id": "X1", "account": "WX-31", "variant": "test"}
    ]
    data = execute(inputs)
    batch = value_at(data, "merger_batches.0")
    assert batch["status"] == "suspended"
    assert "below-min-exposures" in batch["reasons"]
    assert data["issuable_accounts"] == []


def test_ready_batch_issues_only_adjustable_and_retained_accounts(inputs):
    # 两个组织的历史回访都落在并户版次 test 上，且达到最小回访量。
    inputs["exposures"] = [
        {"id": "X1", "account": "WX-31", "variant": "test"},
        {"id": "X2", "account": "WX-32", "variant": "test"},
        {"id": "X3", "account": "CA-56", "variant": "test"},
    ]
    data = execute(inputs)
    batch = value_at(data, "merger_batches.0")
    assert batch["status"] == "ready"
    assert batch["reasons"] == []
    assert data["held_accounts"] == []
    assert data["issuable_accounts"] == ["CA-55", "CA-56", "WX-31", "WX-32"]
    assert data["suspended_accounts"] == []


def test_account_with_callbacks_on_both_variants_is_quarantined(inputs):
    inputs["exposures"] = [
        {"id": "X1", "account": "WX-31", "variant": "test"},
        {"id": "X9", "account": "WX-31", "variant": "control"},
        {"id": "X2", "account": "CA-55", "variant": "control"},
    ]
    data = execute(inputs)
    held = by_account(data["held_accounts"])
    assert held["WX-31"]["reason"] == "conflicting-history"
    assert held["WX-31"]["variant"] is None
    recorded = inspect(inputs)
    observations = recorded["observations"]
    assert observations["quarantined_callbacks_reconciled"] == 2
    assert observations["historical_callbacks_reconciled"] == 1
    assert observations["no_history_lost"] is True


def test_history_is_reconciled_per_original_group_without_loss(inputs):
    recorded = inspect(inputs)
    observations = recorded["observations"]
    assert observations["no_history_lost"] is True
    assert observations["historical_callback_rows"] == 2
    assert observations["historical_callbacks_reconciled"] == 2
    groups = {row["group"]: row for row in observations["group_reconciliation"]}
    assert groups["CA"]["historical_callbacks"] == {"test": 0, "control": 1}
    assert groups["CA"]["callback_ids"] == ["X2"]
    assert groups["WX"]["historical_callbacks"] == {"test": 1, "control": 0}
    assert groups["WX"]["callback_ids"] == ["X1"]
    merchant = observations["merchant_reconciliation"][0]
    assert merchant["historical_callbacks"] == {"test": 1, "control": 1}
    assert merchant["held"] == 1
    assert merchant["adjusted"] == 2
    assert merchant["retained"] == 1


def test_repeated_callback_logs_are_all_reconciled(inputs):
    inputs["exposures"].append(
        {"id": "X1", "account": "WX-31", "variant": "test"}
    )
    recorded = inspect(inputs)
    assert recorded["observations"]["historical_callback_rows"] == 3
    assert recorded["observations"]["historical_callbacks_reconciled"] == 3
    assert recorded["observations"]["no_history_lost"] is True


def test_empty_merger_list_is_a_valid_noop(inputs):
    inputs["mergers"] = []
    data = execute(inputs)
    assert data["merged_roster"] == []
    assert data["issuable_accounts"] == []
    assert data["suspended_accounts"] == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_identical_variants_on_both_sides_merge_without_conflict(inputs):
    # 选一个让两个组织桶号一致的配置：share=10000 时全部为 test。
    inputs["share"] = 10000
    inputs["exposures"] = [
        {"id": "X1", "account": "WX-31", "variant": "test"},
        {"id": "X2", "account": "CA-55", "variant": "test"},
    ]
    data = execute(inputs)
    assert value_at(data, "merged_roster.0.variant") == "test"
    assert value_at(data, "merger_batches.0.status") == "ready"
    assert data["held_accounts"] == []


def test_missing_mergers_is_a_contract_failure(inputs):
    inputs.pop("mergers")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "merger_roster"
    assert invalid.value.fields == [{"field": "mergers", "kind": "missing"}]
    assert "mergers" in schema()["required"]


@pytest.mark.parametrize(
    "change",
    [
        {"mergers": [{"merchant": "M", "groups": ["WX"]}]},
        {
            "mergers": [
                {"merchant": "M1", "groups": ["WX", "CA"]},
                {"merchant": "M2", "groups": ["CA", "WX"]},
            ]
        },
        {"share": 10001},
        {"min_exposures": 0},
    ],
)
def test_invalid_merger_documents_are_rejected(inputs, change):
    inputs.update(change)
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "merger_roster"


def test_unknown_group_in_merger_is_rejected(inputs):
    inputs["mergers"] = [{"merchant": "M", "groups": ["WX", "ZZ"]}]
    with pytest.raises(StageInputError):
        execute(inputs)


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
