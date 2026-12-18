"""Local UDP protocol encoder and transport for the Govee H6093 projector.

Every command is sent over an ephemeral outbound UDP socket directly to the
projector's port 4003. This module never binds UDP port 4001 or 4002, so it
cannot conflict with Home Assistant's built-in govee_light_local integration
or other Govee integrations.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
import json
import socket
from typing import Any

from .const import DEFAULT_PORT
from .state import ProjectorState, RGBColor

FRAME_SIZE = 20
FIRST_A3_CAPACITY = 15
NEXT_A3_CAPACITY = 17
SCENE_TYPE_DIY = 5
MAX_LAYER_COLORS = 8
MAX_SOUND_TRACK_ID = 18

# Hardware setting selectors for opcode 0x30 (33 30 <selector> <0|1>)
SETTING_PAIRING_PROMPT = 0x03
SETTING_QUIET_START = 0x04
SETTING_LOCAL_SOUND_ENABLED = 0x06
SETTING_DREAMVIEW_LASER = 0x07


def xor_checksum(data: Sequence[int]) -> int:
    """Compute the XOR checksum over a sequence of bytes."""
    value = 0
    for byte in data:
        value ^= byte & 0xFF
    return value


def finish_frame(data: Sequence[int]) -> bytes:
    """Pad a Govee frame to 19 bytes and append its XOR checksum byte."""
    if len(data) > FRAME_SIZE - 1:
        raise ValueError(f"Frame payload too long: {len(data)} > {FRAME_SIZE - 1}")
    padded = [int(b) & 0xFF for b in data] + [0] * (FRAME_SIZE - 1 - len(data))
    return bytes([*padded, xor_checksum(padded)])


def _clamp_int(name: str, value: int, minimum: int, maximum: int) -> int:
    ival = int(value)
    if ival < minimum or ival > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return ival


def _validate_colors(name: str, colors: Sequence[RGBColor]) -> list[RGBColor]:
    if not colors or len(colors) > MAX_LAYER_COLORS:
        raise ValueError(f"{name} must contain between 1 and {MAX_LAYER_COLORS} RGB colors")
    validated: list[RGBColor] = []
    for idx, rgb in enumerate(colors):
        if len(rgb) != 3:
            raise ValueError(f"{name}[{idx}] must be a 3-element RGB tuple")
        validated.append(
            (
                _clamp_int(f"{name}[{idx}].r", rgb[0], 0, 255),
                _clamp_int(f"{name}[{idx}].g", rgb[1], 0, 255),
                _clamp_int(f"{name}[{idx}].b", rgb[2], 0, 255),
            )
        )
    return validated


def _pack_a3_frames(header: Sequence[int], payload: Sequence[int], *, always_extra_terminal: bool = False) -> list[bytes]:
    """Pack a variable-length payload into Govee 0xA3 multi-frame packets."""
    capacity = FIRST_A3_CAPACITY - len(header)
    first_chunk = list(payload[:capacity])
    rest = list(payload[capacity:])
    chunks = [rest[i : i + NEXT_A3_CAPACITY] for i in range(0, len(rest), NEXT_A3_CAPACITY)]

    if always_extra_terminal and (not chunks or len(chunks[-1]) == NEXT_A3_CAPACITY):
        chunks.append([])
    elif not chunks:
        chunks.append([])

    total_frames = 1 + len(chunks)
    frames: list[bytes] = [
        finish_frame([0xA3, 0x00, 0x01, total_frames, *header, *first_chunk])
    ]
    for index, chunk in enumerate(chunks[:-1], start=1):
        frames.append(finish_frame([0xA3, index, *chunk]))
    frames.append(finish_frame([0xA3, 0xFF, *chunks[-1]]))
    return frames


def build_turn_message(on: bool) -> dict[str, Any]:
    """Build a standard Govee LAN power message."""
    return {"msg": {"cmd": "turn", "data": {"value": 1 if on else 0}}}


def build_brightness_message(brightness: int) -> dict[str, Any]:
    """Build a standard Govee LAN global brightness message (0..100)."""
    value = _clamp_int("brightness", brightness, 0, 100)
    return {"msg": {"cmd": "brightness", "data": {"value": value}}}


def build_ptreal_message(frames: Sequence[bytes]) -> dict[str, Any]:
    """Wrap raw 20-byte Govee frames in a LAN ptReal envelope."""
    for idx, frame in enumerate(frames):
        if len(frame) != FRAME_SIZE:
            raise ValueError(f"Frame {idx} must be {FRAME_SIZE} bytes, got {len(frame)}")
    return {
        "msg": {
            "cmd": "ptReal",
            "data": {"command": [base64.b64encode(frame).decode("ascii") for frame in frames]},
        }
    }


def build_diy_scene_frames(state: ProjectorState) -> list[bytes]:
    """Encode the full H6093 DIY projector state into A3 + 33 05 activation frames."""
    aurora_speed = _clamp_int("aurora_speed", state.aurora_speed, 0, 100)
    aurora_dir = _clamp_int("aurora_direction", state.aurora_direction, 0, 1)

    wave_colors = _validate_colors("wave.colors", state.wave.colors)
    flow_colors = _validate_colors("light_flow.colors", state.light_flow.colors)

    wave_bri = _clamp_int("wave.brightness", state.wave.brightness, 0, 100)
    wave_mode = _clamp_int("wave.mode", state.wave.mode, 1, 4)
    wave_speed = _clamp_int("wave.speed", state.wave.speed, 0, 100)

    flow_bri = _clamp_int("light_flow.brightness", state.light_flow.brightness, 0, 100)
    flow_mode = _clamp_int("light_flow.mode", state.light_flow.mode, 1, 4)
    flow_speed = _clamp_int("light_flow.speed", state.light_flow.speed, 0, 100)

    stars_bri = _clamp_int("stars.brightness", state.stars.brightness, 0, 100)
    stars_blink_rate = _clamp_int("stars.blinking_rate", state.stars.blinking_rate, 0, 100)
    stars_orbit_speed = _clamp_int("stars.orbit_speed", state.stars.orbit_speed, 0, 100)
    music_id = _clamp_int("music_id", state.music_id, 0, 255)

    var_len = 21 + 3 * len(wave_colors) + 3 * len(flow_colors)
    stream: list[int] = [
        var_len & 0xFF,
        (var_len >> 8) & 0xFF,
        aurora_speed,
        aurora_dir,
        2,  # observed constant
        1 if state.wave.enabled else 0,
        wave_bri,
        wave_mode,
        wave_speed,
        len(wave_colors),
        *[channel for rgb in wave_colors for channel in rgb],
        1 if state.light_flow.enabled else 0,
        flow_bri,
        flow_mode,
        flow_speed,
        len(flow_colors),
        *[channel for rgb in flow_colors for channel in rgb],
        1 if state.stars.enabled else 0,
        stars_bri,
        1 if state.stars.blinking else 0,
        stars_blink_rate,
        1 if state.stars.orbit else 0,
        stars_orbit_speed,
    ]

    frames = _pack_a3_frames([0x58, 0x01], stream, always_extra_terminal=True)
    frames.append(finish_frame([0x33, 0x05, 0x0A, 0x9E, 0x00, music_id]))
    return frames


def build_preset_scene_frames(
    code: int,
    param: str | None,
    scene_type: int = SCENE_TYPE_DIY,
    music_id: int = 0,
) -> list[bytes]:
    """Encode a Govee H6093 catalog preset scene into A3 + 33 05 04 frames."""
    frames: list[bytes] = []
    if param:
        payload = base64.b64decode(param)
        if scene_type == SCENE_TYPE_DIY and payload:
            # H6093 catalog type-5 params begin with 0x48; wire framing replaces it with 0x58.
            payload = payload[1:]
        frames = _pack_a3_frames([0x58], payload, always_extra_terminal=False)

    mid = _clamp_int("music_id", music_id, 0, 255)
    frames.append(finish_frame([0x33, 0x05, 0x04, code & 0xFF, (code >> 8) & 0xFF, mid]))
    return frames


def apply_preset_to_state(
    state: ProjectorState,
    param: str | None,
    scene_type: int = SCENE_TYPE_DIY,
) -> bool:
    """Sync ProjectorState fields from a bundled preset scene's binary payload.

    Returns True if state was updated from a recognized preset format.
    For multi-segment scenes (e.g. 48 02/04/06), the primary first segment is
    decoded so HA entities reflect the preset and subsequent single-setting
    tweaks preserve the preset's colors, speeds, direction, and layers.
    """
    if not param:
        # Type-0 presets with no param payload (e.g. White Light, code 99)
        state.wave.enabled = True
        state.wave.brightness = 100
        state.wave.mode = 1
        state.wave.speed = 0
        state.wave.colors = [(255, 255, 255)]
        state.light_flow.enabled = False
        state.stars.enabled = False
        return True

    if scene_type != SCENE_TYPE_DIY:
        return False

    try:
        raw = base64.b64decode(param)
    except Exception:
        return False

    # Header: 0x48 <seg_count> <seg_len_lo> <seg_len_hi> <aurora_speed> <aurora_dir> <layer_count>
    if len(raw) < 14 or raw[0] != 0x48 or raw[1] < 1:
        return False

    seg_len = raw[2] | (raw[3] << 8)
    seg_end = 4 + seg_len
    if seg_end > len(raw):
        return False

    aurora_speed = max(0, min(100, raw[4]))
    aurora_dir = 1 if raw[5] else 0
    layer_count = raw[6]
    if layer_count not in (1, 2):
        return False

    pos = 7
    decoded_layers: list[tuple[bool, int, int, int, list[RGBColor]]] = []
    for _ in range(layer_count):
        if pos + 5 > seg_end:
            return False
        enabled = bool(raw[pos])
        bri = max(0, min(100, raw[pos + 1]))
        mode = raw[pos + 2] if 1 <= raw[pos + 2] <= 4 else 1
        speed = max(0, min(100, raw[pos + 3]))
        color_cnt = raw[pos + 4]
        pos += 5
        if pos + 3 * color_cnt > seg_end:
            return False
        colors: list[RGBColor] = [
            (raw[pos + 3 * i], raw[pos + 3 * i + 1], raw[pos + 3 * i + 2])
            for i in range(min(color_cnt, MAX_LAYER_COLORS))
        ]
        pos += 3 * color_cnt
        decoded_layers.append((enabled, bri, mode, speed, colors))

    if pos + 6 > seg_end:
        return False
    stars_on = bool(raw[pos])
    stars_bri = max(0, min(100, raw[pos + 1]))
    stars_blink = bool(raw[pos + 2])
    stars_blink_rate = max(0, min(100, raw[pos + 3]))
    stars_orbit = bool(raw[pos + 4])
    stars_orbit_speed = max(0, min(100, raw[pos + 5]))

    state.aurora_speed = aurora_speed
    state.aurora_direction = aurora_dir

    w_en, w_bri, w_mode, w_spd, w_colors = decoded_layers[0]
    state.wave.enabled = w_en
    state.wave.brightness = w_bri
    state.wave.mode = w_mode
    state.wave.speed = w_spd
    state.wave.colors = w_colors or [(255, 255, 255)]

    if len(decoded_layers) >= 2:
        f_en, f_bri, f_mode, f_spd, f_colors = decoded_layers[1]
        state.light_flow.enabled = f_en
        state.light_flow.brightness = f_bri
        state.light_flow.mode = f_mode
        state.light_flow.speed = f_spd
        state.light_flow.colors = f_colors or [(255, 255, 255)]
    else:
        state.light_flow.enabled = False

    state.stars.enabled = stars_on
    state.stars.brightness = stars_bri
    state.stars.blinking = stars_blink
    state.stars.blinking_rate = stars_blink_rate
    state.stars.orbit = stars_orbit
    state.stars.orbit_speed = stars_orbit_speed
    return True


def build_volume_frames(volume: int) -> list[bytes]:
    """Encode an H6093 speaker volume command (0..100%)."""
    vol = _clamp_int("volume", volume, 0, 100)
    return [finish_frame([0x33, 0x32, vol])]


def build_play_sound_frames(track_id: int) -> list[bytes]:
    """Encode an H6093 play built-in sound command (33 31 01 <track_id>)."""
    code = _clamp_int("track_id", track_id, 1, MAX_SOUND_TRACK_ID)
    return [finish_frame([0x33, 0x31, 0x01, code])]


def build_stop_sound_frames() -> list[bytes]:
    """Encode an H6093 stop-sound command (33 31 00)."""
    return [finish_frame([0x33, 0x31, 0x00])]


def build_setting_frames(selector: int, enabled: bool) -> list[bytes]:
    """Encode an H6093 hardware setting write (33 30 <selector> <0|1>)."""
    sel = _clamp_int("selector", selector, 1, 255)
    return [finish_frame([0x33, 0x30, sel, 1 if enabled else 0])]


def send_udp_message(host: str, message: dict[str, Any], port: int = DEFAULT_PORT) -> None:
    """Send a JSON datagram directly to the projector over UDP."""
    payload = json.dumps(message, separators=(",", ":")).encode("utf-8")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(payload, (host, port))
