"""The Govee H6093 Starlight Projector integration."""

from __future__ import annotations

from typing import Any, TypeAlias

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

from .const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SW_VERSION,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DIRECTION_NAME_TO_ID,
    DOMAIN,
    MODE_NAME_TO_ID,
    MUSIC_NAME_TO_ID,
    SERVICE_DELETE_CUSTOM_PRESET,
    SERVICE_SAVE_CUSTOM_PRESET,
    SERVICE_SET_CUSTOM_SCENE,
)
from .coordinator import H6093Controller
from .presets import STORAGE_KEY, STORAGE_VERSION, CustomPresetStore

PLATFORMS: list[Platform] = [
    Platform.LIGHT,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.BUTTON,
    Platform.TEXT,
]

PRESET_STORE_DATA_KEY = f"{DOMAIN}_preset_store"

H6093ConfigEntry: TypeAlias = ConfigEntry[H6093Controller]


def _parse_rgb_list(value: Any) -> list[tuple[int, int, int]]:
    if not isinstance(value, list) or not (1 <= len(value) <= 8):
        raise vol.Invalid("Must be a list of 1 to 8 [R, G, B] colors")
    parsed: list[tuple[int, int, int]] = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise vol.Invalid("Each color must be an [R, G, B] list")
        rgb = tuple(int(c) for c in item)
        if any(c < 0 or c > 255 for c in rgb):
            raise vol.Invalid("RGB values must be between 0 and 255")
        parsed.append((rgb[0], rgb[1], rgb[2]))
    return parsed


def _parse_mode(value: Any) -> int:
    if isinstance(value, int) and 1 <= value <= 4:
        return value
    if isinstance(value, str):
        for name, mode_id in MODE_NAME_TO_ID.items():
            if name.lower() == value.strip().lower():
                return mode_id
    raise vol.Invalid("Mode must be Gradient, Breathing, Rainbow, Twinkle, or 1-4")


def _parse_direction(value: Any) -> int:
    if isinstance(value, int) and value in (0, 1):
        return value
    if isinstance(value, str):
        for name, dir_id in DIRECTION_NAME_TO_ID.items():
            if name.lower() == value.strip().lower():
                return dir_id
    raise vol.Invalid("Direction must be Down, Up, 0, or 1")


def _parse_music(value: Any) -> int:
    if isinstance(value, int) and 0 <= value <= 255:
        return value
    if isinstance(value, str):
        if value in MUSIC_NAME_TO_ID:
            return MUSIC_NAME_TO_ID[value]
        for name, track_id in MUSIC_NAME_TO_ID.items():
            if name.lower() == value.strip().lower():
                return track_id
    raise vol.Invalid("Invalid music track name or ID")


