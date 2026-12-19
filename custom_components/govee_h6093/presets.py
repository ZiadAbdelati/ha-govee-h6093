"""Persistent user-defined custom presets for the Govee H6093 projector."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .const import CUSTOM_PRESET_PREFIX, DOMAIN
from .state import LayerState, ProjectorState, RGBColor

STORAGE_KEY = f"{DOMAIN}.custom_presets"
STORAGE_VERSION = 1


def format_custom_preset_label(name: str) -> str:
    """Normalize a preset name into its Effect dropdown label ('★ <Name>')."""
    cleaned = name.strip()
    if cleaned.startswith(CUSTOM_PRESET_PREFIX):
        cleaned = cleaned[len(CUSTOM_PRESET_PREFIX) :].strip()
    elif cleaned.startswith("★"):
        cleaned = cleaned[1:].strip()
    if not cleaned:
        raise ValueError("Preset name cannot be empty")
    return f"{CUSTOM_PRESET_PREFIX}{cleaned}"


def _serialize_layer(layer: LayerState) -> dict[str, Any]:
    return {
        "enabled": bool(layer.enabled),
        "brightness": max(0, min(100, int(layer.brightness))),
        "mode": layer.mode if 1 <= int(layer.mode) <= 4 else 1,
        "speed": max(0, min(100, int(layer.speed))),
        "colors": [[int(r), int(g), int(b)] for r, g, b in layer.colors[:8]],
    }


def _deserialize_colors(raw: Any, fallback: list[RGBColor]) -> list[RGBColor]:
    if not isinstance(raw, list):
        return list(fallback)
    parsed: list[RGBColor] = []
    for item in raw[:8]:
        if isinstance(item, (list, tuple)) and len(item) == 3:
            try:
                parsed.append(
                    (
                        max(0, min(255, int(item[0]))),
                        max(0, min(255, int(item[1]))),
                        max(0, min(255, int(item[2]))),
                    )
                )
            except (TypeError, ValueError):
                continue
    return parsed or list(fallback)


def _deserialize_layer(data: Any, fallback: LayerState) -> LayerState:
    if not isinstance(data, dict):
        return LayerState(
            enabled=fallback.enabled,
            brightness=fallback.brightness,
            mode=fallback.mode,
            speed=fallback.speed,
            colors=list(fallback.colors),
        )
    mode = int(data.get("mode", fallback.mode))
    return LayerState(
        enabled=bool(data.get("enabled", fallback.enabled)),
        brightness=max(0, min(100, int(data.get("brightness", fallback.brightness)))),
        mode=mode if 1 <= mode <= 4 else 1,
        speed=max(0, min(100, int(data.get("speed", fallback.speed)))),
        colors=_deserialize_colors(data.get("colors"), fallback.colors),
    )


@dataclass(slots=True)
class CustomPreset:
    """A saved snapshot of H6093 visual (and optional brightness/sound) settings."""

    label: str
    aurora_speed: int
    aurora_direction: int
    wave: LayerState
    light_flow: LayerState
    stars_enabled: bool
    stars_brightness: int
    stars_blinking: bool
    stars_blinking_rate: int
    stars_orbit: bool
    stars_orbit_speed: int
    brightness: int | None = None
    music_id: int | None = None
    volume: int | None = None

    @classmethod
    def from_state(
        cls,
        name: str,
        state: ProjectorState,
        *,
        include_brightness: bool = True,
        include_sound: bool = False,
    ) -> CustomPreset:
        """Capture the projector's current state as a reusable custom preset."""
        label = format_custom_preset_label(name)
        return cls(
            label=label,
            aurora_speed=max(0, min(100, int(state.aurora_speed))),
            aurora_direction=1 if state.aurora_direction else 0,
            wave=LayerState(
                enabled=bool(state.wave.enabled),
                brightness=max(0, min(100, int(state.wave.brightness))),
                mode=state.wave.mode if 1 <= state.wave.mode <= 4 else 1,
                speed=max(0, min(100, int(state.wave.speed))),
                colors=list(state.wave.colors) or [(255, 255, 255)],
            ),
            light_flow=LayerState(
                enabled=bool(state.light_flow.enabled),
                brightness=max(0, min(100, int(state.light_flow.brightness))),
                mode=state.light_flow.mode if 1 <= state.light_flow.mode <= 4 else 1,
                speed=max(0, min(100, int(state.light_flow.speed))),
                colors=list(state.light_flow.colors) or [(255, 255, 255)],
            ),
            stars_enabled=bool(state.stars.enabled),
            stars_brightness=max(0, min(100, int(state.stars.brightness))),
            stars_blinking=bool(state.stars.blinking),
            stars_blinking_rate=max(0, min(100, int(state.stars.blinking_rate))),
            stars_orbit=bool(state.stars.orbit),
            stars_orbit_speed=max(0, min(100, int(state.stars.orbit_speed))),
            brightness=max(0, min(100, int(state.brightness))) if include_brightness else None,
            music_id=(
                max(0, min(18, int(state.music_id)))
                if include_sound and state.local_sound_enabled
                else (0 if include_sound else None)
            ),
            volume=max(0, min(100, int(state.volume))) if include_sound else None,
        )

    def apply_to_state(self, state: ProjectorState) -> None:
        """Apply this preset's visual parameters onto `state`."""
        state.aurora_speed = self.aurora_speed
        state.aurora_direction = self.aurora_direction
        state.wave = LayerState(
            enabled=self.wave.enabled,
            brightness=self.wave.brightness,
            mode=self.wave.mode,
            speed=self.wave.speed,
            colors=list(self.wave.colors),
        )
        state.light_flow = LayerState(
            enabled=self.light_flow.enabled,
            brightness=self.light_flow.brightness,
            mode=self.light_flow.mode,
            speed=self.light_flow.speed,
            colors=list(self.light_flow.colors),
        )
        state.stars.enabled = self.stars_enabled
        state.stars.brightness = self.stars_brightness
        state.stars.blinking = self.stars_blinking
        state.stars.blinking_rate = self.stars_blinking_rate
        state.stars.orbit = self.stars_orbit
        state.stars.orbit_speed = self.stars_orbit_speed

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict for HA storage."""
        data: dict[str, Any] = {
            "label": self.label,
            "aurora_speed": self.aurora_speed,
            "aurora_direction": self.aurora_direction,
            "wave": _serialize_layer(self.wave),
            "light_flow": _serialize_layer(self.light_flow),
            "stars_enabled": self.stars_enabled,
            "stars_brightness": self.stars_brightness,
            "stars_blinking": self.stars_blinking,
            "stars_blinking_rate": self.stars_blinking_rate,
            "stars_orbit": self.stars_orbit,
            "stars_orbit_speed": self.stars_orbit_speed,
        }
        if self.brightness is not None:
            data["brightness"] = self.brightness
        if self.music_id is not None:
            data["music_id"] = self.music_id
        if self.volume is not None:
            data["volume"] = self.volume
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CustomPreset:
        """Deserialize a CustomPreset from stored JSON data."""
        defaults = ProjectorState()
        label = format_custom_preset_label(str(data["label"]))
        brightness_raw = data.get("brightness")
        music_raw = data.get("music_id")
        volume_raw = data.get("volume")
        return cls(
            label=label,
            aurora_speed=max(0, min(100, int(data.get("aurora_speed", defaults.aurora_speed)))),
            aurora_direction=1 if data.get("aurora_direction", defaults.aurora_direction) else 0,
            wave=_deserialize_layer(data.get("wave"), defaults.wave),
            light_flow=_deserialize_layer(data.get("light_flow"), defaults.light_flow),
            stars_enabled=bool(data.get("stars_enabled", defaults.stars.enabled)),
            stars_brightness=max(
                0, min(100, int(data.get("stars_brightness", defaults.stars.brightness)))
            ),
            stars_blinking=bool(data.get("stars_blinking", defaults.stars.blinking)),
            stars_blinking_rate=max(
                0, min(100, int(data.get("stars_blinking_rate", defaults.stars.blinking_rate)))
            ),
            stars_orbit=bool(data.get("stars_orbit", defaults.stars.orbit)),
            stars_orbit_speed=max(
                0, min(100, int(data.get("stars_orbit_speed", defaults.stars.orbit_speed)))
            ),
            brightness=(
                max(0, min(100, int(brightness_raw))) if brightness_raw is not None else None
            ),
            music_id=max(0, min(18, int(music_raw))) if music_raw is not None else None,
            volume=max(0, min(100, int(volume_raw))) if volume_raw is not None else None,
        )


class CustomPresetStore:
    """In-memory + Home Assistant persistent store for user-defined custom presets."""

    def __init__(self, store: Any | None = None) -> None:
        """Initialize with an optional Home Assistant Store instance."""
        self._store = store
        self._presets: dict[str, CustomPreset] = {}

    @property
    def presets(self) -> dict[str, CustomPreset]:
        """Return saved custom presets sorted alphabetically by label."""
        return dict(sorted(self._presets.items(), key=lambda kv: kv[0].lower()))

    def labels(self) -> list[str]:
        """Return sorted preset labels."""
        return sorted(self._presets.keys(), key=str.lower)

    def get(self, name_or_label: str) -> CustomPreset | None:
        """Look up a preset by exact label or unprefixed name."""
        if name_or_label in self._presets:
            return self._presets[name_or_label]
        try:
            label = format_custom_preset_label(name_or_label)
        except ValueError:
            return None
        return self._presets.get(label)

    async def async_load(self) -> None:
        """Load persisted presets from Home Assistant storage."""
        if self._store is None:
            return
        raw = await self._store.async_load()
        if not isinstance(raw, dict):
            return
        loaded: dict[str, CustomPreset] = {}
        for item in raw.get("presets", []):
            if not isinstance(item, dict) or "label" not in item:
                continue
            try:
                preset = CustomPreset.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
            loaded[preset.label] = preset
        self._presets = loaded

    async def async_save_preset(self, preset: CustomPreset) -> CustomPreset:
        """Save or overwrite a custom preset and persist to disk."""
        self._presets[preset.label] = preset
        await self._async_persist()
        return preset

    async def async_delete_preset(self, name_or_label: str) -> str | None:
        """Delete a custom preset by name or label. Returns deleted label or None."""
        existing = self.get(name_or_label)
        if existing is None:
            return None
        del self._presets[existing.label]
        await self._async_persist()
        return existing.label

    async def _async_persist(self) -> None:
        if self._store is None:
            return
        payload = {"presets": [p.to_dict() for p in self.presets.values()]}
        await self._store.async_save(payload)
