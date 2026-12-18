"""State representation for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import DIRECTION_DOWN, MODE_GRADIENT

RGBColor = tuple[int, int, int]


@dataclass
class LayerState:
    """State for an aurora projection layer (Wave or Light Flow)."""

    enabled: bool = True
    brightness: int = 100  # 0..100
    mode: int = MODE_GRADIENT  # 1..4
    speed: int = 50  # 0..100
    colors: list[RGBColor] = field(default_factory=lambda: [(0, 255, 128)])

    def to_dict(self) -> dict[str, Any]:
        """Serialize layer state."""
        return {
            "enabled": self.enabled,
            "brightness": self.brightness,
            "mode": self.mode,
            "speed": self.speed,
            "colors": [list(rgb) for rgb in self.colors],
        }


@dataclass
class StarsState:
    """State for the H6093 laser stars layer."""

    enabled: bool = True
    brightness: int = 50  # 0..100
    blinking: bool = False
    blinking_rate: int = 50  # 0..100
    orbit: bool = True
    orbit_speed: int = 30  # 0..100


@dataclass
class ProjectorState:
    """Complete tracked local state for one H6093 projector."""

    power: bool = False
    brightness: int = 100  # global 0..100
    active_scene: str | None = None  # Preset scene label, or None when in Custom DIY mode

    aurora_speed: int = 30  # 0..100
    aurora_direction: int = DIRECTION_DOWN  # 0=Down, 1=Up

    wave: LayerState = field(
        default_factory=lambda: LayerState(
            enabled=True,
            brightness=100,
            mode=MODE_GRADIENT,
            speed=40,
            colors=[(0, 255, 128)],
        )
    )
    light_flow: LayerState = field(
        default_factory=lambda: LayerState(
            enabled=True,
            brightness=80,
            mode=MODE_GRADIENT,
            speed=40,
            colors=[(0, 120, 255)],
        )
    )
    stars: StarsState = field(default_factory=StarsState)

    music_id: int = 0  # 0 = Off, 1..18 = built-in track
    local_sound_enabled: bool = False
    volume: int = 50  # 0..100

    # Hardware configuration settings (register 0x30)
    pairing_prompt: bool = True
    quiet_start: bool = False
    dreamview_laser: bool = False
