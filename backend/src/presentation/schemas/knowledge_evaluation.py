from pydantic import BaseModel, ConfigDict, Field, StrictBool


class ReviewJudgments(BaseModel):
    model_config = ConfigDict(extra='forbid')
    citation_supported: StrictBool | None = None
    rules_satisfied: StrictBool | None = None
    unknowns_visible: StrictBool | None = None
    outside_scope_preserved: StrictBool | None = None


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    judgments: ReviewJudgments
    notes: str = Field(default='', max_length=4000)
