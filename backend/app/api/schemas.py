from pydantic import BaseModel, Field


class FinanceRequest(BaseModel):
    lender_ref: str = Field(min_length=1, max_length=120, pattern=r".*\S.*")
