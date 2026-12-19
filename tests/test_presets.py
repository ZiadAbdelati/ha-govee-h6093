"""Unit tests for persistent custom presets."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
import types
import unittest

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "govee_h6093"


def _load_modules():
    pkg_name = "govee_h6093_testpkg"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[pkg_name] = pkg

    loaded = {}
    for mod_name in ("const", "state", "protocol", "presets"):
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


MODS = _load_modules()
presets_mod = MODS["presets"]
state_mod = MODS["state"]
protocol = MODS["protocol"]


class _FakeHAStore:
    def __init__(self) -> None:
        self.saved = None

    async def async_load(self):
        return self.saved

    async def async_save(self, data) -> None:
        self.saved = data


class TestH6093CustomPresets(unittest.TestCase):
    """Test custom preset label formatting, serialization, storage, and state application."""

    def test_format_label_star_prefix(self) -> None:
        self.assertEqual(
            presets_mod.format_custom_preset_label("Moonlight No Stars"),
            "★ Moonlight No Stars",
        )
        self.assertEqual(
            presets_mod.format_custom_preset_label("★ Moonlight No Stars"),
            "★ Moonlight No Stars",
        )
        self.assertEqual(
            presets_mod.format_custom_preset_label("★Moonlight"),
            "★ Moonlight",
        )
        with self.assertRaises(ValueError):
            presets_mod.format_custom_preset_label("   ")
        with self.assertRaises(ValueError):
            presets_mod.format_custom_preset_label("★ ")

    def test_snapshot_roundtrip_and_apply(self) -> None:
        src = state_mod.ProjectorState(
            power=True,
            brightness=72,
            aurora_speed=15,
            aurora_direction=1,
            wave=state_mod.LayerState(
                enabled=True,
                brightness=90,
                mode=2,
                speed=40,
                colors=[(255, 255, 255), (120, 180, 255)],
            ),
            light_flow=state_mod.LayerState(
                enabled=False,
                brightness=50,
                mode=1,
                speed=10,
                colors=[(0, 0, 255)],
            ),
            stars=state_mod.StarsState(
                enabled=False,
                brightness=30,
                blinking=False,
                blinking_rate=20,
                orbit=True,
                orbit_speed=45,
            ),
            music_id=8,
            local_sound_enabled=True,
            volume=65,
        )

        preset = presets_mod.CustomPreset.from_state(
            "Moonlight (No Stars)",
            src,
            include_brightness=True,
            include_sound=True,
        )
        raw = preset.to_dict()
        restored = presets_mod.CustomPreset.from_dict(raw)

        self.assertEqual(restored.label, "★ Moonlight (No Stars)")
        self.assertEqual(restored.brightness, 72)
        self.assertEqual(restored.music_id, 8)
        self.assertEqual(restored.volume, 65)

        dst = state_mod.ProjectorState()
        restored.apply_to_state(dst)
        self.assertEqual(dst.aurora_speed, 15)
        self.assertEqual(dst.aurora_direction, 1)
        self.assertEqual(dst.wave.colors, [(255, 255, 255), (120, 180, 255)])
        self.assertFalse(dst.light_flow.enabled)
        self.assertFalse(dst.stars.enabled)

        # Ensure applied state encodes cleanly to valid 20-byte DIY frames
        frames = protocol.build_diy_scene_frames(dst)
        self.assertGreaterEqual(len(frames), 3)
        for frame in frames:
            self.assertEqual(len(frame), 20)
            self.assertEqual(frame[-1], protocol.xor_checksum(frame[:-1]))

    def test_store_persist_reload_and_delete(self) -> None:
        async def _exercise() -> None:
            fake = _FakeHAStore()
            store = presets_mod.CustomPresetStore(fake)
            st = state_mod.ProjectorState()

            p1 = presets_mod.CustomPreset.from_state("Zebra Night", st)
            p2 = presets_mod.CustomPreset.from_state("Aurora Calm", st)
            await store.async_save_preset(p1)
            await store.async_save_preset(p2)

            self.assertEqual(store.labels(), ["★ Aurora Calm", "★ Zebra Night"])
            self.assertIsNotNone(store.get("Aurora Calm"))
            self.assertIsNotNone(store.get("★ Aurora Calm"))

            # Reload into fresh store from persisted dict
            reloaded = presets_mod.CustomPresetStore(fake)
            await reloaded.async_load()
            self.assertEqual(reloaded.labels(), ["★ Aurora Calm", "★ Zebra Night"])

            deleted = await reloaded.async_delete_preset("Zebra Night")
            self.assertEqual(deleted, "★ Zebra Night")
            self.assertEqual(reloaded.labels(), ["★ Aurora Calm"])
            self.assertIsNone(await reloaded.async_delete_preset("Does Not Exist"))

        asyncio.run(_exercise())


if __name__ == "__main__":
    unittest.main()
