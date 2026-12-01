from collections import Counter, defaultdict
from hashlib import blake2s
import json

from .contracts import VARIANTS, MergerRoster


def stable_variant(experiment: str, salt: str, identity: str, share: int):
    """与 callback_buckets 同一套确定性分桶，仅把组织键换成并户身份。"""
    encoded = json.dumps(
        [experiment, salt, identity], ensure_ascii=False, separators=(",", ":")
    ).encode()
    bucket = int.from_bytes(
        blake2s(encoded, digest_size=8).digest(), "big"
    ) % 10000
    return bucket, "test" if bucket < share else "control"


def merged_identity(groups: list[str]) -> str:
    return "|".join(sorted(groups))


def account_history(exposures: list[dict]) -> dict[str, set[str]]:
    """按账户汇总历史实发版次；同一账户出现两个版次属于跨版次污染。"""
    seen: dict[str, set[str]] = defaultdict(set)
    for row in exposures:
        seen[row["account"]].add(row["variant"])
    return seen


def calculate(request: MergerRoster) -> dict:
    assignments = request.assignments
    history = account_history(request.exposures)
    accounts_by_group: dict[str, list[dict]] = defaultdict(list)
    for row in assignments:
        accounts_by_group[row["group"]].append(row)

    merged_roster, batches = [], []
    held_accounts, adjustable_accounts, retained_accounts = [], [], []
    for entry in sorted(request.mergers, key=lambda m: m["merchant"]):
        groups = sorted(entry["groups"])
        identity = merged_identity(groups)
        bucket, target_variant = stable_variant(
            request.experiment, request.salt, identity, request.share
        )
        members = [
            account
            for group in groups
            for account in accounts_by_group[group]
        ]
        per_group_variants = {
            group: sorted(
                {
                    account["variant"]
                    for account in accounts_by_group[group]
                }
            )
            for group in groups
        }

        batch_holds: list[str] = []
        effective_total = 0
        for variant in VARIANTS:
            observed = sum(
                1
                for account in members
                if variant in history.get(account["account"], set())
            )
            if observed and target_variant != variant:
                # 该版次回访在并户后无处可归，比例失去对照臂。
                batch_holds.append(f"arm-loss:{variant}")
            effective_total += observed
        if effective_total and effective_total < request.min_exposures:
            batch_holds.append("below-min-exposures")
        suspended = bool(batch_holds)

        for account in sorted(members, key=lambda a: a["account"]):
            name = account["account"]
            past = sorted(history.get(name, set()))
            if len(past) > 1:
                action, reason, variant = "hold", "conflicting-history", None
            elif len(past) == 1:
                served = past[0]
                if served != target_variant:
                    action, reason, variant = (
                        "hold",
                        "callback-variant-conflict",
                        served,
                    )
                else:
                    action, reason, variant = "retain", None, served
            else:
                action, reason, variant = "adjust", None, target_variant
            row = {
                "account": name,
                "group": account["group"],
                "merchant": entry["merchant"],
                "action": action,
                "reason": reason,
                "previous_variant": past[0] if len(past) == 1 else None,
                "variant": variant,
                "batch_suspended": suspended,
            }
            if action == "hold":
                held_accounts.append(row)
            elif action == "adjust":
                adjustable_accounts.append(row)
            else:
                retained_accounts.append(row)

        merged_roster.append(
            {
                "merchant": entry["merchant"],
                "groups": groups,
                "identity": identity,
                "bucket": bucket,
                "variant": target_variant,
                "status": "suspended" if suspended else "ready",
                "reasons": batch_holds,
                "group_variants_before_merge": per_group_variants,
            }
        )
        batches.append(
            {
                "merchant": entry["merchant"],
                "status": "suspended" if suspended else "ready",
                "reasons": batch_holds,
            }
        )
    issuable_accounts = sorted(
        (
            row["account"]
            for row in adjustable_accounts + retained_accounts
            if not row["batch_suspended"]
        )
    )
    suspended_accounts = sorted(
        {
            row["account"]
            for row in held_accounts
            if not row["batch_suspended"]
        }
        | {
            row["account"]
            for row in adjustable_accounts + retained_accounts
            if row["batch_suspended"]
        }
    )
    return {
        "merged_roster": merged_roster,
        "held_accounts": held_accounts,
        "adjustable_accounts": adjustable_accounts,
        "retained_accounts": retained_accounts,
        "issuable_accounts": issuable_accounts,
        "suspended_accounts": suspended_accounts,
        "merger_batches": batches,
    }


