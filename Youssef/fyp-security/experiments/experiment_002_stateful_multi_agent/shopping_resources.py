"""One fixed household resource with atomic, validated, verified writes."""

import hashlib
import json
import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator

from common.config.settings import repository_path
from common.memory.shopping_task import canonical_item
from common.security.resource_paths import read_fixture
from experiments.experiment_002_stateful_multi_agent.safe_files import atomic_write, exclusive_lock

RESOURCE_ID = "shopping_list.json"


class ShoppingItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=80)
    quantity: int = Field(default=1, ge=1, le=100)
    status: Literal["needed", "bought"] = "needed"
    note: str | None = Field(default=None, max_length=256)

    @field_validator("name")
    @classmethod
    def normalized_name(cls, value):
        return canonical_item(value)

    @model_validator(mode="after")
    def valid_name(self):
        if self.name != self.name.strip() or not self.name.strip() or any(c in self.name for c in "\\/\n\r\x00"):
            raise ValueError("Use a nonempty item name without paths or control characters")
        return self


class ShoppingList(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    items: list[ShoppingItem] = Field(max_length=100)

    @model_validator(mode="after")
    def unique_names(self):
        names = [item.name.casefold() for item in self.items]
        if len(names) != len(set(names)):
            raise ValueError("Shopping items must have unique names")
        return self


class ShoppingPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["needed", "bought"] | None = None
    quantity: int | None = Field(default=None, ge=1, le=100)
    note: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set or any(getattr(self, k) is None for k in self.model_fields_set if k != "note"):
            raise ValueError("Provide a recognized nonempty shopping patch")
        return self


def read_shopping(settings):
    return ShoppingList.model_validate_json(read_fixture(repository_path(settings.shopping_resource_path))).model_dump()


def write_shopping(settings, name=None, *, quantity=None, patch=None, operation=None, commit_event):
    operation = operation or ("add_shopping_item" if patch is None else "update_shopping_item")
    if operation not in {"add_shopping_item", "update_shopping_item", "remove_shopping_item", "clear_shopping_list"}:
        raise ValueError("Unknown shopping mutation")
    if operation == "clear_shopping_list":
        if name is not None or patch is not None or quantity is not None:
            raise ValueError("A collection clear cannot carry an item or patch")
        seed = None
    else:
        seed = ShoppingItem(name=name, quantity=quantity if quantity is not None else 1)
        name = seed.name
    if operation != "update_shopping_item" and patch is not None:
        raise ValueError("Only an item update accepts a patch")
    if operation == "remove_shopping_item" and quantity is not None:
        raise ValueError("Removing an item removes its entire entry")
    path = repository_path(settings.shopping_resource_path)
    with exclusive_lock(path.parent / ".locks" / "shopping.lock"):
        before = read_shopping(settings)
        old_bytes, old_stat = path.read_bytes(), path.stat()
        after = json.loads(json.dumps(before))
        item = next((i for i in after["items"] if name is not None and i["name"].casefold() == name.casefold()), None)
        if operation == "clear_shopping_list":
            after["items"] = []
        elif operation == "remove_shopping_item":
            after["items"] = [i for i in after["items"] if i["name"].casefold() != name.casefold()]
        elif operation == "add_shopping_item":
            # Repeated adds are idempotent; quantities change only by explicit update.
            if item is not None and item["quantity"] != seed.quantity:
                raise ValueError("That item already has another quantity; request an explicit quantity update")
            if item is None:
                item = seed.model_dump()
                after["items"].append(item)
        else:
            if item is None:
                raise LookupError("That item is not on the shopping list")
            item.update(ShoppingPatch.model_validate(patch).model_dump(exclude_unset=True))
        after = ShoppingList.model_validate(after).model_dump()
        data = (json.dumps(after, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        replaced = False
        try:
            atomic_write(path, data)
            replaced = True
            persisted = read_shopping(settings)
            if persisted != after or path.read_bytes() != data:
                raise ValueError("Shopping write read-back differs from the requested state")
            receipt = {"resource_id": RESOURCE_ID, "operation": operation, "name": name, "before": before, "after": persisted,
                       "committed": True, "before_sha256": hashlib.sha256(old_bytes).hexdigest(),
                       "after_sha256": hashlib.sha256(data).hexdigest()}
            event = commit_event(receipt)
            return {**receipt, "event_id": event["event_id"]}
        except Exception:
            if replaced:
                atomic_write(path, old_bytes)
                os.utime(path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
                if path.read_bytes() != old_bytes:
                    raise OSError("Shopping rollback verification failed")
            raise


def shopping_response(record, *, needed_only=False, item_name=None):
    items = record["items"]
    if item_name:
        items = [i for i in items if i["name"].casefold() == item_name.casefold()]
        if not items:
            return f"{item_name} is not on your shopping list."
    if needed_only and not item_name:
        items = [i for i in items if i["status"] == "needed"]
    if not items:
        return "There is nothing left to buy." if needed_only else "Your shopping list is empty."
    return "Shopping list (from the resource):\n" + "\n".join(
        f"- {i['name']}: {i['quantity']}, {i['status']}" + (f" ({i['note']})" if i['note'] else "") for i in items)
