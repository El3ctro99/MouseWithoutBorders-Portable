"""Regressions for pairing with El3ctro99's Windows portable fork."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from mwb_linux.config import Config
from mwb_linux.ui import MainWindow


class PortableKeyTests(unittest.TestCase):
    def test_existing_short_and_generated_keys_survive_save_reload(self):
        for key in ("abcd", "abcdefgh2345", "0123456789abcdef"):
            with self.subTest(length=len(key)), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "config.json"
                config = Config(host="WindowsPC", secret=key, machine_name="LinuxPC")
                config.validate(require_connection=True)
                config.save(path)
                loaded = Config.load(path)
                loaded.validate(require_connection=True)
                self.assertEqual(loaded.secret, key)

    def test_blank_and_too_short_keys_are_rejected(self):
        for key in ("", "abc", "    "):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "at least 4"):
                Config(host="WindowsPC", secret=key).validate(require_connection=True)

    def test_wizard_preserves_the_existing_twelve_character_key(self):
        entry = Mock()
        entry.get_text.return_value = "abcdefgh2345"
        form = SimpleNamespace(key_entry=entry, _apply=Mock())
        self.assertEqual(MainWindow.take_security_key(form), "abcdefgh2345")
        entry.set_text.assert_not_called()
        form._apply.assert_not_called()

    def test_wizard_can_link_using_the_windows_portable_key(self):
        form = SimpleNamespace(
            config=SimpleNamespace(machine_name="LinuxPC"),
            key_entry=Mock(), report=Mock(), _remember_matrix_names=Mock(),
            _matrix_names=["LinuxPC", "", "", ""], _enabled_slots={0},
            _render_matrix=Mock(), _apply=Mock(return_value=True),
            close_wizard=Mock(), _command=Mock(),
        )
        MainWindow.link_to_machine(form, "abcdefgh2345", "WindowsPC")
        form.report.assert_not_called()
        form.key_entry.set_text.assert_called_once_with("abcdefgh2345")
        self.assertEqual(form._matrix_names[1], "WindowsPC")
        form._command.assert_called_once_with("connect")

    def test_new_config_uses_the_portable_fork_encryption_profile(self):
        self.assertEqual(Config().crypto_profile, "random-100k")
        self.assertFalse(Config().check_updates)


if __name__ == "__main__":
    unittest.main()
