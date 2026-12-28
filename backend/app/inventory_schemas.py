from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator
)

from uuid import UUID
from pydantic import StringConstraints

RecordKind = Literal[
    "item",
    "rental_configuration"
]


# Inventory creation model.

class InventoryItemCreate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=250
    )

    record_kind: RecordKind

    description: str | None = Field(
        default=None,
        max_length=5000
    )

    colors: str | None = Field(
        default=None,
        max_length=250
    )

    size: str | None = Field(
        default=None,
        max_length=250
    )

    occasion: str | None = Field(
        default=None,
        max_length=250
    )

    reason: str | None = Field(
        default=None,
        max_length=1000
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:

        value = value.strip()

        if not value:
            raise ValueError(
                "Inventory name cannot be empty"
            )

        return value


# Inventory update model.

class InventoryItemUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=250
    )

    description: str | None = Field(
        default=None,
        max_length=5000
    )

    colors: str | None = Field(
        default=None,
        max_length=250
    )

    size: str | None = Field(
        default=None,
        max_length=250
    )

    occasion: str | None = Field(
        default=None,
        max_length=250
    )

    reason: str | None = Field(
        default=None,
        max_length=1000
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str:

        if value is None or not value.strip():
            raise ValueError(
                "Inventory name cannot be empty"
            )

        return value.strip()

# Physical inventory quantity management.

class InventoryQuantityUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    quantity: Annotated[
        int,
        Field(
            strict=True,
            ge=0,
            le=2147483647
        )
    ] | None

    quantity_status: Literal[
        "employee_verified",
        "unknown"
    ]

    reason: str = Field(
        min_length=1,
        max_length=1000
    )

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:

        value = value.strip()

        if not value:
            raise ValueError(
                "A reason for the quantity change is required"
            )

        return value

    @model_validator(mode="after")
    def validate_quantity_status(self):

        if (
            self.quantity_status == "employee_verified"
            and self.quantity is None
        ):
            raise ValueError(
                "A verified quantity requires a physical count"
            )

        if (
            self.quantity_status == "unknown"
            and self.quantity is not None
        ):
            raise ValueError(
                "Unknown quantities must be null"
            )

        return self

ClassificationName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150
    )
]

ClassificationReason = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=1000
    )
]


class InventoryCategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ClassificationName
    parent_id: UUID | None = None
    reason: ClassificationReason


class InventoryCategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ClassificationName
    parent_id: UUID | None
    reason: ClassificationReason


class InventorySeasonWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ClassificationName
    reason: ClassificationReason


class InventoryClassificationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_ids: list[UUID] | None = Field(
        default=None,
        max_length=100
    )

    season_ids: list[UUID] | None = Field(
        default=None,
        max_length=100
    )

    reason: ClassificationReason

    @model_validator(mode="after")
    def validate_classifications(self):

        fields = self.model_fields_set

        if not fields.intersection(
            {"category_ids", "season_ids"}
        ):
            raise ValueError(
                "At least one classification must be submitted"
            )

        for field in ("category_ids", "season_ids"):

            if field not in fields:
                continue

            values = getattr(self, field)

            if values is None:
                raise ValueError(
                    f"{field} cannot be null"
                )

            if len(values) != len(set(values)):
                raise ValueError(
                    f"{field} cannot contain duplicate IDs"
                )

        return self