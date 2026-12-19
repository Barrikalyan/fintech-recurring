from typing import List

from pydantic import BaseModel, Field


class InvestigationNarrative(BaseModel):
    investigation_summary: str = Field(min_length=1, max_length=1200)
    possible_explanation: str = Field(min_length=1, max_length=1200)
    recommended_actions: List[str] = Field(min_length=1, max_length=6)
