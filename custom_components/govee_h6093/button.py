"""Button entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import H6093ConfigEntry
from .coordinator import H6093Controller
from .entity import H6093BaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: H6093ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Govee H6093 button entities."""
    controller = entry.runtime_data
    async_add_entities([H6093StopSoundButton(controller)])


class H6093StopSoundButton(H6093BaseEntity, ButtonEntity):
    """Button entity that sends the H6093 stop-sound command (33 31 00)."""

    _attr_translation_key = "stop_sound"
    _attr_icon = "mdi:volume-off"

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the Stop Sound button."""
        super().__init__(controller, "stop_sound")

    async def async_press(self) -> None:
        """Stop built-in sound playback on the projector."""
        await self._controller.async_stop_sound()
