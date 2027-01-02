import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from mwb_linux.config import Config
from mwb_linux.keymap import evdev_to_windows
from mwb_linux.input import InputManager


class HungarianKeysTests(unittest.TestCase):
    def test_normal_send_path_uses_the_configured_windows_layout(self):
        manager = SimpleNamespace(
            config=Config(windows_keyboard_layout="hu"),
            active_remote_name="WindowsLaptop", _peer_id=Mock(return_value=123),
            send_packet=Mock(),
        )
        InputManager._send_key(manager, 21, True)
        InputManager._send_key(manager, 21, False)
        self.assertEqual([call.args[0].keyboard for call in manager.send_packet.call_args_list],
                         [(0x5A, 0), (0x5A, 0x80)])

    def test_windows_hungarian_physical_key_vectors(self):
        # MapVirtualKeyEx(MAPVK_VSC_TO_VK_EX), Windows Hungarian HKL 040e040e.
        expected = {11: 0xC0, 12: 0xBF, 21: 0x5A, 41: 0x30,
                    44: 0x59, 53: 0xBD, 86: 0xE2}
        for code, vk in expected.items():
            with self.subTest(code=code):
                self.assertEqual(evdev_to_windows(code, True, "hu"), (vk, 0))
                self.assertEqual(evdev_to_windows(code, False, "hu"), (vk, 0x80))

    def test_modifiers_and_shortcuts_keep_their_flags(self):
        for code in (29, 42, 54, 56, 97, 100, 59, 103, 105):
            for down in (True, False):
                self.assertEqual(evdev_to_windows(code, down, "hu"),
                                 evdev_to_windows(code, down, "us"))
        self.assertIsNone(evdev_to_windows(9999, True, "hu"))

    def test_existing_settings_default_to_hungarian_and_explicit_us_survives_reload(self):
        self.assertEqual(Config().windows_keyboard_layout, "hu")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            Config(windows_keyboard_layout="us").save(path)
            self.assertEqual(Config.load(path).windows_keyboard_layout, "us")
