"""Unit tests for the Govee H6093 local UDP protocol encoder."""

from __future__ import annotations

import base64
import importlib.util
from pathlib import Path
import sys
import types
import unittest

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "govee_h6093"


def _load_pkg_modules():
    """Load pure-Python submodules without requiring Home Assistant installed."""
    pkg_name = "govee_h6093_testpkg"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[pkg_name] = pkg

    loaded = {}
    for mod_name in ("const", "state", "protocol", "scenes"):
        full = f"{pkg_name}.{mod_name}"
        if full in sys.modules:
            loaded[mod_name] = sys.modules[full]
            continue
        spec = importlib.util.spec_from_file_location(full, PKG_DIR / f"{mod_name}.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full] = mod
        spec.loader.exec_module(mod)
        loaded[mod_name] = mod
    return loaded


MODS = _load_pkg_modules()
protocol = MODS["protocol"]
state_mod = MODS["state"]
scenes_mod = MODS["scenes"]


class TestH6093Protocol(unittest.TestCase):
    """Verify byte-for-byte frame encoding against confirmed H6093 captures."""

    def test_te1_reference_diy_payload(self) -> None:
        """Exact regression check against the documented H6093 'te1' capture."""
        st = state_mod.ProjectorState(
            aurora_speed=14,
            aurora_direction=0,
            wave=state_mod.LayerState(
                enabled=True,
                brightness=20,
                mode=1,
                speed=24,
                colors=[(0, 255, 0), (0, 0, 255)],
            ),
            light_flow=state_mod.LayerState(
                enabled=True,
                brightness=34,
                mode=1,
                speed=50,
                colors=[(255, 255, 255)],
            ),
            stars=state_mod.StarsState(
                enabled=True,
                brightness=9,
                blinking=True,
                blinking_rate=7,
                orbit=True,
                orbit_speed=9,
            ),
            music_id=0,
        )
        frames = protocol.build_diy_scene_frames(st)
        expected = [
            bytes.fromhex("a3 00 01 03 58 01 1e 00 0e 00 02 01 14 01 18 02 00 ff 00 1b"),
            bytes.fromhex("a3 01 00 00 ff 01 22 01 32 01 ff ff ff 01 09 01 07 01 09 b5"),
            bytes.fromhex("a3 ff 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 5c"),
            bytes.fromhex("33 05 0a 9e 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 a2"),
        ]
        self.assertEqual(frames, expected)

    def test_emerald_aurora_preset(self) -> None:
        """Verify Emerald Aurora preset matches verified hardware frames."""
        frames = protocol.build_preset_scene_frames(
            code=8641,
            param="SAEbAAEBAgFkAigBAP8AAWQBNwEA/wABHgEyATIyAA==",
            scene_type=5,
            music_id=0,
        )
        expected = [
            bytes.fromhex("a3 00 01 02 58 01 1b 00 01 01 02 01 64 02 28 01 00 ff 00 51"),
            bytes.fromhex("a3 ff 01 64 01 37 01 00 ff 00 01 1e 01 32 01 32 32 00 00 dc"),
            bytes.fromhex("33 05 04 c1 21 00 00 00 00 00 00 00 00 00 00 00 00 00 00 d2"),
        ]
        self.assertEqual(frames, expected)

    def test_white_light_no_param_preset(self) -> None:
        """White Light (code 99, type 0) sends a single activation frame."""
        frames = protocol.build_preset_scene_frames(code=99, param=None, scene_type=0)
        self.assertEqual(len(frames), 1)
        self.assertEqual(
            frames[0],
            bytes.fromhex("33 05 04 63 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 51"),
        )

    def test_audio_and_setting_frames(self) -> None:
        """Verify volume (33 32), play/stop sound (33 31), and settings (33 30)."""
        self.assertEqual(
            protocol.build_volume_frames(10),
            [bytes.fromhex("33 32 0a 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 0b")],
        )
        self.assertEqual(
            protocol.build_volume_frames(0),
            [bytes.fromhex("33 32 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 01")],
        )
        self.assertEqual(
            protocol.build_play_sound_frames(8),
            [bytes.fromhex("33 31 01 08 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 0b")],
        )
        self.assertEqual(
            protocol.build_stop_sound_frames(),
            [bytes.fromhex("33 31 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02")],
        )
        self.assertEqual(
            protocol.build_setting_frames(protocol.SETTING_LOCAL_SOUND_ENABLED, True),
            [bytes.fromhex("33 30 06 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 04")],
        )
        self.assertEqual(
            protocol.build_setting_frames(protocol.SETTING_QUIET_START, False),
            [bytes.fromhex("33 30 04 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 07")],
        )

    def test_max_8_colors_per_layer(self) -> None:
        """Max 8 RGB colors on both layers encodes cleanly with valid checksums."""
        st = state_mod.ProjectorState(
            wave=state_mod.LayerState(colors=[(i * 30, 100, 200) for i in range(8)]),
            light_flow=state_mod.LayerState(colors=[(255 - i * 20, i * 20, 128) for i in range(8)]),
        )
        frames = protocol.build_diy_scene_frames(st)
        # var_len = 21 + 24 + 24 = 69 -> 13 + 17 + 17 + 17 + 5 => 5 A3 frames + 1 activation
        self.assertEqual(len(frames), 6)
        self.assertEqual(frames[0][3], 5)
        self.assertEqual(frames[-2][1], 0xFF)
        for frame in frames:
            self.assertEqual(len(frame), 20)
            self.assertEqual(frame[-1], protocol.xor_checksum(frame[:-1]))

    def test_validation_errors(self) -> None:
        """Invalid color counts or out-of-range values raise ValueError."""
        st = state_mod.ProjectorState(wave=state_mod.LayerState(colors=[]))
        with self.assertRaises(ValueError):
            protocol.build_diy_scene_frames(st)

        st_too_many = state_mod.ProjectorState(
            wave=state_mod.LayerState(colors=[(255, 0, 0)] * 9)
        )
        with self.assertRaises(ValueError):
            protocol.build_diy_scene_frames(st_too_many)

        with self.assertRaises(ValueError):
            protocol.build_volume_frames(-1)

        with self.assertRaises(ValueError):
            protocol.build_play_sound_frames(0)

        with self.assertRaises(ValueError):
            protocol.build_play_sound_frames(19)

        with self.assertRaises(ValueError):
            protocol.build_brightness_message(101)

    def test_standard_envelopes(self) -> None:
        """Verify turn, brightness, and ptReal JSON envelopes."""
        self.assertEqual(
            protocol.build_turn_message(True),
            {"msg": {"cmd": "turn", "data": {"value": 1}}},
        )
        self.assertEqual(
            protocol.build_turn_message(False),
            {"msg": {"cmd": "turn", "data": {"value": 0}}},
        )
        self.assertEqual(
            protocol.build_brightness_message(75),
            {"msg": {"cmd": "brightness", "data": {"value": 75}}},
        )
        frames = protocol.build_stop_sound_frames()
        msg = protocol.build_ptreal_message(frames)
        self.assertEqual(msg["msg"]["cmd"], "ptReal")
        self.assertEqual(base64.b64decode(msg["msg"]["data"]["command"][0]), frames[0])


class TestH6093BundledScenes(unittest.TestCase):
    """Validate all 55 bundled H6093 scenes."""

    def test_all_55_scenes_load_and_encode(self) -> None:
        """Every bundled scene loads and produces valid 20-byte checksummed frames."""
        scenes = scenes_mod.load_preset_scenes()
        self.assertEqual(len(scenes), 55)
        self.assertIn("Aurora · Emerald Aurora", scenes)
        self.assertIn("Natural · White Light", scenes)
        self.assertIn("Natural · Ocean", scenes)

        for label, scene in scenes.items():
            frames = protocol.build_preset_scene_frames(
                code=scene.code,
                param=scene.param,
                scene_type=scene.scene_type,
                music_id=scene.music_id,
            )
            self.assertGreaterEqual(len(frames), 1, msg=label)
            for frame in frames:
                self.assertEqual(len(frame), 20, msg=label)
                self.assertEqual(frame[-1], protocol.xor_checksum(frame[:-1]), msg=label)
            msg = protocol.build_ptreal_message(frames)
            self.assertEqual(len(msg["msg"]["data"]["command"]), len(frames))

    def test_all_55_scenes_sync_into_state_and_reencode(self) -> None:
        """Every bundled scene decodes into ProjectorState and re-encodes as DIY."""
        scenes = scenes_mod.load_preset_scenes()
        for label, scene in scenes.items():
            st = state_mod.ProjectorState()
            ok = protocol.apply_preset_to_state(st, scene.param, scene.scene_type)
            self.assertTrue(ok, msg=f"Failed to decode preset: {label}")
            diy_frames = protocol.build_diy_scene_frames(st)
            self.assertGreaterEqual(len(diy_frames), 2, msg=label)
            for frame in diy_frames:
                self.assertEqual(len(frame), 20, msg=label)
                self.assertEqual(frame[-1], protocol.xor_checksum(frame[:-1]), msg=label)

    def test_scarlet_aurora_bonfire_white_light_sync(self) -> None:
        """Verify decoded layer & star settings on Scarlet Aurora, Bonfire, and White Light."""
        scenes = scenes_mod.load_preset_scenes()

        st = state_mod.ProjectorState()
        scarlet = scenes["Aurora · Scarlet Aurora"]
        self.assertTrue(protocol.apply_preset_to_state(st, scarlet.param, scarlet.scene_type))
        self.assertEqual(st.aurora_direction, 1)
        self.assertTrue(st.wave.enabled)
        self.assertEqual(st.wave.colors, [(255, 0, 0)])
        self.assertTrue(st.light_flow.enabled)
        self.assertEqual(st.light_flow.colors, [(255, 0, 0)])
        self.assertTrue(st.stars.enabled)
        self.assertFalse(st.stars.blinking)
        self.assertTrue(st.stars.orbit)

        bonfire = scenes["Natural · Bonfire"]
        self.assertTrue(protocol.apply_preset_to_state(st, bonfire.param, bonfire.scene_type))
        self.assertEqual(st.aurora_speed, 50)
        self.assertEqual(st.aurora_direction, 0)
        self.assertTrue(st.wave.enabled)
        self.assertEqual(st.wave.colors, [(255, 0, 0), (255, 127, 0)])
        self.assertFalse(st.light_flow.enabled)
        self.assertFalse(st.stars.enabled)

        white = scenes["Natural · White Light"]
        self.assertTrue(protocol.apply_preset_to_state(st, white.param, white.scene_type))
        self.assertTrue(st.wave.enabled)
        self.assertEqual(st.wave.colors, [(255, 255, 255)])
        self.assertFalse(st.light_flow.enabled)
        self.assertFalse(st.stars.enabled)


if __name__ == "__main__":
    unittest.main()
