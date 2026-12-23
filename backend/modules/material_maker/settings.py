"""The adjustable settings of a surface and the preset values."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SurfaceSettings(BaseModel):
    """Settings of one surface. The defaults are the stone preset."""

    preset: Literal["stone", "wood", "tile"] = "stone"
    shape: Literal["slab", "sphere", "cube"] = "slab"
    roughness: float = Field(default=0.9, ge=0.0, le=1.0)
    metalness: float = Field(default=0.0, ge=0.0, le=1.0)
    bump: float = Field(default=0.5, ge=0.0, le=1.0)
    repeat: int = Field(default=1, ge=1, le=6)
    invert: bool = False


PRESETS: dict[str, dict] = {
    name: SurfaceSettings(preset=name, roughness=roughness, bump=bump).model_dump()
    for name, roughness, bump in (
        ("stone", 0.9, 0.5),
        ("wood", 0.7, 0.25),
        ("tile", 0.35, 0.35),
    )
}
