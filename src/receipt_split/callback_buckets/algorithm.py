from .contracts import CallbackBuckets
from hashlib import blake2s
import json


def calculate(request: CallbackBuckets) -> dict:
    identities = request.identities
    experiment = request.experiment
    salt = request.salt
    share = request.share
    variants = {}
    for identity in identities:
        group = identity["group"]
        if group in variants:
            continue
        encoded = json.dumps(
            [experiment, salt, group], ensure_ascii=False, separators=(",", ":")
        ).encode()
        index = int.from_bytes(blake2s(encoded, digest_size=8).digest(), "big") % 10000
        variants[group] = (index, "test" if index < share else "control")
    assignments = [
        {
            "account": r["account"],
            "group": r["group"],
            "bucket": variants[r["group"]][0],
            "variant": variants[r["group"]][1],
        }
        for r in sorted(identities, key=lambda a: a["account"])
    ]
    return {"assignments": assignments}


def make_callback_buckets_receipt(request: CallbackBuckets, output: dict) -> dict:
    if not (len(output["assignments"]) == len(request.identities)):
        raise ValueError("callback_buckets 结果无法与业务输入对账")
    return {
        "groups": len({r["group"] for r in output["assignments"]}),
        "test_bps": request.share,
        "exposed_accounts_by_variant": {
            code: sum(a["variant"] == code for a in output["assignments"])
            for code in ("control", "test")
        },
        "franchise_bucket": {a["group"]: a["bucket"] for a in output["assignments"]},
        "extremes_only": request.share in (0, 10000),
        "configured_experiment": request.experiment,
        "variant_by_franchise": {
            a["group"]: a["variant"] for a in output["assignments"]
        },
    }
