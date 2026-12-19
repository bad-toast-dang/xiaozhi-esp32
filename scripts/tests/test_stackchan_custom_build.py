"""Tests for custom StackChan wake-word build config and Section 8 board hooks."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "build_stackchan_custom", ROOT / "scripts" / "build_stackchan_custom.py"
)
custom_build = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(custom_build)


class StackChanCustomBuildTests(unittest.TestCase):
    def test_custom_wake_word_fragment_preserves_board_and_gulan(self):
        env = custom_build.parse_env_file(
            ROOT / "docs" / "examples" / "stackchan-device.env.example"
        )
        lines = custom_build.build_stackchan_sdkconfig_lines(env)
        joined = "\n".join(lines)
        self.assertIn("CONFIG_BOARD_TYPE_STACKCHAN=y", lines)
        self.assertIn("CONFIG_SPIRAM_MODE_QUAD=y", lines)
        self.assertIn("CONFIG_USE_EMOTE_MESSAGE_STYLE=y", lines)
        self.assertIn("CONFIG_USE_CUSTOM_WAKE_WORD=y", lines)
        self.assertIn('CONFIG_CUSTOM_WAKE_WORD="ni hao gu lan"', lines)
        self.assertIn('CONFIG_CUSTOM_WAKE_WORD_DISPLAY="你好顾岚"', lines)
        self.assertIn('CONFIG_WAKE_WORD_DISPLAY_NAME="你好顾岚"', lines)
        self.assertIn("CONFIG_SR_MN_CN_MULTINET7_QUANT=y", lines)
        self.assertIn("CONFIG_LANGUAGE_ZH_CN=y", lines)
        self.assertIn('CONFIG_OTA_URL="https://voice.example.org/xiaozhi/ota/"', joined)

    def test_verify_generated_sdkconfig_rejects_disabled_custom_wake(self):
        env = {
            "STACKCHAN_WAKE_WORD": "ni hao gu lan",
            "STACKCHAN_WAKE_WORD_DISPLAY": "你好顾岚",
            "STACKCHAN_OTA_URL": "https://voice.example.org/xiaozhi/ota/",
        }
        with tempfile.TemporaryDirectory() as tmp:
            sdkconfig = Path(tmp) / "sdkconfig"
            sdkconfig.write_text(
                "\n".join([
                    "CONFIG_BOARD_TYPE_STACKCHAN=y",
                    "CONFIG_USE_CUSTOM_WAKE_WORD=n",
                    'CONFIG_CUSTOM_WAKE_WORD="ni hao gu lan"',
                    'CONFIG_CUSTOM_WAKE_WORD_DISPLAY="你好顾岚"',
                    "CONFIG_SR_MN_CN_MULTINET7_QUANT=y",
                    'CONFIG_OTA_URL="https://voice.example.org/xiaozhi/ota/"',
                ]),
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                custom_build.verify_generated_sdkconfig(sdkconfig, env)

    def test_verify_assets_multinet_checks_command_action_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = Path(tmp) / "assets"
            assets_dir.mkdir()
            (assets_dir / "index.json").write_text(
                json.dumps({
                    "multinet_model": {
                        "commands": [
                            {
                                "command": "ni hao gu lan",
                                "text": "你好顾岚",
                                "action": "wake",
                            }
                        ]
                    }
                }),
                encoding="utf-8",
            )
            custom_build.verify_assets_multinet(Path(tmp), "ni hao gu lan", "你好顾岚")

    def test_stackchan_board_enforces_clamped_local_nod_and_no_angle_protocol(self):
        source = (ROOT / "main" / "boards" / "m5stack" / "stackchan" / "stackchan.cc").read_text(
            encoding="utf-8"
        )
        self.assertIn("OnDeviceStateChanged", source)
        self.assertIn("OnTurnKindEvent", source)
        self.assertIn('"memory_saved"', source)
        self.assertIn('"memory_updated"', source)
        self.assertIn("TriggerSaveNodOnce", source)
        self.assertIn("Clamp(BOOT_INIT_PITCH_DEG + NOD_PITCH_OFFSET_DEG", source)


if __name__ == "__main__":
    unittest.main()
