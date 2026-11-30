"""MVP gateway contracts; no execution or network dependencies."""
from typing import Literal
from datetime import date
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class GatewayRequest(Contract):
    trace_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    question: str = Field(min_length=1)

class Intent(Contract):
    measures: tuple[str, ...] = Field(min_length=1)
    dimensions: tuple[str, ...] = ()
    date_from: date | None = None
    date_to: date | None = None
    filters: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def dates_valid(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not exceed date_to")
        return self

class CompiledQuery(Contract):
    trace_id: str = Field(min_length=1)
    sql: str = Field(min_length=1)
    dialect: Literal["postgres"] = "postgres"
    parameters: tuple[str | int | float | bool | None, ...] = ()

class ValidationOutcome(Contract):
    passed: bool
    errors: tuple[str, ...] = ()

    @model_validator(mode="after")
    def consistent(self):
        if self.passed == bool(self.errors):
            raise ValueError("failed validation requires errors; passed validation cannot contain errors")
        return self

class GatewayResult(Contract):
    trace_id: str = Field(min_length=1)
    status: Literal["success", "rejected", "error"]
    sql_validation: ValidationOutcome | None = None
    result_validation: ValidationOutcome | None = None
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[str | int | float | bool | None, ...], ...] = ()
    errors: tuple[str, ...] = ()

    @model_validator(mode="after")
    def consistent(self):
        if self.status == "success":
            if not self.sql_validation or not self.sql_validation.passed or not self.result_validation or not self.result_validation.passed or self.errors:
                raise ValueError("success requires both validations to pass")
            if any(len(row) != len(self.columns) for row in self.rows):
                raise ValueError("row width does not match columns")
        elif self.rows or not self.errors:
            raise ValueError("failed results must not expose rows and must include errors")
        return self
