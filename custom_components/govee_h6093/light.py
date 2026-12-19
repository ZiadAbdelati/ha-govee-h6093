"""Light entities for the Govee H6093 Starlight Projector."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import H6093ConfigEntry
from .const import EFFECT_CUSTOM, LAYER_EFFECT_MODES, MODE_ID_TO_NAME, MODE_NAME_TO_ID
from .coordinator import H6093Controller
from .entity import H6093BaseEntity
from .state import LayerState


def _pct_to_ha(percent: int) -> int:
    return max(0, min(255, round((percent / 100.0) * 255.0)))


def _ha_to_pct(value: int) -> int:
    return max(0, min(100, round((value / 255.0) * 100.0)))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: H6093ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Govee H6093 light entities."""
    controller = entry.runtime_data
    async_add_entities(
        [
            H6093MasterLight(controller),
            H6093StarsLight(controller),
            H6093LayerLight(controller, "aurora_wave", "wave"),
            H6093LayerLight(controller, "light_flow", "light_flow"),
        ]
    )


class H6093MasterLight(H6093BaseEntity, LightEntity):
    """Master projector light: global power, brightness, active RGB color, and 55 presets."""

    _attr_name = None
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_icon = "mdi:projector"

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the master projector light."""
        super().__init__(controller, "master")

    @property
    def effect_list(self) -> list[str]:
        """Return Custom, saved custom presets at the top, then all 55 stock presets."""
        return [
            EFFECT_CUSTOM,
            *self._controller.custom_preset_labels(),
            *self._controller.preset_scenes.keys(),
        ]

    @property
    def is_on(self) -> bool:
        """Return whether the projector is powered on."""
        return self._controller.state.power

    @property
    def brightness(self) -> int:
        """Return global brightness (0..255)."""
        return _pct_to_ha(self._controller.state.brightness)

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        """Return the primary RGB color of the active aurora layer (or green for stars-only)."""
        st = self._controller.state
        if st.wave.enabled and st.wave.colors:
            return st.wave.colors[0]
        if st.light_flow.enabled and st.light_flow.colors:
            return st.light_flow.colors[0]
        if st.stars.enabled:
            return (0, 255, 128)
        if st.wave.colors:
            return st.wave.colors[0]
        return (255, 255, 255)

    @property
    def effect(self) -> str:
        """Return active preset scene label, or Custom when in DIY mode."""
        return self._controller.state.active_scene or EFFECT_CUSTOM

    async def async_added_to_hass(self) -> None:
        """Restore master power, brightness, and active scene."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if not last:
            return
        self._controller.state.power = last.state == STATE_ON
        if (bri := last.attributes.get(ATTR_BRIGHTNESS)) is not None:
            try:
                self._controller.state.brightness = _ha_to_pct(int(bri))
            except (TypeError, ValueError):
                pass
        effect = last.attributes.get(ATTR_EFFECT)
        if isinstance(effect, str) and (
            effect in self._controller.preset_scenes
            or self._controller.has_custom_preset(effect)
        ):
            self._controller.state.active_scene = effect
        else:
            self._controller.state.active_scene = None
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the projector, optionally setting brightness, color, and/or a scene."""
        brightness_pct = (
            _ha_to_pct(int(kwargs[ATTR_BRIGHTNESS]))
            if ATTR_BRIGHTNESS in kwargs
            else None
        )
        effect = kwargs.get(ATTR_EFFECT)
        rgb = kwargs.get(ATTR_RGB_COLOR)

        if effect and effect != EFFECT_CUSTOM:
            if self._controller.has_custom_preset(effect):
                await self._controller.async_activate_custom_preset(
                    effect, brightness=brightness_pct
                )
                return
            if effect in self._controller.preset_scenes:
                await self._controller.async_activate_preset_scene(
                    effect, brightness=brightness_pct
                )
                return

        if rgb is not None:
            color = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
            st = self._controller.state
            if not st.wave.enabled and not st.light_flow.enabled:
                st.wave.enabled = True
                st.wave.colors = [color]
            else:
                if st.wave.enabled:
                    st.wave.colors = [color]
                if st.light_flow.enabled:
                    st.light_flow.colors = [color]
            if brightness_pct is not None:
                await self._controller.async_set_brightness(brightness_pct, ensure_on=True)
            await self._controller.async_push_diy(ensure_on=True)
            return

        if effect == EFFECT_CUSTOM:
            if brightness_pct is not None:
                await self._controller.async_set_brightness(brightness_pct, ensure_on=True)
            await self._controller.async_push_diy(ensure_on=True)
            return

        if brightness_pct is not None:
            await self._controller.async_set_brightness(brightness_pct, ensure_on=True)
        else:
            await self._controller.async_set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the projector."""
        await self._controller.async_set_power(False)


