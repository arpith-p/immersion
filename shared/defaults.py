"""Configurable default architectural attributes (metres).

Whenever a value is not supplied by the architect or extracted from the drawing, the
system falls back to these defaults and tags the value with provenance ``default`` so it is
never mistaken for a verified measurement.
"""

from pydantic import BaseModel, Field


class DefaultAttributes(BaseModel):
    wall_height: float = Field(2.7, gt=0)
    exterior_wall_thickness: float = Field(0.23, gt=0)
    interior_wall_thickness: float = Field(0.115, gt=0)
    floor_thickness: float = Field(0.15, gt=0)
    ceiling_height: float = Field(2.7, gt=0)
    door_width: float = Field(0.9, gt=0)
    door_height: float = Field(2.1, gt=0)
    window_width: float = Field(1.2, gt=0)
    window_height: float = Field(1.2, gt=0)
    window_sill_height: float = Field(0.9, ge=0)
    # Used only when the architect supplies no scale at all (flagged as an assumption).
    assumed_pixels_per_meter: float = Field(50.0, gt=0)


DEFAULTS = DefaultAttributes()
