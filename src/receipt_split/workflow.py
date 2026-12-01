from pydantic import JsonValue

from .merchant_identity import service as merchant_identity
from .callback_buckets import service as callback_buckets
from .merger_roster import service as merger_roster
from .exposure_dedupe import service as exposure_dedupe
from .allocation_health import service as allocation_health
from .experiment_bill import service as experiment_bill
from .documents import read_scenario
from .receipt import seal

STAGES = {
    "merchant_identity": merchant_identity,
    "callback_buckets": callback_buckets,
    "merger_roster": merger_roster,
    "exposure_dedupe": exposure_dedupe,
    "allocation_health": allocation_health,
    "experiment_bill": experiment_bill,
}
CASE_FIELDS = set(
    [
        "alpha",
        "experiment",
        "exposures",
        "merchants",
        "mergers",
        "min_exposures",
        "salt",
        "share",
    ]
)


class WorkflowError(ValueError):
    def __init__(self, code, stage=None, fields=None):
        super().__init__(code)
        self.payload = dict(code=code, stage=stage, fields=fields or [])
        self.code = code
        self.fields = self.payload["fields"]


def known_fields():
    return sorted(CASE_FIELDS)


def run(
    values: dict[str, JsonValue], *, stop_at: str | None = None, summary: bool = False
):
    if difference := sorted(CASE_FIELDS ^ values.keys()):
        raise WorkflowError(
            "INVALID_DOCUMENT",
            fields=[
                dict(field=k, kind="missing" if k in CASE_FIELDS else "unexpected")
                for k in difference
            ],
        )
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    records, document = [], values.copy()
    for stage in STAGES:
        record = probe(stage, document)
        records.append(record)
        document.update(record["data"])
        if stage == stop_at:
            break
    receipt = seal(
        values, records, record["data"], completed=stage == "experiment_bill"
    )
    return (
        {key: receipt[key] for key in ("result", "receipt_sha256", "completed")}
        if summary
        else receipt
    )


def probe(name, values=None):
    if name not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", name)
    if values is None:
        return run(read_scenario("regular"), stop_at=name)["stages"][-1]
    try:
        return STAGES[name].inspect(values)
    except ValueError as exc:
        raise WorkflowError(
            "STAGE_INPUT_REJECTED", name, getattr(exc, "fields", [])
        ) from exc
