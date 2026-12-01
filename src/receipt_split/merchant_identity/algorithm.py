from .contracts import MerchantIdentity


def calculate(request: MerchantIdentity) -> dict:
    merchants = request.merchants
    actors, excluded = [], []
    for account in sorted(merchants, key=lambda m: m["account"]):
        if account["allowed"] and account["group"].strip():
            actors.append({"account": account["account"], "group": account["group"]})
        else:
            excluded.append(account["account"])
    return {"identities": actors, "excluded_accounts": excluded}


def make_merchant_identity_receipt(request: MerchantIdentity, output: dict) -> dict:
    if not (
        len(output["identities"]) + len(output["excluded_accounts"])
        == len(request.merchants)
    ):
        raise ValueError("merchant_identity 结果无法与业务输入对账")
    return {
        "distinct_groups": len({row["group"] for row in output["identities"]}),
        "merchant_accounts_for_routing": [r["account"] for r in output["identities"]],
        "stores_by_franchise": {
            g: sum(a["group"] == g for a in output["identities"])
            for g in sorted({r["group"] for r in output["identities"]})
        },
        "permission_denied_accounts": [
            r["account"] for r in request.merchants if not r["allowed"]
        ],
        "missing_franchise_ids": [
            r["account"] for r in request.merchants if not r["group"].strip()
        ],
        "excluded_for_any_reason": len(output["excluded_accounts"]),
        "merchants_in_source": len(request.merchants),
    }