SET_CUSTOM_SCENE_SCHEMA = vol.Schema(
    {
        vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("entity_id"): cv.entity_ids,
        vol.Optional("turn_on", default=True): cv.boolean,
        vol.Optional("brightness"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("aurora_speed"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("aurora_direction"): _parse_direction,
        vol.Optional("wave_enabled"): cv.boolean,
        vol.Optional("wave_brightness"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("wave_mode"): _parse_mode,
        vol.Optional("wave_speed"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("wave_colors"): _parse_rgb_list,
        vol.Optional("light_flow_enabled"): cv.boolean,
        vol.Optional("light_flow_brightness"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("light_flow_mode"): _parse_mode,
        vol.Optional("light_flow_speed"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("light_flow_colors"): _parse_rgb_list,
        vol.Optional("stars_enabled"): cv.boolean,
        vol.Optional("stars_brightness"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("stars_blinking"): cv.boolean,
        vol.Optional("stars_blinking_rate"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("stars_orbit"): cv.boolean,
        vol.Optional("stars_orbit_speed"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("music"): _parse_music,
        vol.Optional("volume"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    }
)

SAVE_CUSTOM_PRESET_SCHEMA = vol.Schema(
    {
        vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("entity_id"): cv.entity_ids,
        vol.Required("name"): cv.string,
        vol.Optional("include_brightness", default=True): cv.boolean,
        vol.Optional("include_sound", default=False): cv.boolean,
    }
)

DELETE_CUSTOM_PRESET_SCHEMA = vol.Schema(
    {
        vol.Required("name"): cv.string,
    }
)


def _resolve_controllers(hass: HomeAssistant, call: ServiceCall) -> list[H6093Controller]:
    """Resolve target controllers from device_id / entity_id, or all if omitted."""
    controllers: dict[str, H6093Controller] = hass.data.get(DOMAIN, {})
    device_ids: list[str] = call.data.get("device_id") or []
    entity_ids: list[str] = call.data.get("entity_id") or []

    if not device_ids and not entity_ids:
        return list(controllers.values())

    entry_ids: set[str] = set()
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    for dev_id in device_ids:
        device = dev_reg.async_get(dev_id)
        if device:
            entry_ids.update(device.config_entries)

    for ent_id in entity_ids:
        entity = ent_reg.async_get(ent_id)
        if entity and entity.config_entry_id:
            entry_ids.add(entity.config_entry_id)

    matched = [controllers[eid] for eid in entry_ids if eid in controllers]
    if not matched:
        raise HomeAssistantError("No matching Govee H6093 projector found for target")
    return matched


async def _async_get_preset_store(hass: HomeAssistant) -> CustomPresetStore:
    """Return the shared CustomPresetStore, loading it from disk on first use."""
    store: CustomPresetStore | None = hass.data.get(PRESET_STORE_DATA_KEY)
    if store is None:
        ha_store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        store = CustomPresetStore(ha_store)
        await store.async_load()
        hass.data[PRESET_STORE_DATA_KEY] = store
    return store


async def _async_register_services(hass: HomeAssistant) -> None:
    if not hass.services.has_service(DOMAIN, SERVICE_SET_CUSTOM_SCENE):

        async def handle_set_custom_scene(call: ServiceCall) -> None:
            targets = _resolve_controllers(hass, call)
            data = call.data
            for controller in targets:
                await controller.async_apply_custom_scene(
                    brightness=data.get("brightness"),
                    aurora_speed=data.get("aurora_speed"),
                    aurora_direction=data.get("aurora_direction"),
                    wave_enabled=data.get("wave_enabled"),
                    wave_brightness=data.get("wave_brightness"),
                    wave_mode=data.get("wave_mode"),
                    wave_speed=data.get("wave_speed"),
                    wave_colors=data.get("wave_colors"),
                    light_flow_enabled=data.get("light_flow_enabled"),
                    light_flow_brightness=data.get("light_flow_brightness"),
                    light_flow_mode=data.get("light_flow_mode"),
                    light_flow_speed=data.get("light_flow_speed"),
                    light_flow_colors=data.get("light_flow_colors"),
                    stars_enabled=data.get("stars_enabled"),
                    stars_brightness=data.get("stars_brightness"),
                    stars_blinking=data.get("stars_blinking"),
                    stars_blinking_rate=data.get("stars_blinking_rate"),
                    stars_orbit=data.get("stars_orbit"),
                    stars_orbit_speed=data.get("stars_orbit_speed"),
                    music_id=data.get("music"),
                    volume=data.get("volume"),
                    turn_on=data.get("turn_on", True),
                )

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_CUSTOM_SCENE,
            handle_set_custom_scene,
            schema=SET_CUSTOM_SCENE_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SAVE_CUSTOM_PRESET):

        async def handle_save_custom_preset(call: ServiceCall) -> None:
            targets = _resolve_controllers(hass, call)
            if not targets:
                raise HomeAssistantError("No Govee H6093 projector is configured")
            name = str(call.data["name"]).strip()
            include_brightness = bool(call.data.get("include_brightness", True))
            include_sound = bool(call.data.get("include_sound", False))
            try:
                await targets[0].async_save_current_as_preset(
                    name,
                    include_brightness=include_brightness,
                    include_sound=include_sound,
                )
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err

        hass.services.async_register(
            DOMAIN,
            SERVICE_SAVE_CUSTOM_PRESET,
            handle_save_custom_preset,
            schema=SAVE_CUSTOM_PRESET_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_DELETE_CUSTOM_PRESET):

        async def handle_delete_custom_preset(call: ServiceCall) -> None:
            controllers: dict[str, H6093Controller] = hass.data.get(DOMAIN, {})
            name = str(call.data["name"]).strip()
            if controllers:
                deleted = await next(iter(controllers.values())).async_delete_custom_preset(name)
            else:
                store = await _async_get_preset_store(hass)
                deleted = await store.async_delete_preset(name)
            if deleted is None:
                raise HomeAssistantError(f"No custom preset named '{name}' was found")

        hass.services.async_register(
            DOMAIN,
            SERVICE_DELETE_CUSTOM_PRESET,
            handle_delete_custom_preset,
            schema=DELETE_CUSTOM_PRESET_SCHEMA,
        )


async def async_setup_entry(hass: HomeAssistant, entry: H6093ConfigEntry) -> bool:
    """Set up Govee H6093 Starlight Projector from a config entry."""
    host = entry.options.get(CONF_HOST, entry.data[CONF_HOST])
    port = int(entry.options.get(CONF_PORT, entry.data.get(CONF_PORT, DEFAULT_PORT)))
    name = entry.data.get(CONF_NAME, entry.title or DEFAULT_NAME)
    sw_version = entry.data.get(CONF_SW_VERSION)
    preset_store = await _async_get_preset_store(hass)

    controller = H6093Controller(
        hass=hass,
        entry_id=entry.entry_id,
        name=name,
        host=host,
        port=port,
        sw_version=sw_version,
        preset_store=preset_store,
    )
    entry.runtime_data = controller
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = controller

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await _async_register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: H6093ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: H6093ConfigEntry) -> bool:
    """Unload a Govee H6093 config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        domain_data: dict[str, H6093Controller] = hass.data.get(DOMAIN, {})
        domain_data.pop(entry.entry_id, None)
        if not domain_data:
            hass.data.pop(DOMAIN, None)
            for service in (
                SERVICE_SET_CUSTOM_SCENE,
                SERVICE_SAVE_CUSTOM_PRESET,
                SERVICE_DELETE_CUSTOM_PRESET,
            ):
                if hass.services.has_service(DOMAIN, service):
                    hass.services.async_remove(DOMAIN, service)
    return unload_ok
