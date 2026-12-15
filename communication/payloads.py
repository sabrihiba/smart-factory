from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[str, Field(min_length=1, pattern=r"\S")]
ErrorCode = Literal["agent_failure", "timeout", "invalid_reply"]


class ProposalDisposition(BaseModel):
    """Reference the proposal being accepted or rejected."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: Identifier
    request_id: Identifier
    negotiation_id: Identifier
    round_number: int = Field(ge=1, strict=True)
    reason: str | None = None


class ErrorPayload(BaseModel):
    """Safe diagnostics for a failed call or invalid reply."""

    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    error_type: Identifier
    request_id: Identifier | None = None
    negotiation_id: Identifier | None = None
    round_number: int | None = Field(default=None, ge=1, strict=True)
    proposal_id: Identifier | None = None

    @model_validator(mode="after")
    def require_complete_reference(self) -> "ErrorPayload":
        fields = (self.request_id, self.negotiation_id, self.round_number)
        if any(value is not None for value in (*fields, self.proposal_id)) and any(
            value is None for value in fields
        ):
            raise ValueError(
                "An error reference requires request, negotiation, and round."
            )
        return self

    @classmethod
    def from_exception(
        cls,
        error: Exception,
        *,
        code: ErrorCode | None = None,
        request_id: str | None = None,
        negotiation_id: str | None = None,
        round_number: int | None = None,
        proposal_id: str | None = None,
    ) -> "ErrorPayload":
        if code is None:
            code = "timeout" if isinstance(error, TimeoutError) else "agent_failure"
        return cls(
            code=code,
            error_type=type(error).__name__,
            request_id=request_id,
            negotiation_id=negotiation_id,
            round_number=round_number,
            proposal_id=proposal_id,
        )
