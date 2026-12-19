# Govee H6093 Starlight Projector for Home Assistant

A local Home Assistant custom integration for the Govee Star Light Projector (Aurora), model H6093.

It talks straight to the projector over Wi-Fi on UDP port `4003` using `turn`, `brightness`, and `ptReal` commands. You do not need a Govee account, a cloud API key, or a Bluetooth adapter.

## Why a separate integration

Matter only exposes on/off and a single static color on the H6093, and standard Govee LAN integrations do not expose the projector's separate layers. This integration gives you independent controls for laser stars, aurora wave, light flow, aurora motor speed and direction, built-in sound playback, and all 55 Govee Home preset scenes.

It uses its own domain (`govee_h6093`) and never holds UDP port `4001` or `4002` at runtime, so it can run alongside Home Assistant Core's `govee_light_local`, `casi-3/ha-govee-local-scenes`, `govee2mqtt`, and Matter without port conflicts. During setup it briefly probes the LAN to auto-discover H6093 projectors and verify manually entered IPs, falling back cleanly if another Govee integration already holds port `4002`. It has no external Python dependencies and bundles all 55 preset scenes in `scenes.json` so it works offline.

## Entities

| Platform | Entity | Controls |
| --- | --- | --- |
| `light` | Projector (main) | Global power, global brightness (0 to 100%), active RGB color, saved custom presets (`★ Name`) at the top of the Effect menu, and all 55 stock preset scenes plus `Custom` |
| `light` | Stars | Laser stars on/off and relative brightness (0 to 100%) |
| `light` | Aurora wave | On/off, brightness, RGB color, and mode (`Gradient`, `Breathing`, `Rainbow`, `Twinkle`) |
| `light` | Light flow | On/off, brightness, RGB color, and mode (`Gradient`, `Breathing`, `Rainbow`, `Twinkle`) |
| `switch` | Stars blinking | Laser star blinking on/off |
| `switch` | Stars orbit | Laser star rotation/orbit on/off |
| `switch` | Local sound playback | Enable or stop built-in speaker playback (`33 30 06` and `33 31`) |
| `switch` | Speaker pairing prompt | Config switch for the Bluetooth speaker pairing voice prompt (`33 30 03`) |
| `switch` | Quiet startup | Config switch for quiet startup (`33 30 04`) |
| `switch` | Stars in DreamView | Config switch for laser stars during DreamView (`33 30 07`) |
| `number` | Aurora motor speed | Movement speed (0 to 100%) |
| `number` | Aurora wave speed | Wave color animation speed (0 to 100%) |
| `number` | Light flow speed | Light flow color animation speed (0 to 100%) |
| `number` | Stars blinking rate | Laser star blinking rate (0 to 100%) |
| `number` | Stars orbit speed | Laser star rotation speed (0 to 100%) |
| `number` | Sound volume | Built-in speaker volume (0 to 100%, via `33 32`) |
| `select` | Aurora flow direction | `Down` or `Up` |
| `select` | Sound track | `Off`, or play any of the 18 built-in white noise and nature tracks (`33 31 01 <id>`) |
| `button` | Stop sound | Stops built-in sound playback (`33 31 00`) |
| `text` | Custom preset name | Config text field for naming a custom preset before saving |
| `button` | Save custom preset | Config button that snapshots the current projector state under `Custom preset name` |

## Custom presets

You can save the projector's current look (layers, multi-color palettes, speeds, direction, stars, and global brightness) as a persistent custom preset. Saved presets appear at the top of the main light's Effect dropdown with a `★ ` prefix, ahead of the 55 stock Govee scenes.

- From the Device page, enter a name in `Custom preset name` under Configuration and press `Save custom preset`.
- From the integration's Configure menu, you can save a preset (with optional brightness/sound checkboxes) or delete saved presets.
- From automations or Developer Tools, call `govee_h6093.save_custom_preset` and `govee_h6093.delete_custom_preset`.

## Custom action (`govee_h6093.set_custom_scene`)

Home Assistant's light color wheel only sets one color at a time, while the H6093 supports 1 to 8 RGB colors on both Aurora Wave and Light Flow. Call `govee_h6093.set_custom_scene` in automations or scripts to send multi-color palettes and update multiple layers in one UDP packet:

```yaml
action: govee_h6093.set_custom_scene
target:
  entity_id: light.govee_starlight_projector
data:
  brightness: 80
  aurora_speed: 25
  aurora_direction: Down
  wave_enabled: true
  wave_brightness: 90
  wave_mode: Gradient
  wave_speed: 35
  wave_colors:
    - [0, 255, 140]
    - [0, 100, 255]
    - [130, 0, 255]
  light_flow_enabled: true
  light_flow_brightness: 70
  light_flow_mode: Breathing
  light_flow_colors:
    - [255, 0, 140]
    - [80, 0, 255]
  stars_enabled: true
  stars_brightness: 45
  stars_blinking: true
  stars_blinking_rate: 30
  stars_orbit: true
  stars_orbit_speed: 20
```

## Prerequisites

1. Open the Govee Home app, open your H6093 Star Light Projector, tap Settings (the gear icon), and turn on LAN Control.
2. Give the projector a static IP or DHCP reservation on your router so its address does not change.

## Installation

### HACS (custom repository)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ZiadAbdelati&repository=ha-govee-h6093&category=integration)

Or add it manually:

1. Open HACS, open the top-right menu, and select Custom repositories.
2. Add this GitHub repository URL with the category set to Integration.
3. Install Govee H6093 Starlight Projector and restart Home Assistant.

### Manual

1. Copy `custom_components/govee_h6093` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

### Setup

After installing the integration and restarting Home Assistant, click below to add your projector:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=govee_h6093)

Or set it up manually:

1. In Home Assistant, go to Settings, then Devices & services, then Add integration.
2. Search for Govee H6093 Starlight Projector.
3. Pick your discovered H6093 from the list, or choose manual entry and enter the projector's IP address (for example, `192.168.1.50`). Manual entries are probed over LAN to confirm the host is an H6093; if UDP port `4002` is in use by another Govee integration or blocked across VLANs, check Skip device verification after confirming the IP.

## Known limitations

Govee's LAN `ptReal` protocol on the H6093 is write-only and does not report scene or layer changes back over UDP. When you pick one of the 55 preset scenes in Home Assistant, the integration decodes that preset's bundled payload so all layer, speed, direction, and star entities stay in sync and you can tweak individual settings on top of it (for multi-stage presets like Bonfire, edits start from the preset's primary stage). If you change something externally in the Govee Home app, Home Assistant keeps showing the last state it sent. Entity states are saved across Home Assistant restarts with `RestoreEntity`.

The projector also has no standalone single-field UDP command for individual lighting layers. Whenever you toggle or adjust one layer, the integration rebuilds and sends the full DIY frame sequence.

Auto-off timer writes, microphone music-reactive mode, and Bluetooth speaker pairing are not supported over LAN.

## Credits

This project is not affiliated with Govee. Protocol details came from:

- [SamLowrie/ioBroker.govee-aurora](https://github.com/SamLowrie/ioBroker.govee-aurora) (Apache 2.0)
- [casi-3/ha-govee-local-scenes](https://github.com/casi-3/ha-govee-local-scenes) (Apache 2.0)
- [teh-hippo/ha-govee-led-ble#667](https://github.com/teh-hippo/ha-govee-led-ble/pull/667)
- [lasswellt/govee-homeassistant#366](https://github.com/lasswellt/govee-homeassistant/issues/366)

## License

[Apache 2.0](LICENSE)
