"""Optional Linux integration check with two private Xvfb displays and xclip.

Run python3 -m tests.verify_x11_file_clipboard from linux/. Only the control
packet dispatch is simulated. The file crosses an encrypted TCP connection.
"""

import os
import secrets
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from mwb_linux.clipboard import ClipboardManager, CommandClipboard
from mwb_linux.config import Config
from mwb_linux.file_transfer import FileTransferManager, TransferPeer
from mwb_linux.protocol import PackageType


@contextmanager
def private_display():
    with subprocess.Popen(
        ["Xvfb", "-displayfd", "1", "-nolisten", "tcp", "-noreset"],
        stdout=subprocess.PIPE, text=True,
    ) as server:
        try:
            yield ":" + str(int(server.stdout.readline()))
        finally:
            server.terminate()


class DisplayClipboard(CommandClipboard):
    def __init__(self, display):
        super().__init__()
        self.display = display
        if not self.use_x11:
            raise RuntimeError("xclip is required for this test")

    def _run(self, command, data=None):
        return super()._run([command[0], "-display", self.display, *command[1:]], data)


class ClipboardLoopback(unittest.TestCase):
    def test_file_round_trip_without_drag_windows(self):
        with (
            private_display() as left,
            private_display() as right,
            patch.dict(os.environ, DISPLAY=left),
            tempfile.TemporaryDirectory() as directory,
        ):
            root = Path(directory)
            source = root / "árvíz tükör.bin"
            source.write_bytes(os.urandom(1024 * 1024 + 17))
            for index, (first, second) in enumerate(((left, right), (right, left))):
                destination = root / str(index)
                self.transfer(first, second, source, destination)
                received = destination / source.name
                self.assertEqual(received.read_bytes(), source.read_bytes())
                source = received

    def transfer(self, first, second, source, destination):
        secret = secrets.token_hex(8)
        sender = Config(machine_name="Sender", machine_id=10, secret=secret,
                        port=0, machine_matrix=["Sender", "Receiver", "", ""])
        receiver = Config(machine_name="Receiver", machine_id=20, secret=secret)
        a = TransferPeer("Sender", 10, "::1", "random-100k")
        b = TransferPeer("Receiver", 20, "::1", "random-100k")
        packets, echoes, status = [], [], []
        send = FileTransferManager(sender, packets.append, lambda _: b, lambda _: b, status.append)
        incoming = ClipboardManager(echoes.append, adapter=DisplayClipboard(second))
        receive = FileTransferManager(
            receiver, echoes.append, lambda _: a, lambda _: a, status.append,
            destination_root=destination, clipboard_received=incoming.receive_file,
        )
        incoming.file_changed = receive.set_clipboard_file
        outgoing = ClipboardManager(
            packets.append, adapter=DisplayClipboard(first), file_changed=send.set_clipboard_file,
        )
        try:
            send.start()
            receiver.port = send._listener.getsockname()[1]
            outgoing.adapter.set_file(source)
            outgoing._poll_once()
            send.control_changed(20)
            self.assertIsNone(send._drag_monitor_process)
            self.assertFalse(send._probe_running)
            self.assertEqual([p.type for p in packets], [PackageType.CLIPBOARD])
            packets[0].src = a.machine_id
            receive.process_packet(packets[0])
            deadline = time.monotonic() + 10
            while receive._clipboard_download_running and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertFalse(receive._clipboard_download_running)
            self.assertEqual(incoming.adapter.get_file(), destination / source.name)
            incoming._poll_once()
            self.assertEqual(echoes, [])
        finally:
            receive.stop()
            send.stop()
        self.assertIn(f"Sent {source.name}", status)


if __name__ == "__main__":
    unittest.main()