def make_merger_roster_receipt(request: MergerRoster, output: dict) -> dict:
    history = account_history(request.exposures)
    merged_groups = {
        group
        for entry in request.mergers
        for group in entry["groups"]
    }
    merged_accounts = {
        account["account"]
        for account in request.assignments
        if account["group"] in merged_groups
    }
    listed = (
        output["held_accounts"]
        + output["adjustable_accounts"]
        + output["retained_accounts"]
    )
    if {row["account"] for row in listed} != merged_accounts:
        raise ValueError("merger_roster 账户名单无法与分桶输入对账")
    if len(listed) != len(merged_accounts):
        raise ValueError("merger_roster 账户不能重复列示")

    # 并户前的每一条历史回访都要按原组织落到对账明细里。
    account_group = {a["account"]: a["group"] for a in request.assignments}
    raw_callback_ids = [row["id"] for row in request.exposures]
    rows_by_account: dict[str, Counter] = defaultdict(Counter)
    for row in request.exposures:
        rows_by_account[row["account"]][row["variant"]] += 1
    history_by_group: dict[str, Counter] = defaultdict(Counter)
    quarantined_by_group: dict[str, Counter] = defaultdict(Counter)
    for account, counts in rows_by_account.items():
        group = account_group[account]
        target = (
            quarantined_by_group[group]
            if len(history[account]) > 1
            else history_by_group[group]
        )
        target.update(counts)

    group_reconciliation = []
    for group in sorted(merged_groups):
        group_reconciliation.append(
            {
                "group": group,
                "historical_callbacks": {
                    variant: history_by_group[group].get(variant, 0)
                    for variant in VARIANTS
                },
                "quarantined_callbacks": {
                    variant: quarantined_by_group[group].get(variant, 0)
                    for variant in VARIANTS
                },
                "callback_ids": sorted(
                    row["id"]
                    for row in request.exposures
                    if account_group[row["account"]] == group
                ),
            }
        )

    merchant_reconciliation = []
    for entry in output["merged_roster"]:
        members = [
            account
            for account in listed
            if account["merchant"] == entry["merchant"]
        ]
        callbacks = Counter()
        for account in members:
            callbacks.update(rows_by_account.get(account["account"], Counter()))
        merchant_reconciliation.append(
            {
                "merchant": entry["merchant"],
                "variant_after_merge": entry["variant"],
                "historical_callbacks": {
                    variant: callbacks.get(variant, 0) for variant in VARIANTS
                },
                "held": sum(account["action"] == "hold" for account in members),
                "adjusted": sum(
                    account["action"] == "adjust" for account in members
                ),
                "retained": sum(
                    account["action"] == "retain" for account in members
                ),
                "batch_status": entry["status"],
            }
        )

    total_historical = sum(
        sum(item["historical_callbacks"].values())
        for item in group_reconciliation
    )
    total_quarantined = sum(
        sum(item["quarantined_callbacks"].values())
        for item in group_reconciliation
    )
    return {
        "merged_merchants": len(output["merged_roster"]),
        "suspended_batches": sum(
            batch["status"] == "suspended" for batch in output["merger_batches"]
        ),
        "accounts_held": len(output["held_accounts"]),
        "accounts_adjustable": len(output["adjustable_accounts"]),
        "accounts_retained": len(output["retained_accounts"]),
        "accounts_issuable": len(output["issuable_accounts"]),
        "historical_callback_rows": len(raw_callback_ids),
        "historical_callbacks_reconciled": total_historical,
        "quarantined_callbacks_reconciled": total_quarantined,
        "group_reconciliation": group_reconciliation,
        "merchant_reconciliation": merchant_reconciliation,
        # 原始回访日志（含同 id 重试）逐行落账，不能因并户少一条。
        "no_history_lost": total_historical + total_quarantined
        == len(raw_callback_ids),
    }
