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


POLICY = "同曝光键重复只保留一次。键冲突或分桶与实发版次不一致进入隔离。"
STAGE = "exposure_dedupe"


class ExposuresValueItem(TypedDict):
    account: StrictStr
    id: StrictStr
    variant: StrictStr


class AssignmentsValueItem(TypedDict):
    account: StrictStr
    bucket: StrictInt
    group: StrictStr
    variant: StrictStr


class ExposureDedupe(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    exposures: list[ExposuresValueItem]
    assignments: list[AssignmentsValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (all(row["id"] for row in self.exposures)):
            raise ValueError("曝光追踪键必填")
        if not (
            all(
                a["variant"] in ("test", "control") and 0 <= a["bucket"] < 10000
                for a in self.assignments
            )
        ):
            raise ValueError("分桶表出现非法配置或桶号")
        if not (len({a["account"] for a in self.assignments}) == len(self.assignments)):
            raise ValueError("同账户在曝光核验前须绑定唯一版本")
        if not (all(row["variant"] in ("test", "control") for row in self.exposures)):
            raise ValueError("日志必须记录已知试验版本")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> ExposureDedupe:
    try:
        return ExposureDedupe.model_validate(values)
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
    model = ExposureDedupe.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
