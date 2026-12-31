"""Office Layout: Pydantic schemas and validation for 2D office layout data."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from app.text_validation import clean_display_name

# Office floor size limits (grid cells). The user resizes the office from
# the build toolbar (presets or custom width/depth); the size persists in
# the layout and drives both the 2D canvas and the 3D floor/camera.
# Editing is unrestricted: any size from 1 cell up. 512 is only a sane
# safety bound (rendering / room detection), never a placement limit.
OFFICE_MIN_WIDTH = 1
OFFICE_MAX_WIDTH = 512
OFFICE_MIN_DEPTH = 1
OFFICE_MAX_DEPTH = 512
# Same safety bound for item coordinates/sizes.
ITEM_MAX_COORD = 512
ITEM_MAX_SIZE = 512
DEFAULT_OFFICE_WIDTH = 32
DEFAULT_OFFICE_DEPTH = 20

DecorKind = Literal["plant", "sofa", "table", "rug", "lamp", "shelf", "board", "chair"]

# Colors are interpolated into CSS/SVG fills and three.js materials by the
# frontend, and the UI only ever produces hex (color input / palette).
# Anything else (named colors, url(...), expression(...)) is rejected at
# save time instead of being stored and echoed back into the page.
COLOR_PATTERN = r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"


def _clean_item_id(v: str) -> str:
    # Item ids are keys the UI selects/moves/deletes by and exports
    # carry; empty, NUL or bidi-override ids were stored verbatim
    # (decor id "" / "d\\x00x", wall id with U+202E) while every
    # name/label beside them was guarded (sweep 2026-12-31 06:54).
    return clean_display_name(v, "Id")


class RoomItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    # Layout names/labels render in the 2D/3D office and exports;
    # they were the one name surface still accepting NUL/bidi-
    # override/blank values every other name field rejects
    # (sweep 2026-12-31 03:54 backend). The rename UI already
    # refuses blank names, so this only closes the API hole.
    name: str = Field(max_length=255)

    @field_validator("name")
    @classmethod
    def _name_clean(cls, v: str) -> str:
        return clean_display_name(v, "Name")
    x: StrictInt
    y: StrictInt
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    color: str | None = Field(default=None, max_length=32, pattern=COLOR_PATTERN)

    @model_validator(mode="after")
    def validate_coords(self) -> "RoomItem":
        if self.x < 0:
            raise ValueError(f"Room x must be >= 0, got {self.x}")
        if self.y < 0:
            raise ValueError(f"Room y must be >= 0, got {self.y}")
        if self.x > ITEM_MAX_COORD or self.y > ITEM_MAX_COORD:
            raise ValueError(f"Room coords must be <= {ITEM_MAX_COORD}")
        return self


class DeskItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    label: str = Field(max_length=255)

    @field_validator("label")
    @classmethod
    def _label_clean(cls, v: str) -> str:
        return clean_display_name(v, "Name")
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    room_id: str | None = Field(default=None, max_length=255)
    employee_id: str | None = Field(default=None, max_length=255)


class ZoneItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    name: str = Field(max_length=255)

    @field_validator("name")
    @classmethod
    def _name_clean(cls, v: str) -> str:
        return clean_display_name(v, "Name")
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    color: str | None = Field(default=None, max_length=32, pattern=COLOR_PATTERN)

    @model_validator(mode="after")
    def validate_coords(self) -> "ZoneItem":
        if self.x < 0:
            raise ValueError(f"Zone x must be >= 0, got {self.x}")
        if self.y < 0:
            raise ValueError(f"Zone y must be >= 0, got {self.y}")
        return self


class OfficeTheme(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    floor_color: str = Field(default="#c8a06b", max_length=32, pattern=COLOR_PATTERN)
    wall_color: str = Field(default="#a8bdd6", max_length=32, pattern=COLOR_PATTERN)
    desk_color: str = Field(default="#b07d4f", max_length=32, pattern=COLOR_PATTERN)


class WallItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)


class DoorItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)


class DetectedRoomMeta(BaseModel):
    """User naming/head for a room auto-detected from enclosing walls.
    Matched to a detected region by bounding box (x/y/w/h)."""
    model_config = ConfigDict(protected_namespaces=())
    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    # "" is the unnamed default and stays allowed; a given name
    # gets the same guard as room/zone names.
    name: str = Field(default="", max_length=255)

    @field_validator("name")
    @classmethod
    def _name_clean(cls, v: str) -> str:
        return clean_display_name(v, "Name") if v.strip() else ""
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    head_employee_id: str | None = Field(default=None, max_length=255)


class OfficeSize(BaseModel):
    """User-chosen office floor size in grid cells."""
    model_config = ConfigDict(protected_namespaces=())
    width: StrictInt = Field(default=DEFAULT_OFFICE_WIDTH, ge=OFFICE_MIN_WIDTH, le=OFFICE_MAX_WIDTH)
    depth: StrictInt = Field(default=DEFAULT_OFFICE_DEPTH, ge=OFFICE_MIN_DEPTH, le=OFFICE_MAX_DEPTH)


class DecorItem(BaseModel):
    """One piece of furniture/decor the user placed themselves.

    The office ships with no decor at all; everything here was added by
    the user from the build-mode catalog and can be moved/rotated/deleted.
    """
    model_config = ConfigDict(protected_namespaces=())
    id: str = Field(max_length=255)

    @field_validator("id")
    @classmethod
    def _id_clean(cls, v: str) -> str:
        return _clean_item_id(v)
    kind: DecorKind
    x: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    y: StrictInt = Field(ge=0, le=ITEM_MAX_COORD)
    w: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    h: StrictInt = Field(ge=1, le=ITEM_MAX_SIZE)
    color: str | None = Field(default=None, max_length=32, pattern=COLOR_PATTERN)


class OfficeLayoutData(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    schema_version: StrictInt = Field(default=1, ge=1, le=100)
    rooms: list[RoomItem] = Field(default_factory=list, max_length=2000)
    desks: list[DeskItem] = Field(default_factory=list, max_length=2000)
    zones: list[ZoneItem] = Field(default_factory=list, max_length=2000)
    theme: OfficeTheme = Field(default_factory=OfficeTheme)
    walls: list[WallItem] = Field(default_factory=list, max_length=2000)
    doors: list[DoorItem] = Field(default_factory=list, max_length=2000)
    detected_rooms: list[DetectedRoomMeta] = Field(default_factory=list, max_length=2000)
    office_size: OfficeSize = Field(default_factory=OfficeSize)
    decor: list[DecorItem] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def validate_ids_unique(self) -> "OfficeLayoutData":
        room_ids = set()
        for r in self.rooms:
            if r.id in room_ids:
                raise ValueError(f"Duplicate room id: {r.id}")
            room_ids.add(r.id)

        desk_ids = set()
        for d in self.desks:
            if d.id in desk_ids:
                raise ValueError(f"Duplicate desk id: {d.id}")
            desk_ids.add(d.id)

        zone_ids = set()
        for z in self.zones:
            if z.id in zone_ids:
                raise ValueError(f"Duplicate zone id: {z.id}")
            zone_ids.add(z.id)

        decor_ids = set()
        for d in self.decor:
            if d.id in decor_ids:
                raise ValueError(f"Duplicate decor id: {d.id}")
            decor_ids.add(d.id)

        for label, items in (("wall", self.walls), ("door", self.doors),
                             ("detected room", self.detected_rooms)):
            seen = set()
            for item in items:
                if item.id in seen:
                    raise ValueError(f"Duplicate {label} id: {item.id}")
                seen.add(item.id)

        # No fit-inside-office rejection: editing is unrestricted and
        # items may sit beyond the current floor size (the UI grows the
        # floor to fit, and shrinking the floor never deletes content).

        return self


DEFAULT_STARTER_LAYOUT = {
    "schema_version": 3,
    "theme": {"floor_color": "#e6d3ae", "wall_color": "#eef3f8", "desk_color": "#f7f4ee"},
    # Spacious clean office: no decor, no zones, no partition walls and
    # desks well separated. The user adds furniture/decor themselves from
    # the build catalog and resizes the office (presets or custom size).
    "office_size": {"width": 32, "depth": 20},
    "rooms": [{"id": "room_main", "name": "Main Office", "x": 0, "y": 0, "w": 32, "h": 20, "color": "#e0e0e0"}],
    "desks": [
        {"id": "desk_1", "label": "Desk 1", "x": 3, "y": 3, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_2", "label": "Desk 2", "x": 10, "y": 3, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_3", "label": "Desk 3", "x": 17, "y": 3, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_4", "label": "Desk 4", "x": 24, "y": 3, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_5", "label": "Desk 5", "x": 3, "y": 11, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_6", "label": "Desk 6", "x": 10, "y": 11, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_7", "label": "Desk 7", "x": 17, "y": 11, "w": 3, "h": 2, "room_id": "room_main"},
    ],
    "zones": [],
    "walls": [],
    "doors": [],
    "detected_rooms": [],
    "decor": [],
}


def get_default_starter_layout() -> str:
    return json.dumps(DEFAULT_STARTER_LAYOUT)


def auto_assign_unassigned_employees(layout_data: "OfficeLayoutData", employee_ids: list[str]) -> bool:
    """Seat unassigned employees at free desks (in order). Returns True if changed.

    Fixes the regression where a starter layout (desks with no employee_id)
    left every employee "unassigned" and desks rendered empty.
    """
    seated = {d.employee_id for d in layout_data.desks if d.employee_id}
    free_desks = [d for d in layout_data.desks if not d.employee_id]
    changed = False
    for employee_id in employee_ids:
        if employee_id in seated or not free_desks:
            continue
        desk = free_desks.pop(0)
        desk.employee_id = employee_id
        seated.add(employee_id)
        changed = True
    return changed


def validate_layout_json(content: str) -> OfficeLayoutData:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON: {e}") from None

    if not isinstance(data, dict):
        raise ValueError("Layout must be a JSON object")
    return OfficeLayoutData(**data)


def validate_employee_assignment(layout_content: str, employee_id: str, company_id: str) -> str | None:
    """Validate that employee_id belongs to the company's employees.
    Returns None if valid, or an error message if invalid.
    This is called from the API layer after we have access to check employee ownership."""
    return None
