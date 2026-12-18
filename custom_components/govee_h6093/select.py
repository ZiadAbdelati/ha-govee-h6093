"""Select entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import H6093ConfigEntry
from .const import (
    DIRECTION_ID_TO_NAME,
    DIRECTION_NAME_TO_ID,
    DIRECTION_OPTIONS,
    MUSIC_ID_TO_NAME,
    MUSIC_NAME_TO_ID,
    MUSIC_OPTIONS,
)
from .coordinator import H6093Controller
from .entity import H6093BaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: H6093ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Govee H6093 select entities."""
    controller = entry.runtime_data
    async_add_entities(
        [
            H6093DirectionSelect(controller),
            H6093SoundTrackSelect(controller),
        ]
    )


class H6093DirectionSelect(H6093BaseEntity, SelectEntity):
    """Select entity for aurora motor flow direction (Down / Up)."""

    _attr_translation_key = "aurora_flow_direction"
    _attr_icon = "mdi:swap-vertical"
    _attr_options = DIRECTION_OPTIONS

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the direction select."""
        super().__init__(controller, "aurora_flow_direction")

    @property
    def current_option(self) -> str:
        """Return current aurora flow direction."""
        return DIRECTION_ID_TO_NAME.get(
            self._controller.state.aurora_direction, DIRECTION_OPTIONS[0]
        )

    async def async_added_to_hass(self) -> None:
        """Restore flow direction across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in DIRECTION_NAME_TO_ID:
            self._controller.state.aurora_direction = DIRECTION_NAME_TO_ID[last.state]
            self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        """Set aurora flow direction and push DIY state if powered on."""
        if option not in DIRECTION_NAME_TO_ID:
            raise ValueError(f"Unsupported direction: {option}")
        self._controller.state.aurora_direction = DIRECTION_NAME_TO_ID[option]
        await self._controller.async_push_diy(ensure_on=False)


class H6093SoundTrackSelect(H6093BaseEntity, SelectEntity):
    """Select entity for built-in white noise / music track ID in DIY scenes."""

    _attr_translation_key = "sound_track"
    _attr_icon = "mdi:music-note"
    _attr_options = MUSIC_OPTIONS

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the sound track select."""
        super().__init__(controller, "sound_track")

    @property
    def current_option(self) -> str:
        """Return currently selected sound track."""
        return MUSIC_ID_TO_NAME.get(self._controller.state.music_id, MUSIC_OPTIONS[0])

    async def async_added_to_hass(self) -> None:
        """Restore selected sound track across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in MUSIC_NAME_TO_ID:
            self._controller.state.music_id = MUSIC_NAME_TO_ID[last.state]
            self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        """Select and immediately play (or stop when Off) a built-in sound track."""
        if option not in MUSIC_NAME_TO_ID:
            raise ValueError(f"Unsupported sound track: {option}")
        await self._controller.async_set_sound_track(MUSIC_NAME_TO_ID[option])
