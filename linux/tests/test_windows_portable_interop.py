"""Vectors emitted by the portable fork's actual Encryption.cs, using public test keys."""

import base64
import json
import unittest
from pathlib import Path

from mwb_linux.crypto import CryptoProfile, EncryptedSocket
from mwb_linux.protocol import magic_number


class BufferedSocket:
    def __init__(self, data):
        self.data = data

    def recv(self, size):
        result, self.data = self.data[:size], self.data[size:]
        return result


class WindowsPortableInteropTests(unittest.TestCase):
    def test_windows_encryption_streams_and_pairing_hashes(self):
        path = Path(__file__).with_name("windows-portable-vectors.json")
        for vector in json.loads(path.read_text(encoding="utf-8")):
            with self.subTest(key_length=len(vector["secret"])):
                self.assertEqual(magic_number(vector["secret"]), vector["magic"])
                transport = BufferedSocket(base64.b64decode(vector["encrypted"]))
                stream = EncryptedSocket(transport, vector["secret"], CryptoProfile.RANDOM_100K)
                self.assertEqual(stream.receive(64), base64.b64decode(vector["plaintext"]))
                self.assertEqual(transport.data, b"")
