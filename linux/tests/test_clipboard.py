import os
import random
import subprocess
import threading
import tempfile
from pathlib import Path
import unittest
import zlib
from unittest.mock import Mock, patch

from mwb_linux.clipboard import (
    ClipboardError,
    ClipboardManager,
    CommandClipboard,
    decode_text,
    encode_text,
    local_file_from_uri_list,
    trim_png,
)


class ClipboardTests(unittest.TestCase):
    def test_stop_waits_for_poll_and_prevents_late_packets(self):
        entered = threading.Event()
        release = threading.Event()
        packets = []

        class BlockingAdapter:
            def available_types(self):
                return ("text/plain;charset=utf-8",)

            def get_text(self):
                entered.set()
                if not release.wait(2):
                    raise AssertionError("test did not release clipboard read")
                return "late clipboard value"

        manager = ClipboardManager(packets.append, adapter=BlockingAdapter())
        manager.start()
        self.assertTrue(entered.wait(2))
        stopped = threading.Event()
        stopper = threading.Thread(target=lambda: (manager.stop(), stopped.set()))
        stopper.start()
        self.assertFalse(stopped.wait(0.05))
        release.set()
        stopper.join(2)

        self.assertFalse(stopper.is_alive())
        self.assertFalse(manager._thread)
        self.assertEqual(packets, [])

    def test_xwayland_is_preferred_over_the_windowed_gnome_fallback(self):
        with (
            patch.dict(
                os.environ,
                {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"},
                clear=True,
            ),
            patch("shutil.which", side_effect=lambda command: f"/usr/bin/{command}"),
        ):
            adapter = CommandClipboard()

        self.assertTrue(adapter.wayland)
        self.assertTrue(adapter.x11)
        self.assertTrue(adapter.use_x11)

    def test_kde_native_text_and_dolphin_file_with_xwayland_present(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE:Plasma"}
        with patch.dict(os.environ, env, clear=True), patch("shutil.which", return_value="/bin/tool"):
            adapter = CommandClipboard()
        self.assertFalse(adapter.use_x11)
        sent, files = [], []
        manager = ClipboardManager(sent.append, adapter=adapter, file_changed=files.append)
        path = Path(__file__).resolve()
        with patch.object(adapter, "_run", side_effect=[
            b"text/plain", ClipboardError("no charset"), "árvíz".encode(),
            b"text/plain\ntext/uri-list", path.as_uri().encode(), b"", b"",
        ]) as run:
            manager._poll_once()
            self.assertEqual(decode_text(bytes().join(packet.clipboard_payload for packet in sent[:-1])), "árvíz")
            count = len(sent)
            manager._poll_once()
            self.assertEqual(files[-1], path)
            self.assertEqual(len(sent), count)
            adapter.set_text("ok")
            adapter.set_file(path)
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual([cmd[0] for cmd in commands], ["wl-paste"] * 5 + ["wl-copy"] * 2)
            self.assertEqual(commands[2][-1], "text/plain")
            self.assertEqual(commands[4][-1], "text/uri-list")

    def test_kde_missing_wayland_writer_keeps_xclip_for_both_directions(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
        with patch.dict(os.environ, env, clear=True), patch(
            "shutil.which", side_effect=lambda name: None if name == "wl-copy" else name
        ):
            self.assertTrue(CommandClipboard().use_x11)

    def test_command_helpers_do_not_inherit_desktop_activation(self):
        adapter = CommandClipboard.__new__(CommandClipboard)
        with (
            patch.dict(
                "os.environ",
                {
                    "WAYLAND_DISPLAY": "wayland-0",
                    "GIO_LAUNCHED_DESKTOP_FILE": "/tmp/mwb.desktop",
                    "GIO_LAUNCHED_DESKTOP_FILE_PID": "123",
                    "XDG_ACTIVATION_TOKEN": "token",
                },
            ),
            patch("subprocess.run") as run,
        ):
            run.return_value.stdout = b"text/plain\n"
            adapter._run(["wl-paste", "--list-types"])

        environment = run.call_args.kwargs["env"]
        self.assertEqual(environment["WAYLAND_DISPLAY"], "wayland-0")
        self.assertNotIn("GIO_LAUNCHED_DESKTOP_FILE", environment)
        self.assertNotIn("GIO_LAUNCHED_DESKTOP_FILE_PID", environment)
        self.assertNotIn("XDG_ACTIVATION_TOKEN", environment)

    def test_background_clipboard_writers_do_not_hold_a_stdout_pipe(self):
        adapter = CommandClipboard.__new__(CommandClipboard)
        adapter._native_kde = False
        for x11 in (True, False):
            adapter.x11 = x11
            with self.subTest(x11=x11), patch("subprocess.run") as run:
                run.return_value.stdout = None
                adapter.set_file(Path("/tmp/example.txt"))
                adapter.set_text("")
                adapter.set_image(b"png")
                for call in run.call_args_list:
                    self.assertEqual(call.kwargs["stdout"], subprocess.DEVNULL)
                run.return_value.stdout = b"text/uri-list\n"
                self.assertEqual(adapter.available_types(), ("text/uri-list",))
                self.assertEqual(run.call_args.kwargs["stdout"], subprocess.PIPE)

    def test_single_file_uri_and_remote_echo_suppression(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "árvíz tükör.txt"
            path.write_text("test")
            uri = path.as_uri().encode()
            self.assertEqual(local_file_from_uri_list(uri + b"\r\n"), path)
            self.assertIsNone(local_file_from_uri_list(uri + b"\n" + uri))
            self.assertIsNone(local_file_from_uri_list(b"file://remote/tmp/file"))
            adapter = Mock()
            adapter.available_types.return_value = ("text/uri-list", "text/plain")
            adapter.get_file.return_value = path
            changed = Mock()
            manager = ClipboardManager(Mock(), adapter=adapter, file_changed=changed)
            manager._poll_once()
            changed.assert_called_once_with(path)
            adapter.get_text.assert_not_called()
            changed.reset_mock()
            manager.receive_file(path, lambda: True)
            manager._poll_once()
            changed.assert_not_called()
            adapter.set_file.assert_called_once_with(path)

    def test_unicode_round_trip(self):
        text = "PowerToys — שלום — こんにちは 👋\nsecond line"
        self.assertEqual(decode_text(encode_text(text)), text)

    def test_trailing_packet_padding_is_ignored(self):
        data = encode_text("hello") + b"\0" * 47
        self.assertEqual(decode_text(data), "hello")

    def test_invalid_data_rejected(self):
        with self.assertRaises(ClipboardError):
            decode_text(b"not deflate data")

    def test_decompression_bomb_rejected(self):
        compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        data = compressor.compress(b"x" * 4096) + compressor.flush()
        with self.assertRaises(ClipboardError):
            decode_text(data) if False else __import__(
                "mwb_linux.clipboard", fromlist=["_inflate_bounded"]
            )._inflate_bounded(data, 100)

    def test_png_padding_trim(self):
        fake = b"\x89PNG\r\n\x1a\n" + b"data" + b"IEND" + b"crc!" + b"\0" * 20
        self.assertEqual(trim_png(fake), fake[:-20])

    def test_deterministic_decompression_fuzz(self):
        rng = random.Random(0xC11B04AD)
        for _ in range(1_000):
            try:
                decode_text(rng.randbytes(rng.randrange(0, 512)))
            except (ClipboardError, UnicodeError):
                pass


if __name__ == "__main__":
    unittest.main()
