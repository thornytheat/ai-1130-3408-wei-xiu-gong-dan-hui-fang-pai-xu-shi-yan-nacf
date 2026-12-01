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


POLICY = "核对有效曝光数、计划比例倾差和不应出现的极端分配。"
STAGE = "allocation_health"


class QualifiedExposuresValueItem(TypedDict):
    account: StrictStr
    id: StrictStr
    variant: StrictStr


class AllocationHealth(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    qualified_exposures: list[QualifiedExposuresValueItem]
    share: StrictInt
    min_exposures: StrictInt
    alpha: float

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            0 <= self.share <= 10000
            and self.min_exposures > 0
            and self.alpha > 0
            and all(
                x["variant"] in ("test", "control") for x in self.qualified_exposures
            )
        ):
            raise ValueError("曝光门槛、偏差阈值或版次不合法")
        if not (
            len({e["id"] for e in self.qualified_exposures})
            == len(self.qualified_exposures)
        ):
            raise ValueError("有效曝光只能按事件计一次")
        if not (all(row["account"].strip() for row in self.qualified_exposures)):
            raise ValueError("试验有效曝光必须能回查原商户")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> AllocationHealth:
    try:
        return AllocationHealth.model_validate(values)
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
    model = AllocationHealth.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
