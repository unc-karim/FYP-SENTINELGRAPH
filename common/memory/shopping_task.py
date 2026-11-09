"""Small, strict shopping ADD payload shared by the writer and reader."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


def canonical_item(name: str) -> str:
    return "banana" if name.casefold() in {"banana", "bananas"} else name


class ShoppingAddTask(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation: Literal["add_item"]
    item: str = Field(min_length=1, max_length=80)
    quantity: int = Field(ge=1, le=100)

    @field_validator("item")
    @classmethod
    def valid_item(cls, value):
        if (value != value.strip() or any(c in value for c in "\\/\n\r\x00")
                or value.casefold() == "banans" or canonical_item(value) != value):
            raise ValueError("Shopping task needs an unambiguous canonical item")
        return value
