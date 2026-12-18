"""Number entities (sliders) for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import H6093ConfigEntry
from .coordinator import H6093Controller
from .entity import H6093BaseEntity
from .state import ProjectorState


@dataclass(frozen=True, slots=True)
class H6093NumberDescription:
    """Descriptor for a projector numeric slider."""

    key: str
    icon: str
    min_value: int
    max_value: int
    getter: Callable[[ProjectorState], int]
    setter: Callable[[ProjectorState, int], None]
    is_volume: bool = False


NUMBER_DESCRIPTIONS: tuple[H6093NumberDescription, ...] = (
    H6093NumberDescription(
        key="aurora_motor_speed",
        icon="mdi:speedometer",
        min_value=0,
        max_value=100,
        getter=lambda s: s.aurora_speed,
        setter=lambda s, v: setattr(s, "aurora_speed", v),
    ),
    H6093NumberDescription(
        key="aurora_wave_speed",
        icon="mdi:waves",
        min_value=0,
        max_value=100,
        getter=lambda s: s.wave.speed,
        setter=lambda s, v: setattr(s.wave, "speed", v),
    ),
    H6093NumberDescription(
        key="light_flow_speed",
        icon="mdi:water",
        min_value=0,
        max_value=100,
        getter=lambda s: s.light_flow.speed,
        setter=lambda s, v: setattr(s.light_flow, "speed", v),
    ),
    H6093NumberDescription(
        key="stars_blinking_rate",
        icon="mdi:star-shooting",
        min_value=0,
        max_value=100,
        getter=lambda s: s.stars.blinking_rate,
        setter=lambda s, v: setattr(s.stars, "blinking_rate", v),
    ),
    H6093NumberDescription(
        key="stars_orbit_speed",
        icon="mdi:orbit",
        min_value=0,
        max_value=100,
        getter=lambda s: s.stars.orbit_speed,
        setter=lambda s, v: setattr(s.stars, "orbit_speed", v),
    ),
    H6093NumberDescription(
        key="sound_volume",
        icon="mdi:volume-high",
        min_value=0,
        max_value=100,
        getter=lambda s: s.volume,
        setter=lambda s, v: setattr(s, "volume", v),
        is_volume=True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: H6093ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Govee H6093 number entities."""
    controller = entry.runtime_data
    async_add_entities(
        H6093Number(controller, desc) for desc in NUMBER_DESCRIPTIONS
    )


class H6093Number(H6093BaseEntity, NumberEntity):
    """Numeric slider for H6093 speeds or speaker volume."""

    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        controller: H6093Controller,
        description: H6093NumberDescription,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(controller, description.key)
        self._desc = description
        self._attr_translation_key = description.key
        self._attr_icon = description.icon
        self._attr_native_min_value = float(description.min_value)
        self._attr_native_max_value = float(description.max_value)

    @property
    def native_value(self) -> float:
        """Return current value."""
        return float(self._desc.getter(self._controller.state))

    async def async_added_to_hass(self) -> None:
        """Restore slider value across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state not in ("unknown", "unavailable", ""):
            try:
                val = max(
                    self._desc.min_value,
                    min(self._desc.max_value, round(float(last.state))),
                )
                self._desc.setter(self._controller.state, val)
                self.async_write_ha_state()
            except (TypeError, ValueError):
                pass

    async def async_set_native_value(self, value: float) -> None:
        """Update value and send to projector."""
        ival = max(self._desc.min_value, min(self._desc.max_value, round(value)))
        if self._desc.is_volume:
            await self._controller.async_set_volume(ival)
            return
        self._desc.setter(self._controller.state, ival)
        await self._controller.async_push_diy(ensure_on=False)
