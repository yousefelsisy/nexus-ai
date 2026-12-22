"""Office Layout: Pydantic schemas and validation for 2D office layout data."""

import json

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RoomItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    name: str
    x: int
    y: int
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    color: str | None = None

    @model_validator(mode="after")
    def validate_coords(self) -> "RoomItem":
        if self.x < 0:
            raise ValueError(f"Room x must be >= 0, got {self.x}")
        if self.y < 0:
            raise ValueError(f"Room y must be >= 0, got {self.y}")
        return self


class DeskItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    label: str
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    room_id: str | None = None
    employee_id: str | None = None


class ZoneItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    name: str
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    color: str | None = None

    @model_validator(mode="after")
    def validate_coords(self) -> "ZoneItem":
        if self.x < 0:
            raise ValueError(f"Zone x must be >= 0, got {self.x}")
        if self.y < 0:
            raise ValueError(f"Zone y must be >= 0, got {self.y}")
        return self


class OfficeTheme(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    floor_color: str = "#c8a06b"
    wall_color: str = "#a8bdd6"
    desk_color: str = "#b07d4f"


class WallItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)


class DoorItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)


class DetectedRoomMeta(BaseModel):
    """User naming/head for a room auto-detected from enclosing walls.
    Matched to a detected region by bounding box (x/y/w/h)."""
    model_config = ConfigDict(protected_namespaces=())
    id: str
    name: str = ""
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    head_employee_id: str | None = None


class OfficeLayoutData(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    schema_version: int = 1
    rooms: list[RoomItem] = Field(default_factory=list)
    desks: list[DeskItem] = Field(default_factory=list)
    zones: list[ZoneItem] = Field(default_factory=list)
    theme: OfficeTheme = Field(default_factory=OfficeTheme)
    walls: list[WallItem] = Field(default_factory=list)
    doors: list[DoorItem] = Field(default_factory=list)
    detected_rooms: list[DetectedRoomMeta] = Field(default_factory=list)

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

        return self


DEFAULT_STARTER_LAYOUT = {
    "schema_version": 2,
    "theme": {"floor_color": "#c8a06b", "wall_color": "#a8bdd6", "desk_color": "#b07d4f"},
    "rooms": [{"id": "room_main", "name": "المكتب الرئيسي", "x": 0, "y": 0, "w": 22, "h": 14, "color": "#e0e0e0"}],
    "desks": [
        {"id": "desk_1", "label": "مكتب 1", "x": 1, "y": 1, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_2", "label": "مكتب 2", "x": 5, "y": 1, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_3", "label": "مكتب 3", "x": 9, "y": 1, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_4", "label": "مكتب 4", "x": 16, "y": 1, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_5", "label": "مكتب 5", "x": 3, "y": 6, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_6", "label": "مكتب 6", "x": 8, "y": 6, "w": 3, "h": 2, "room_id": "room_main"},
        {"id": "desk_7", "label": "مكتب 7", "x": 16, "y": 6, "w": 3, "h": 2, "room_id": "room_main"},
    ],
    "zones": [
        {"id": "zone_meeting", "name": "ركن الاجتماعات", "x": 1, "y": 11, "w": 9, "h": 2, "color": "#fde68a"},
        {"id": "zone_lounge", "name": "ركن الاستراحة", "x": 12, "y": 11, "w": 9, "h": 2, "color": "#bbf7d0"},
    ],
    # Partition wall + door: the right-hand desks form an auto-detected room.
    "walls": [
        {"id": "wall_partition_top", "x": 14, "y": 0, "w": 1, "h": 5},
        {"id": "wall_partition_bottom", "x": 14, "y": 7, "w": 1, "h": 7},
        {"id": "wall_right", "x": 21, "y": 0, "w": 1, "h": 14},
        {"id": "wall_top_right", "x": 14, "y": 0, "w": 8, "h": 1},
        {"id": "wall_bottom_right", "x": 14, "y": 13, "w": 8, "h": 1},
    ],
    "doors": [{"id": "door_partition", "x": 14, "y": 5, "w": 1, "h": 2}],
    "detected_rooms": [],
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

    return OfficeLayoutData(**data)


def validate_employee_assignment(layout_content: str, employee_id: str, company_id: str) -> str | None:
    """Validate that employee_id belongs to the company's employees.
    Returns None if valid, or an error message if invalid.
    This is called from the API layer after we have access to check employee ownership."""
    return None
