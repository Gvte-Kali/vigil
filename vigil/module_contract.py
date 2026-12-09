"""Declarative module API. Validation never loads or executes a module."""

import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


ScopeKind = Literal["snapshot", "partition", "directory", "files", "evidence", "source", "object"]
ResultKind = Literal["observation", "negative", "measurement", "unavailable", "error", "partial"]
RunState = Literal["queued", "running", "completed", "partial", "failed", "cancelled", "interrupted", "blocked"]
Scalar = str | int | float | bool | None
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")]
Label = Annotated[str, Field(min_length=1, max_length=160)]
Count = Annotated[int, Field(ge=0, le=2**63 - 1)]
MAX_PAYLOAD = 65_536


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Labels(ContractModel):
    fr: Label
    en: Label


class ScalarField(ContractModel):
    type: Literal["text", "integer", "number", "boolean"]
    label: Labels
    required: bool = True
    minimum: int | float | None = None
    maximum: int | float | None = None
    unit: Label | None = None

    @model_validator(mode="after")
    def bounds(self):
        if self.minimum is not None or self.maximum is not None:
            if self.type not in ("integer", "number"):
                raise ValueError("bounds require a numeric field")
            if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
                raise ValueError("minimum exceeds maximum")
        return self

    def accepts(self, value):
        accepted = {"text": (str,), "integer": (int,), "number": (int, float), "boolean": (bool,)}
        if type(value) not in accepted[self.type]:
            return False
        return ((not isinstance(value, float) or math.isfinite(value))
                and (self.minimum is None or value >= self.minimum)
                and (self.maximum is None or value <= self.maximum))


def validate_fields(schema, values, *, partial=False):
    if not isinstance(values, dict) or set(values) - set(schema):
        raise ValueError("unexpected module fields")
    for key, field in schema.items():
        if key in values:
            if not field.accepts(values[key]):
                raise ValueError(f"invalid value for {key}")
        elif field.required and not partial:
            raise ValueError(f"missing field: {key}")
    encoded = json.dumps(values, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    if len(encoded) > MAX_PAYLOAD:
        raise ValueError("module payload exceeds 64 KiB")
    return encoded


class ResultSchema(ContractModel):
    version: Annotated[int, Field(ge=1)]
    label: Labels
    fields: dict[Key, ScalarField] = Field(max_length=64)
    columns: list[Key] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def declared_columns(self):
        if len(set(self.columns)) != len(self.columns) or set(self.columns) - set(self.fields):
            raise ValueError("presentation columns must be distinct declared fields")
        return self


class ModuleContract(ContractModel):
    scopes: list[ScopeKind] = Field(min_length=1, max_length=7)
    parameters: dict[Key, ScalarField] = Field(default_factory=dict, max_length=64)
    results: dict[Key, ResultSchema] = Field(min_length=1, max_length=32)
    progress: Literal["items", "bytes", "indeterminate"]
    cancellation: Literal["cooperative"] = "cooperative"

    @model_validator(mode="after")
    def unique_scopes(self):
        if len(set(self.scopes)) != len(self.scopes):
            raise ValueError("duplicate module scope")
        return self


class InputScope(ContractModel):
    """Opaque references resolved and issued by the Core, never filesystem paths."""

    kind: ScopeKind
    references: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        min_length=1, max_length=256,
    )


class RegistryScope(ContractModel):
    """Compact persisted descriptor; registry rows must be checked separately.

    Deliberately separate from InputScope until the portable archive format
    supports the full registry. Never treat a digest as a live access grant.
    """
    kind: ScopeKind
    representation: Literal["registry_v1"] = "registry_v1"
    count: Annotated[int, Field(ge=1, le=10000)]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Coverage(ContractModel):
    examined: Count
    total: Count | None = None

    @model_validator(mode="after")
    def valid_total(self):
        if self.total is not None and self.examined > self.total:
            raise ValueError("examined exceeds total")
        return self


class Diagnostic(ContractModel):
    code: Key
    message: Annotated[str, Field(min_length=1, max_length=2000)]


class Finding(ContractModel):
    kind: ResultKind
    schema_id: Key
    target: Annotated[str, Field(min_length=1, max_length=256)]
    coverage: Coverage
    fields: dict[Key, Scalar] = Field(default_factory=dict, max_length=64)
    diagnostic: Diagnostic | None = None

    def validate_for(self, contract):
        if self.schema_id not in contract.results:
            raise ValueError("unknown result schema")
        if self.kind in ("unavailable", "error", "partial") and self.diagnostic is None:
            raise ValueError("diagnostic required for an incomplete result")
        if self.kind == "negative" and (
            self.coverage.total is None or self.coverage.examined != self.coverage.total
        ):
            raise ValueError("negative result requires complete known coverage")
        if self.kind in ("unavailable", "error"):
            if self.fields:
                raise ValueError("unavailable or erroneous result cannot publish values")
            return "{}"
        if self.kind == "measurement" and not any(type(value) in (int, float) for value in self.fields.values()):
            raise ValueError("measurement requires a numeric value")
        return validate_fields(contract.results[self.schema_id].fields, self.fields, partial=self.kind == "partial")


class Progress(ContractModel):
    unit: Literal["items", "bytes"]
    coverage: Coverage


class Provenance(ContractModel):
    """Values captured by the Core before execution."""

    method: Label
    tools: dict[Key, Label] = Field(default_factory=dict, max_length=32)
    signatures: dict[Key, Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]] = Field(
        default_factory=dict, max_length=32,
    )
