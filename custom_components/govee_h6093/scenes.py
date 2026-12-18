"""Bundled offline scene catalog loader for the Govee H6093 projector."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

SCENES_FILE = Path(__file__).with_name("scenes.json")
CATEGORY_ORDER = ["Aurora", "Natural", "Relaxation", "Universe", "Emotion", "Festival"]


@dataclass(frozen=True, slots=True)
class PresetScene:
    """A single Govee H6093 preset scene."""

    label: str
    category: str
    name: str
    code: int
    scene_type: int
    param: str | None
    music_id: int


@lru_cache(maxsize=1)
def load_preset_scenes() -> dict[str, PresetScene]:
    """Load the bundled H6093 preset scenes ordered by category and name."""
    raw = json.loads(SCENES_FILE.read_text(encoding="utf-8"))
    order = {name: idx for idx, name in enumerate(CATEGORY_ORDER)}
    ranked = sorted(
        raw.get("scenes", []),
        key=lambda item: (order.get(item.get("category", ""), len(order)), item["name"].lower()),
    )

    scenes: dict[str, PresetScene] = {}
    for item in ranked:
        category = item.get("category", "")
        name = item["name"]
        label = f"{category} · {name}" if category else name
        if label in scenes:
            label = f"{label} ({item['code']})"
        scenes[label] = PresetScene(
            label=label,
            category=category,
            name=name,
            code=int(item["code"]),
            scene_type=int(item.get("type", 0)),
            param=item.get("param"),
            music_id=int(item.get("music_id", 0)),
        )
    return scenes
