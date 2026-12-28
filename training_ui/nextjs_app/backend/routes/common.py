from fastapi import HTTPException
from pydantic import BaseModel


class Ok(BaseModel):
    ok: bool = True
    message: str = ""


def validate_page_size(page_size: int) -> None:
    if page_size not in {20, 50, 100, 1000}:
        raise HTTPException(400, "page_size must be one of 20, 50, 100, or 1000")
