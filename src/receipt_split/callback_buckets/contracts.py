from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = "以公开配置和 UTF-8 商户身份做稳定分桶，同组织所有账户取同一桶。"
STAGE = "callback_buckets"


class IdentitiesValueItem(TypedDict):
    account: StrictStr
    group: StrictStr


class CallbackBuckets(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    identities: list[IdentitiesValueItem]
    experiment: StrictStr
    salt: StrictStr
    share: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (0 <= self.share <= 10000 and bool(self.experiment) and bool(self.salt)):
            raise ValueError("试验和种子必填，分流按基点计")
        if not (
            all(a["group"].strip() and a["account"].strip() for a in self.identities)
        ):
            raise ValueError("分流应绑定有效商户组和账户")
        if not (len({a["account"] for a in self.identities}) == len(self.identities)):
            raise ValueError("一次分流只接受一个商户账户映射")
        if not (len(self.experiment) <= 120 and len(self.salt) <= 120):
            raise ValueError("实验名和分流种子应受长度限制")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> CallbackBuckets:
    try:
        return CallbackBuckets.model_validate(values)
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
    model = CallbackBuckets.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
