"""Button entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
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
    async_add_entities(
        [
            H6093StopSoundButton(controller),
            H6093SavePresetButton(controller),
        ]
    )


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


class H6093SavePresetButton(H6093BaseEntity, ButtonEntity):
    """Configuration button that saves the current look using Custom preset name."""

    _attr_translation_key = "save_custom_preset"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:star-plus"

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the Save Custom Preset button."""
        super().__init__(controller, "save_custom_preset")

    async def async_press(self) -> None:
        """Save the projector's current state as a custom preset."""
        name = self._controller.draft_preset_name.strip()
        if not name:
            raise HomeAssistantError(
                "Enter a name in 'Custom preset name' before pressing Save custom preset."
            )
        try:
            await self._controller.async_save_current_as_preset(name)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
