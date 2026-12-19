"""Text entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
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
    """Set up Govee H6093 text entities."""
    controller = entry.runtime_data
    async_add_entities([H6093PresetNameText(controller)])


class H6093PresetNameText(H6093BaseEntity, TextEntity):
    """Configuration text box for naming a custom preset before saving."""

    _attr_translation_key = "custom_preset_name"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:tag-text-outline"
    _attr_native_min = 0
    _attr_native_max = 64

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the preset name text entity."""
        super().__init__(controller, "custom_preset_name")

    @property
    def native_value(self) -> str:
        """Return the current draft preset name."""
        return self._controller.draft_preset_name

    async def async_set_value(self, value: str) -> None:
        """Store the draft preset name."""
        self._controller.set_draft_preset_name(value)
