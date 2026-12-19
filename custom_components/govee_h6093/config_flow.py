"""Config flow for the Govee H6093 Starlight Projector integration."""

from __future__ import annotations

import ipaddress
import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import (
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SKIP_VERIFICATION,
    CONF_SW_VERSION,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DOMAIN,
)
from .discovery import (
    DiscoveredDevice,
    PortInUseError,
    discover_h6093_devices,
    verify_h6093_host,
)

_LOGGER = logging.getLogger(__name__)

_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
CONF_SELECTED_DEVICE = "device"
MANUAL_ENTRY_KEY = "__manual__"


def _is_valid_host(host: str) -> bool:
    host = host.strip()
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_HOSTNAME_RE.match(host))


def _device_label(device: DiscoveredDevice) -> str:
    if device.device_id:
        suffix = device.device_id[-8:]
        return f"H6093 · {device.ip} ({suffix})"
    return f"H6093 · {device.ip}"


class H6093ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Govee H6093 Starlight Projector."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovered_devices: dict[str, DiscoveredDevice] = {}

    def _configured_identifiers(self) -> tuple[set[str], set[str]]:
        """Return sets of already-configured unique IDs/device IDs and hosts."""
        ids: set[str] = set()
        hosts: set[str] = set()
        for entry in self._async_current_entries():
            if entry.unique_id:
                ids.add(entry.unique_id.lower())
            dev_id = entry.data.get(CONF_DEVICE_ID)
            if dev_id:
                ids.add(str(dev_id).lower())
            host = entry.options.get(CONF_HOST, entry.data.get(CONF_HOST))
            if host:
                hosts.add(str(host).strip())
        return ids, hosts

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Attempt brief LAN auto-discovery, then show picker or manual form."""
        try:
            discovered = await self.hass.async_add_executor_job(discover_h6093_devices)
        except PortInUseError:
            _LOGGER.debug("UDP port 4002 is in use; falling back to manual setup")
            discovered = []
        except OSError as err:
            _LOGGER.debug("LAN discovery failed (%s); falling back to manual setup", err)
            discovered = []

        configured_ids, configured_hosts = self._configured_identifiers()
        available: dict[str, DiscoveredDevice] = {}
        for dev in discovered:
            key = dev.device_id.lower() if dev.device_id else f"{dev.ip}:{DEFAULT_PORT}"
            if key in configured_ids or dev.ip in configured_hosts:
                continue
            available[key] = dev

        if available:
            self._discovered_devices = available
            return await self.async_step_pick_device()

        return await self.async_step_manual()

    async def async_step_pick_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose a discovered H6093 projector or switch to manual entry."""
        if user_input is not None:
            selected = str(user_input[CONF_SELECTED_DEVICE])
            if selected == MANUAL_ENTRY_KEY:
                return await self.async_step_manual()

            device = self._discovered_devices.get(selected)
            if device is not None:
                name = str(user_input.get(CONF_NAME, DEFAULT_NAME)).strip() or DEFAULT_NAME
                unique_id = (
                    device.device_id.lower()
                    if device.device_id
                    else f"{device.ip}:{DEFAULT_PORT}"
                )
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                data: dict[str, Any] = {
                    CONF_HOST: device.ip,
                    CONF_PORT: DEFAULT_PORT,
                    CONF_NAME: name,
                }
                if device.device_id:
                    data[CONF_DEVICE_ID] = device.device_id
                if device.wifi_version_soft:
                    data[CONF_SW_VERSION] = device.wifi_version_soft

                return self.async_create_entry(title=name, data=data)

        options: dict[str, str] = {
            key: _device_label(dev) for key, dev in self._discovered_devices.items()
        }
        options[MANUAL_ENTRY_KEY] = "Enter IP address manually"
        default_key = next(iter(self._discovered_devices))

        schema = vol.Schema(
            {
                vol.Required(CONF_SELECTED_DEVICE, default=default_key): vol.In(options),
                vol.Optional(
                    CONF_NAME, default=(user_input or {}).get(CONF_NAME, DEFAULT_NAME)
                ): str,
            }
        )
        return self.async_show_form(step_id="pick_device", data_schema=schema)

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manual IP setup with H6093 LAN verification."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            name = str(user_input.get(CONF_NAME, DEFAULT_NAME)).strip() or DEFAULT_NAME
            skip_verification = bool(user_input.get(CONF_SKIP_VERIFICATION, False))

            if not _is_valid_host(host):
                errors[CONF_HOST] = "invalid_host"
            elif not (1 <= port <= 65535):
                errors[CONF_PORT] = "invalid_port"
            else:
                verified: DiscoveredDevice | None = None
                if not skip_verification:
                    try:
                        verified = await self.hass.async_add_executor_job(
                            verify_h6093_host, host
                        )
                    except PortInUseError:
                        errors["base"] = "port_in_use"
                    except OSError:
                        errors[CONF_HOST] = "cannot_connect"
                    else:
                        if verified is None:
                            errors[CONF_HOST] = "cannot_connect"
                        elif not verified.is_h6093:
                            _LOGGER.warning(
                                "Host %s responded as Govee %s instead of H6093",
                                host,
                                verified.sku,
                            )
                            errors[CONF_HOST] = "not_h6093"

                if not errors:
                    unique_id = (
                        verified.device_id.lower()
                        if verified and verified.device_id
                        else f"{host}:{port}"
                    )
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()

                    data: dict[str, Any] = {
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_NAME: name,
                    }
                    if verified and verified.device_id:
                        data[CONF_DEVICE_ID] = verified.device_id
                    if verified and verified.wifi_version_soft:
                        data[CONF_SW_VERSION] = verified.wifi_version_soft

                    return self.async_create_entry(title=name, data=data)

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
                vol.Optional(
                    CONF_NAME, default=(user_input or {}).get(CONF_NAME, DEFAULT_NAME)
                ): str,
                vol.Optional(
                    CONF_PORT, default=(user_input or {}).get(CONF_PORT, DEFAULT_PORT)
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Optional(
                    CONF_SKIP_VERIFICATION,
                    default=(user_input or {}).get(CONF_SKIP_VERIFICATION, False),
                ): bool,
            }
        )

        return self.async_show_form(step_id="manual", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return H6093OptionsFlow()


class H6093OptionsFlow(OptionsFlow):
    """Handle options menu (custom presets + connection settings) for an H6093 entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options menu."""
        controller = getattr(self.config_entry, "runtime_data", None)
        if controller is None:
            return await self.async_step_connection()

        menu_options = ["save_preset"]
        if controller.custom_preset_labels():
            menu_options.append("delete_preset")
        menu_options.append("connection")

        return self.async_show_menu(step_id="init", menu_options=menu_options)

    async def async_step_save_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save the projector's current look as a persistent custom preset."""
        controller = self.config_entry.runtime_data
        errors: dict[str, str] = {}

        if user_input is not None:
            name = str(user_input.get("name", "")).strip()
            include_brightness = bool(user_input.get("include_brightness", True))
            include_sound = bool(user_input.get("include_sound", False))
            if not name:
                errors["name"] = "invalid_preset_name"
            else:
                try:
                    await controller.async_save_current_as_preset(
                        name,
                        include_brightness=include_brightness,
                        include_sound=include_sound,
                    )
                except ValueError:
                    errors["name"] = "invalid_preset_name"
                else:
                    return self.async_abort(reason="preset_saved")

        default_name = (user_input or {}).get("name", controller.draft_preset_name)
        schema = vol.Schema(
            {
                vol.Required("name", default=default_name): str,
                vol.Optional(
                    "include_brightness",
                    default=(user_input or {}).get("include_brightness", True),
                ): bool,
                vol.Optional(
                    "include_sound",
                    default=(user_input or {}).get("include_sound", False),
                ): bool,
            }
        )
        return self.async_show_form(step_id="save_preset", data_schema=schema, errors=errors)

    async def async_step_delete_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete a saved custom preset."""
        controller = self.config_entry.runtime_data
        labels = controller.custom_preset_labels()
        if not labels:
            return self.async_abort(reason="no_custom_presets")

        if user_input is not None:
            selected = str(user_input["preset"])
            await controller.async_delete_custom_preset(selected)
            return self.async_abort(reason="preset_deleted")

        schema = vol.Schema(
            {
                vol.Required("preset", default=labels[0]): vol.In(labels),
            }
        )
        return self.async_show_form(step_id="delete_preset", data_schema=schema)

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the projector's IP address and UDP port."""
        errors: dict[str, str] = {}
        current_host = self.config_entry.options.get(
            CONF_HOST, self.config_entry.data[CONF_HOST]
        )
        current_port = self.config_entry.options.get(
            CONF_PORT, self.config_entry.data.get(CONF_PORT, DEFAULT_PORT)
        )

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            skip_verification = bool(user_input.get(CONF_SKIP_VERIFICATION, False))

            if not _is_valid_host(host):
                errors[CONF_HOST] = "invalid_host"
            elif not (1 <= port <= 65535):
                errors[CONF_PORT] = "invalid_port"
            elif not skip_verification:
                try:
                    verified = await self.hass.async_add_executor_job(
                        verify_h6093_host, host
                    )
                except PortInUseError:
                    errors["base"] = "port_in_use"
                except OSError:
                    errors[CONF_HOST] = "cannot_connect"
                else:
                    if verified is None:
                        errors[CONF_HOST] = "cannot_connect"
                    elif not verified.is_h6093:
                        errors[CONF_HOST] = "not_h6093"

            if not errors:
                return self.async_create_entry(
                    title="",
                    data={CONF_HOST: host, CONF_PORT: port},
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST, default=(user_input or {}).get(CONF_HOST, current_host)
                ): str,
                vol.Optional(
                    CONF_PORT, default=(user_input or {}).get(CONF_PORT, current_port)
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Optional(
                    CONF_SKIP_VERIFICATION,
                    default=(user_input or {}).get(CONF_SKIP_VERIFICATION, False),
                ): bool,
            }
        )
        return self.async_show_form(step_id="connection", data_schema=schema, errors=errors)
