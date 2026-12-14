"""Versioned floor-plan decorations, separate from reservable resources."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FloorElement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=120)
    kind: Literal[
        "kitchen", "entrance", "window", "room", "hall", "restroom", "counter", "zone",
        "wall", "partition", "line", "dashed", "rectangle", "circle", "arrow", "text",
        "thick", "curve", "dashedCurve",
    ]
    name: str = Field(max_length=100)
    x: float = Field(ge=0, le=10000)
    y: float = Field(ge=0, le=10000)
    width: float = Field(gt=0, le=10000)
    height: float = Field(gt=0, le=10000)
    rotation: float = Field(ge=-180, le=180)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    stroke: float = Field(ge=1, le=16)
    bend: float | None = Field(default=None, ge=-100, le=100)
