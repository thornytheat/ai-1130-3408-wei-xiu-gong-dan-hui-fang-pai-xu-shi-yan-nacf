from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = "商户的多个账户归并到同一试验身份，不具备试验权限的账户不能发号。"
STAGE = "merchant_identity"


class MerchantsValueItem(TypedDict):
    account: StrictStr
    allowed: StrictBool
    group: StrictStr


class MerchantIdentity(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    merchants: list[MerchantsValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (len({r["account"] for r in self.merchants}) == len(self.merchants)):
            raise ValueError("商户子账户不能重复配置")
        if not (all(r["account"].strip() for r in self.merchants)):
            raise ValueError("结算商户子账户不能为空")
        if not (all(len(a["account"]) <= 96 for a in self.merchants)):
            raise ValueError("维修商户账户号不得超长")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> MerchantIdentity:
    try:
        return MerchantIdentity.model_validate(values)
    except ValidationError as error:
        issues = [
            dict(
                field=".".join(map(str, item["loc"])) or "business_data",
                kind=item["type"],
            )
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )
        ]
        for item, issue in zip(error.errors(include_input=False), issues, strict=True):
            if not item["loc"]:
                issue["detail"] = item["msg"]
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = MerchantIdentity.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
