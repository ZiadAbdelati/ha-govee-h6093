"""Constants for the Govee H6093 Starlight Projector integration."""

from __future__ import annotations

DOMAIN = "govee_h6093"
MANUFACTURER = "Govee"
MODEL = "H6093"
MODEL_NAME = "Star Light Projector (Aurora)"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_NAME = "name"
CONF_DEVICE_ID = "device_id"
CONF_SW_VERSION = "sw_version"
CONF_SKIP_VERIFICATION = "skip_verification"

DEFAULT_PORT = 4003
DEFAULT_NAME = "Govee Starlight Projector"

EFFECT_CUSTOM = "Custom"
CUSTOM_PRESET_PREFIX = "★ "

SERVICE_SET_CUSTOM_SCENE = "set_custom_scene"
SERVICE_SAVE_CUSTOM_PRESET = "save_custom_preset"
SERVICE_DELETE_CUSTOM_PRESET = "delete_custom_preset"

# Layer effect mode IDs used in H6093 DIY ptReal frames
MODE_GRADIENT = 1
MODE_BREATHING = 2
MODE_RAINBOW = 3
MODE_TWINKLE = 4

MODE_ID_TO_NAME: dict[int, str] = {
    MODE_GRADIENT: "Gradient",
    MODE_BREATHING: "Breathing",
    MODE_RAINBOW: "Rainbow",
    MODE_TWINKLE: "Twinkle",
}
MODE_NAME_TO_ID: dict[str, int] = {name: mode_id for mode_id, name in MODE_ID_TO_NAME.items()}
LAYER_EFFECT_MODES: list[str] = list(MODE_ID_TO_NAME.values())

# Aurora motor flow direction
DIRECTION_DOWN = 0
DIRECTION_UP = 1

DIRECTION_ID_TO_NAME: dict[int, str] = {
    DIRECTION_DOWN: "Down",
    DIRECTION_UP: "Up",
}
DIRECTION_NAME_TO_ID: dict[str, int] = {
    name: dir_id for dir_id, name in DIRECTION_ID_TO_NAME.items()
}
DIRECTION_OPTIONS: list[str] = list(DIRECTION_ID_TO_NAME.values())

# Built-in sound / white noise tracks (in Govee Home app thematic order)
MUSIC_TRACKS: list[tuple[int, str]] = [
    (0, "Off"),
    (3, "Soothing Music · Lullaby"),
    (16, "Festival · Music Box"),
    (14, "Emotion · Still"),
    (15, "Emotion · Cheerful Music"),
    (10, "Rain · Mountain Raindrops"),
    (6, "Rain · Drizzle"),
    (18, "Life · Little Train"),
    (17, "Life · Tick Tock"),
    (7, "Nature · River"),
    (8, "Nature · Beach Waves"),
    (9, "Nature · Campfire"),
    (5, "Nature · Insect Songs"),
    (13, "Nature · Wind Sounds"),
    (11, "Nature · Birdsong"),
    (4, "Nature · Wind Chimes"),
    (12, "Nature · Breeze 2"),
    (2, "Universe · Starry Night"),
    (1, "Universe · Deep Sea"),
]
MUSIC_ID_TO_NAME: dict[int, str] = dict(MUSIC_TRACKS)
MUSIC_NAME_TO_ID: dict[str, int] = {name: track_id for track_id, name in MUSIC_TRACKS}
MUSIC_OPTIONS: list[str] = [name for _, name in MUSIC_TRACKS]
