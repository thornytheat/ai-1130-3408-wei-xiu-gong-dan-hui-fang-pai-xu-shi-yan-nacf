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


POLICY = "试验只有通过比例验收且无跨版本污染才签发账单，保留对账明细。"
STAGE = "experiment_bill"


class VariantCountsValue(TypedDict):
    control: StrictInt
    test: StrictInt


class QuarantinedExposuresValueItem(TypedDict):
    id: StrictStr
    reason: StrictStr


class ExperimentBill(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    allocation: StrictStr
    variant_counts: VariantCountsValue
    quarantined_exposures: list[QuarantinedExposuresValueItem]
    experiment: StrictStr

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            set(self.variant_counts) == {"test", "control"}
            and min(self.variant_counts.values()) >= 0
        ):
            raise ValueError("必须提供两个非负的版次统计值")
        if not (
            self.allocation
            in ("unexpected-variant", "await-volume", "allocation-drift", "balanced")
        ):
            raise ValueError("配额核验状态不受账单识别")
        if not (bool(self.experiment.strip())):
            raise ValueError("账单必须标记实验名")
        if not (
            len({e["id"] for e in self.quarantined_exposures})
            == len(self.quarantined_exposures)
        ):
            raise ValueError("所有有疑曝光只可记一项隔离")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> ExperimentBill:
    try:
        return ExperimentBill.model_validate(values)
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
    model = ExperimentBill.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
