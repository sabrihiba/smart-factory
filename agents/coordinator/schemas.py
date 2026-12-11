from pydantic import BaseModel, Field

from shared.enums import ActionType


class CoordinatorAnalysis(BaseModel):
    summary: str = Field(
        min_length=1,
        description="Summary of the industrial situation.",
    )

    recommended_action: ActionType = Field(
        description="Recommended production action.",
    )

    consult_planning: bool = Field(
        description="Whether the planning agent should be consulted.",
    )

    consult_resources: bool = Field(
        description="Whether the resource agent should be consulted.",
    )

    missing_information: list[str] = Field(
        default_factory=list,
        description="Information required for further decisions.",
    )

    explanation: str = Field(
        min_length=1,
        description="Explanation of the recommendation.",
    )
