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


POLICY = (
    "并户商户只保留一个稳定版次；并户前回访不得改判，冲突账户暂缓发号，"
    "调整后比例不可比的批次整体暂缓，历史回访按原组织对账不丢失。"
)
STAGE = "merger_roster"
VARIANTS = ("test", "control")


class MergersValueItem(TypedDict):
    merchant: StrictStr
    groups: list[StrictStr]


class AssignmentsValueItem(TypedDict):
    account: StrictStr
    bucket: StrictInt
    group: StrictStr
    variant: StrictStr


class ExposuresValueItem(TypedDict):
    account: StrictStr
    id: StrictStr
    variant: StrictStr


class MergerRoster(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    mergers: list[MergersValueItem]
    assignments: list[AssignmentsValueItem]
    exposures: list[ExposuresValueItem]
    experiment: StrictStr
    salt: StrictStr
    share: StrictInt
    min_exposures: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (self.experiment.strip() and self.salt.strip()):
            raise ValueError("并户分桶必须声明实验与种子")
        if not (0 <= self.share <= 10000):
            raise ValueError("分流按基点计，须落在 0 到 10000")
        if self.min_exposures <= 0:
            raise ValueError("比例可比的最小回访量必须为正")
        if not (
            all(
                a["variant"] in VARIANTS and 0 <= a["bucket"] < 10000
                for a in self.assignments
            )
        ):
            raise ValueError("分桶表出现非法配置或桶号")
        if not (
            len({a["account"] for a in self.assignments}) == len(self.assignments)
        ):
            raise ValueError("同账户在并户核对前须绑定唯一版本")
        if not (all(row["variant"] in VARIANTS for row in self.exposures)):
            raise ValueError("回访日志必须记录已知试验版本")
        if not (all(row["id"].strip() for row in self.exposures)):
            raise ValueError("回访追踪键必填")
        merchant_names = [row["merchant"] for row in self.mergers]
        if len(set(merchant_names)) != len(merchant_names):
            raise ValueError("并户商户不能重复登记")
        joined_groups: list[str] = []
        for row in self.mergers:
            groups = row["groups"]
            if len(groups) < 2 or any(not g.strip() for g in groups):
                raise ValueError("并户至少涉及两个有效组织")
            if len(set(groups)) != len(groups):
                raise ValueError("同一并户内组织不能重复")
            joined_groups.extend(groups)
        if len(set(joined_groups)) != len(joined_groups):
            raise ValueError("一个组织只能并入一个并户商户")
        known = {a["group"] for a in self.assignments}
        if unknown := sorted(set(joined_groups) - known):
            raise ValueError(f"并户组织缺少分桶凭据: {','.join(unknown)}")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> MergerRoster:
    try:
        return MergerRoster.model_validate(values)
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
    model = MergerRoster.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