class H6093StarsLight(H6093BaseEntity, LightEntity):
    """Independent laser stars light (on/off and relative brightness)."""

    _attr_translation_key = "stars"
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_icon = "mdi:star-four-points"

    def __init__(self, controller: H6093Controller) -> None:
        """Initialize the laser stars light."""
        super().__init__(controller, "stars")

    @property
    def is_on(self) -> bool:
        """Return True if projector is on and stars layer is enabled."""
        st = self._controller.state
        return st.power and st.stars.enabled

    @property
    def brightness(self) -> int:
        """Return stars relative brightness (0..255)."""
        return _pct_to_ha(self._controller.state.stars.brightness)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose underlying layer state for persistence across power cycles."""
        stars = self._controller.state.stars
        return {
            "layer_enabled": stars.enabled,
            "layer_brightness": stars.brightness,
        }

    async def async_added_to_hass(self) -> None:
        """Restore stars layer settings."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if not last:
            return
        stars = self._controller.state.stars
        if "layer_enabled" in last.attributes:
            stars.enabled = bool(last.attributes["layer_enabled"])
        if "layer_brightness" in last.attributes:
            try:
                stars.brightness = max(0, min(100, int(last.attributes["layer_brightness"])))
            except (TypeError, ValueError):
                pass
        self._controller.notify_listeners()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable stars layer (and optionally adjust stars brightness)."""
        stars = self._controller.state.stars
        stars.enabled = True
        if ATTR_BRIGHTNESS in kwargs:
            stars.brightness = _ha_to_pct(int(kwargs[ATTR_BRIGHTNESS]))
        await self._controller.async_push_diy(ensure_on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable stars layer while keeping other layers active."""
        self._controller.state.stars.enabled = False
        await self._controller.async_push_diy(ensure_on=False)


class H6093LayerLight(H6093BaseEntity, LightEntity):
    """Independent aurora layer light (Aurora Wave or Light Flow)."""

    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = LAYER_EFFECT_MODES
    _attr_icon = "mdi:aurora"

    def __init__(
        self,
        controller: H6093Controller,
        translation_key: str,
        layer_attr: str,
    ) -> None:
        """Initialize an aurora layer light."""
        super().__init__(controller, translation_key)
        self._attr_translation_key = translation_key
        self._layer_attr = layer_attr

    @property
    def _layer(self) -> LayerState:
        return getattr(self._controller.state, self._layer_attr)

    @property
    def is_on(self) -> bool:
        """Return True if projector is on and this layer is enabled."""
        return self._controller.state.power and self._layer.enabled

    @property
    def brightness(self) -> int:
        """Return layer relative brightness (0..255)."""
        return _pct_to_ha(self._layer.brightness)

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        """Return primary RGB color of this layer."""
        return self._layer.colors[0]

    @property
    def effect(self) -> str:
        """Return layer mode (Gradient, Breathing, Rainbow, or Twinkle)."""
        return MODE_ID_TO_NAME.get(self._layer.mode, LAYER_EFFECT_MODES[0])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose multi-color palette and underlying layer settings."""
        layer = self._layer
        return {
            "colors": [list(rgb) for rgb in layer.colors],
            "layer_enabled": layer.enabled,
            "layer_brightness": layer.brightness,
            "layer_mode": self.effect,
        }

    async def async_added_to_hass(self) -> None:
        """Restore layer settings across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if not last:
            return
        layer = self._layer
        if "layer_enabled" in last.attributes:
            layer.enabled = bool(last.attributes["layer_enabled"])
        if "layer_brightness" in last.attributes:
            try:
                layer.brightness = max(0, min(100, int(last.attributes["layer_brightness"])))
            except (TypeError, ValueError):
                pass
        if isinstance(last.attributes.get("layer_mode"), str):
            mode_id = MODE_NAME_TO_ID.get(last.attributes["layer_mode"])
            if mode_id is not None:
                layer.mode = mode_id
        raw_colors = last.attributes.get("colors")
        if isinstance(raw_colors, list) and 1 <= len(raw_colors) <= 8:
            try:
                parsed = [
                    (
                        max(0, min(255, int(c[0]))),
                        max(0, min(255, int(c[1]))),
                        max(0, min(255, int(c[2]))),
                    )
                    for c in raw_colors
                    if isinstance(c, (list, tuple)) and len(c) == 3
                ]
                if parsed:
                    layer.colors = parsed
            except (TypeError, ValueError):
                pass
        self._controller.notify_listeners()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable this aurora layer and apply brightness, color, and/or mode."""
        layer = self._layer
        layer.enabled = True
        if ATTR_BRIGHTNESS in kwargs:
            layer.brightness = _ha_to_pct(int(kwargs[ATTR_BRIGHTNESS]))
        if ATTR_RGB_COLOR in kwargs:
            r, g, b = kwargs[ATTR_RGB_COLOR]
            layer.colors = [(int(r), int(g), int(b))]
        if ATTR_EFFECT in kwargs:
            mode_id = MODE_NAME_TO_ID.get(kwargs[ATTR_EFFECT])
            if mode_id is not None:
                layer.mode = mode_id
        await self._controller.async_push_diy(ensure_on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable this aurora layer while keeping other layers active."""
        self._layer.enabled = False
        await self._controller.async_push_diy(ensure_on=False)
