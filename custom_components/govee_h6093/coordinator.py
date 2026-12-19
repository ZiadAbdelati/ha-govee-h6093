"""Controller managing state and local UDP communication for one H6093 projector."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, MANUFACTURER, MODEL, MODEL_NAME
from .presets import CustomPreset, CustomPresetStore
from .protocol import (
    SETTING_LOCAL_SOUND_ENABLED,
    apply_preset_to_state,
    build_brightness_message,
    build_diy_scene_frames,
    build_play_sound_frames,
    build_preset_scene_frames,
    build_ptreal_message,
    build_setting_frames,
    build_stop_sound_frames,
    build_turn_message,
    build_volume_frames,
    send_udp_message,
)
from .scenes import PresetScene, load_preset_scenes
from .state import ProjectorState, RGBColor

_LOGGER = logging.getLogger(__name__)

WAKE_DELAY_SECONDS = 0.25


class H6093Controller:
    """State holder and serialized local UDP command dispatcher for an H6093."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        name: str,
        host: str,
        port: int,
        sw_version: str | None = None,
        preset_store: CustomPresetStore | None = None,
    ) -> None:
        """Initialize the H6093 controller."""
        self.hass = hass
        self.entry_id = entry_id
        self.name = name
        self.host = host
        self.port = port
        self.sw_version = sw_version
        self.state = ProjectorState()
        self.preset_scenes: dict[str, PresetScene] = load_preset_scenes()
        self.preset_store: CustomPresetStore = preset_store or CustomPresetStore()
        self.draft_preset_name: str = ""
        self._lock = asyncio.Lock()
        self._listeners: set[Callable[[], None]] = set()

    def custom_preset_labels(self) -> list[str]:
        """Return saved custom preset labels in display order."""
        return self.preset_store.labels()

    def has_custom_preset(self, label: str) -> bool:
        """Return True if a saved custom preset matches `label`."""
        return self.preset_store.get(label) is not None

    def set_draft_preset_name(self, name: str) -> None:
        """Update the draft preset name entered in the Configuration text entity."""
        self.draft_preset_name = name.strip()
        self.notify_listeners()

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant DeviceInfo for this projector."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry_id)},
            name=self.name,
            manufacturer=MANUFACTURER,
            model=MODEL_NAME,
            model_id=MODEL,
            sw_version=self.sw_version,
        )

    def add_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Register an entity state-update listener."""
        self._listeners.add(callback)

        def _remove() -> None:
            self._listeners.discard(callback)

        return _remove

    def notify_listeners(self) -> None:
        """Notify all entities bound to this projector that state changed."""
        for listener in list(self._listeners):
            listener()

    async def _async_send(self, message: dict) -> None:
        await self.hass.async_add_executor_job(
            send_udp_message, self.host, message, self.port
        )

    async def _async_ensure_power_on_locked(self) -> None:
        if not self.state.power:
            await self._async_send(build_turn_message(True))
            self.state.power = True
            await asyncio.sleep(WAKE_DELAY_SECONDS)

    async def async_set_power(self, on: bool) -> None:
        """Turn the projector on or off via standard LAN command."""
        async with self._lock:
            await self._async_send(build_turn_message(on))
            self.state.power = on
        self.notify_listeners()

    async def async_set_brightness(self, brightness: int, *, ensure_on: bool = False) -> None:
        """Set global projector brightness (0..100)."""
        value = max(0, min(100, int(brightness)))
        async with self._lock:
            if ensure_on:
                await self._async_ensure_power_on_locked()
            await self._async_send(build_brightness_message(value))
            self.state.brightness = value
        self.notify_listeners()

    async def async_activate_preset_scene(
        self,
        label: str,
        *,
        brightness: int | None = None,
        music_id_override: int | None = None,
    ) -> None:
        """Activate one of the 55 bundled Govee Home preset scenes."""
        scene = self.preset_scenes.get(label)
        if scene is None:
            raise ValueError(f"Unknown H6093 preset scene: {label}")

        music_id = scene.music_id if music_id_override is None else music_id_override
        frames = build_preset_scene_frames(
            code=scene.code,
            param=scene.param,
            scene_type=scene.scene_type,
            music_id=music_id,
        )
        _LOGGER.debug(
            "Activating H6093 preset scene %s (code=%s, frames=%s) on %s:%s",
            label,
            scene.code,
            len(frames),
            self.host,
            self.port,
        )

        async with self._lock:
            await self._async_ensure_power_on_locked()
            if brightness is not None:
                bri = max(0, min(100, int(brightness)))
                await self._async_send(build_brightness_message(bri))
                self.state.brightness = bri
            await self._async_send(build_ptreal_message(frames))
            apply_preset_to_state(self.state, scene.param, scene.scene_type)
            self.state.active_scene = label
        self.notify_listeners()

    async def async_activate_custom_preset(
        self,
        label: str,
        *,
        brightness: int | None = None,
    ) -> None:
        """Activate a user-saved custom preset."""
        preset = self.preset_store.get(label)
        if preset is None:
            raise ValueError(f"Unknown H6093 custom preset: {label}")

        target_bri = brightness if brightness is not None else preset.brightness

        async with self._lock:
            preset.apply_to_state(self.state)
            await self._async_ensure_power_on_locked()
            if target_bri is not None:
                bri = max(0, min(100, int(target_bri)))
                await self._async_send(build_brightness_message(bri))
                self.state.brightness = bri
            frames = build_diy_scene_frames(self.state)
            await self._async_send(build_ptreal_message(frames))
            if preset.volume is not None:
                vol = max(0, min(100, int(preset.volume)))
                await self._async_send(build_ptreal_message(build_volume_frames(vol)))
                self.state.volume = vol
            if preset.music_id is not None:
                self.state.music_id = preset.music_id
                if preset.music_id == 0:
                    await self._async_send(build_ptreal_message(build_stop_sound_frames()))
                    await self._async_send(
                        build_ptreal_message(
                            build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, False)
                        )
                    )
                    self.state.local_sound_enabled = False
                else:
                    await self._async_send(
                        build_ptreal_message(
                            build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, True)
                        )
                    )
                    await self._async_send(
                        build_ptreal_message(build_play_sound_frames(preset.music_id))
                    )
                    self.state.local_sound_enabled = True
            self.state.active_scene = preset.label
        self.notify_listeners()

    async def async_save_current_as_preset(
        self,
        name: str,
        *,
        include_brightness: bool = True,
        include_sound: bool = False,
    ) -> CustomPreset:
        """Snapshot the current projector state and persist it as a custom preset."""
        preset = CustomPreset.from_state(
            name,
            self.state,
            include_brightness=include_brightness,
            include_sound=include_sound,
        )
        await self.preset_store.async_save_preset(preset)
        self.state.active_scene = preset.label
        self.draft_preset_name = ""
        self._notify_all_controllers()
        return preset

    async def async_delete_custom_preset(self, name_or_label: str) -> str | None:
        """Delete a saved custom preset and refresh all projector entities."""
        deleted = await self.preset_store.async_delete_preset(name_or_label)
        if deleted is None:
            return None
        for controller in self._all_controllers():
            if controller.state.active_scene == deleted:
                controller.state.active_scene = None
        self._notify_all_controllers()
        return deleted

    def _all_controllers(self) -> list[H6093Controller]:
        controllers = self.hass.data.get(DOMAIN, {})
        if isinstance(controllers, dict) and controllers:
            return list(controllers.values())
        return [self]

    def _notify_all_controllers(self) -> None:
        for controller in self._all_controllers():
            controller.notify_listeners()

    async def async_push_diy(self, *, ensure_on: bool = False) -> None:
        """Build and send the full DIY state packet over UDP ptReal."""
        async with self._lock:
            if ensure_on:
                await self._async_ensure_power_on_locked()
            if self.state.power:
                frames = build_diy_scene_frames(self.state)
                _LOGGER.debug(
                    "Pushing H6093 DIY scene (%s frames) to %s:%s",
                    len(frames),
                    self.host,
                    self.port,
                )
                await self._async_send(build_ptreal_message(frames))
                self.state.active_scene = None
        self.notify_listeners()

    async def async_set_volume(self, volume: int) -> None:
        """Set built-in speaker volume (0..100%)."""
        vol = max(0, min(100, int(volume)))
        frames = build_volume_frames(vol)
        async with self._lock:
            await self._async_send(build_ptreal_message(frames))
            self.state.volume = vol
        self.notify_listeners()

    async def async_set_sound_track(self, track_id: int) -> None:
        """Select and immediately play (or stop, when 0) a built-in sound track."""
        code = max(0, min(18, int(track_id)))
        async with self._lock:
            self.state.music_id = code
            if code == 0:
                await self._async_send(build_ptreal_message(build_stop_sound_frames()))
                await self._async_send(
                    build_ptreal_message(build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, False))
                )
                self.state.local_sound_enabled = False
            else:
                await self._async_send(
                    build_ptreal_message(build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, True))
                )
                await self._async_send(build_ptreal_message(build_play_sound_frames(code)))
                self.state.local_sound_enabled = True
        self.notify_listeners()

    async def async_set_local_sound_enabled(self, enabled: bool) -> None:
        """Enable or disable built-in local sound playback."""
        async with self._lock:
            if enabled:
                await self._async_send(
                    build_ptreal_message(build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, True))
                )
                if self.state.music_id > 0:
                    await self._async_send(
                        build_ptreal_message(build_play_sound_frames(self.state.music_id))
                    )
                self.state.local_sound_enabled = True
            else:
                await self._async_send(build_ptreal_message(build_stop_sound_frames()))
                await self._async_send(
                    build_ptreal_message(build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, False))
                )
                self.state.local_sound_enabled = False
        self.notify_listeners()

    async def async_set_hardware_setting(
        self, attr: str, selector: int, enabled: bool
    ) -> None:
        """Write an H6093 hardware configuration register (33 30 <selector> <0|1>)."""
        frames = build_setting_frames(selector, enabled)
        async with self._lock:
            await self._async_send(build_ptreal_message(frames))
            setattr(self.state, attr, enabled)
        self.notify_listeners()

    async def async_stop_sound(self) -> None:
        """Stop built-in sound playback."""
        frames = build_stop_sound_frames()
        async with self._lock:
            await self._async_send(build_ptreal_message(frames))
            self.state.local_sound_enabled = False
        self.notify_listeners()

    async def async_apply_custom_scene(
        self,
        *,
        brightness: int | None = None,
        aurora_speed: int | None = None,
        aurora_direction: int | None = None,
        wave_enabled: bool | None = None,
        wave_brightness: int | None = None,
        wave_mode: int | None = None,
        wave_speed: int | None = None,
        wave_colors: Sequence[RGBColor] | None = None,
        light_flow_enabled: bool | None = None,
        light_flow_brightness: int | None = None,
        light_flow_mode: int | None = None,
        light_flow_speed: int | None = None,
        light_flow_colors: Sequence[RGBColor] | None = None,
        stars_enabled: bool | None = None,
        stars_brightness: int | None = None,
        stars_blinking: bool | None = None,
        stars_blinking_rate: int | None = None,
        stars_orbit: bool | None = None,
        stars_orbit_speed: int | None = None,
        music_id: int | None = None,
        volume: int | None = None,
        turn_on: bool = True,
    ) -> None:
        """Atomically update any subset of DIY parameters and push once."""
        st = self.state
        if aurora_speed is not None:
            st.aurora_speed = aurora_speed
        if aurora_direction is not None:
            st.aurora_direction = aurora_direction

        if wave_enabled is not None:
            st.wave.enabled = wave_enabled
        if wave_brightness is not None:
            st.wave.brightness = wave_brightness
        if wave_mode is not None:
            st.wave.mode = wave_mode
        if wave_speed is not None:
            st.wave.speed = wave_speed
        if wave_colors is not None:
            st.wave.colors = [tuple(c) for c in wave_colors]  # type: ignore[misc]

        if light_flow_enabled is not None:
            st.light_flow.enabled = light_flow_enabled
        if light_flow_brightness is not None:
            st.light_flow.brightness = light_flow_brightness
        if light_flow_mode is not None:
            st.light_flow.mode = light_flow_mode
        if light_flow_speed is not None:
            st.light_flow.speed = light_flow_speed
        if light_flow_colors is not None:
            st.light_flow.colors = [tuple(c) for c in light_flow_colors]  # type: ignore[misc]

        if stars_enabled is not None:
            st.stars.enabled = stars_enabled
        if stars_brightness is not None:
            st.stars.brightness = stars_brightness
        if stars_blinking is not None:
            st.stars.blinking = stars_blinking
        if stars_blinking_rate is not None:
            st.stars.blinking_rate = stars_blinking_rate
        if stars_orbit is not None:
            st.stars.orbit = stars_orbit
        if stars_orbit_speed is not None:
            st.stars.orbit_speed = stars_orbit_speed

        if music_id is not None:
            st.music_id = music_id

        frames = build_diy_scene_frames(st)

        async with self._lock:
            if turn_on:
                await self._async_ensure_power_on_locked()
            if brightness is not None:
                bri = max(0, min(100, int(brightness)))
                await self._async_send(build_brightness_message(bri))
                st.brightness = bri
            if st.power:
                await self._async_send(build_ptreal_message(frames))
                st.active_scene = None
            if volume is not None:
                vol = max(0, min(100, int(volume)))
                await self._async_send(build_ptreal_message(build_volume_frames(vol)))
                st.volume = vol
            if music_id is not None:
                if music_id == 0:
                    await self._async_send(build_ptreal_message(build_stop_sound_frames()))
                    await self._async_send(
                        build_ptreal_message(
                            build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, False)
                        )
                    )
                    st.local_sound_enabled = False
                elif 1 <= music_id <= 18:
                    await self._async_send(
                        build_ptreal_message(
                            build_setting_frames(SETTING_LOCAL_SOUND_ENABLED, True)
                        )
                    )
                    await self._async_send(build_ptreal_message(build_play_sound_frames(music_id)))
                    st.local_sound_enabled = True
        self.notify_listeners()
