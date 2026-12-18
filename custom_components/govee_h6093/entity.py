"""Shared base entity for Govee H6093 Starlight Projector entities."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import callback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import H6093Controller


class H6093BaseEntity(RestoreEntity):
    """Base entity wired to an H6093Controller with state-update notifications."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: H6093Controller, key: str) -> None:
        """Initialize the base entity."""
        self._controller = controller
        self._attr_unique_id = f"{controller.entry_id}_{key}"
        self._attr_device_info = controller.device_info
        self._unsub: Callable[[], None] | None = None

    async def async_added_to_hass(self) -> None:
        """Subscribe to controller updates when added to HA."""
        await super().async_added_to_hass()
        self._unsub = self._controller.add_listener(self._handle_update)

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe when removed from HA."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        await super().async_will_remove_from_hass()

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
