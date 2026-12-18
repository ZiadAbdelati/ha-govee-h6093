"""Switch entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import H6093ConfigEntry
from .coordinator import H6093Controller
from .entity import H6093BaseEntity
from .protocol import (
    SETTING_DREAMVIEW_LASER,
    SETTING_PAIRING_PROMPT,
    SETTING_QUIET_START,
)
from .state import ProjectorState


@dataclass(frozen=True, slots=True)
class H6093DiySwitchDescription:
    """Descriptor for a DIY-scene boolean toggle."""

    key: str
    icon: str
    getter: Callable[[ProjectorState], bool]
    setter: Callable[[ProjectorState, bool], None]


@dataclass(frozen=True, slots=True)
class H6093SettingSwitchDescription:
    """Descriptor for a hardware configuration register switch (33 30 <sel>)."""

    key: str
    attr: str
    selector: int
    icon: str


DIY_SWITCH_DESCRIPTIONS: tuple[H6093DiySwitchDescription, ...] = (
    H6093DiySwitchDescription(
        key="stars_blinking",
        icon="mdi:star-shooting",
        getter=lambda s: s.stars.blinking,
        setter=lambda s, v: setattr(s.stars, "blinking", v),
    ),
    H6093DiySwitchDescription(
        key="stars_orbit",
        icon="mdi:orbit",
        getter=lambda s: s.stars.orbit,
        setter=lambda s, v: setattr(s.stars, "orbit", v),
    ),
)

SETTING_SWITCH_DESCRIPTIONS: tuple[H6093SettingSwitchDescription, ...] = (
    H6093SettingSwitchDescription(
        key="pairing_prompt",
        attr="pairing_prompt",
        selector=SETTING_PAIRING_PROMPT,
        icon="mdi:bluetooth-audio",
    ),
    H6093SettingSwitchDescription(
        key="quiet_start",
        attr="quiet_start",
        selector=SETTING_QUIET_START,
        icon="mdi:volume-mute",
    ),
    H6093SettingSwitchDescription(
        key="dreamview_laser",
        attr="dreamview_laser",
        selector=SETTING_DREAMVIEW_LASER,
        icon="mdi:laser-pointer",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: H6093ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Govee H6093 switch entities."""
    controller = entry.runtime_data
    entities: list[SwitchEntity] = [
        *(H6093DiySwitch(controller, desc) for desc in DIY_SWITCH_DESCRIPTIONS),
        H6093LocalSoundSwitch(controller),
        *(H6093SettingSwitch(controller, desc) for desc in SETTING_SWITCH_DESCRIPTIONS),
    ]
    async_add_entities(entities)


class H6093DiySwitch(H6093BaseEntity, SwitchEntity):
    """Switch entity controlling a stars motion/blinking feature."""

    def __init__(
        self,
        controller: H6093Controller,
        description: H6093DiySwitchDescription,
    ) -> None:
        """Initialize the switch."""
        super().__init__(controller, description.key)
        self._desc = description
        self._attr_translation_key = description.key
        self._attr_icon = description.icon

    @property
    def is_on(self) -> bool:
        """Return current switch state."""
        return self._desc.getter(self._controller.state)

    async def async_added_to_hass(self) -> None:
        """Restore switch state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in (STATE_ON, "off"):
            self._desc.setter(self._controller.state, last.state == STATE_ON)
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable this feature and push DIY packet if projector is on."""
        self._desc.setter(self._controller.state, True)
        await self._controller.async_push_diy(ensure_on=False)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable this feature and push DIY packet if projector is on."""
        self._desc.setter(self._controller.state, False)
        await self._controller.async_push_diy(ensure_on=False)


class H6093LocalSoundSwitch(H6093BaseEntity, SwitchEntity):
    """Switch entity controlling built-in speaker playback enable (33 30 06)."""

    _attr_translation_key = "local_sound_enabled"
    _attr_icon = "mdi:speaker"

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the local sound switch."""
        super().__init__(controller, "local_sound_enabled")

    @property
    def is_on(self) -> bool:
        """Return whether local sound playback is enabled."""
        return self._controller.state.local_sound_enabled

    async def async_added_to_hass(self) -> None:
        """Restore switch state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in (STATE_ON, "off"):
            self._controller.state.local_sound_enabled = last.state == STATE_ON
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable local sound playback (and play the selected track if set)."""
        await self._controller.async_set_local_sound_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop and disable local sound playback."""
        await self._controller.async_set_local_sound_enabled(False)


class H6093SettingSwitch(H6093BaseEntity, SwitchEntity):
    """Configuration switch for an H6093 hardware register (33 30 <selector>)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        controller: H6093Controller,
        description: H6093SettingSwitchDescription,
    ) -> None:
        """Initialize the hardware setting switch."""
        super().__init__(controller, description.key)
        self._desc = description
        self._attr_translation_key = description.key
        self._attr_icon = description.icon

    @property
    def is_on(self) -> bool:
        """Return current hardware setting state."""
        return bool(getattr(self._controller.state, self._desc.attr))

    async def async_added_to_hass(self) -> None:
        """Restore setting state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in (STATE_ON, "off"):
            setattr(self._controller.state, self._desc.attr, last.state == STATE_ON)
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the hardware setting."""
        await self._controller.async_set_hardware_setting(
            self._desc.attr, self._desc.selector, True
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the hardware setting."""
        await self._controller.async_set_hardware_setting(
            self._desc.attr, self._desc.selector, False
        )
