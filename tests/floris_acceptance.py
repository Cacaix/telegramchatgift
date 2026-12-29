"""Opt-in Linux test of every live key in one offline FlorisBoard worker."""

from __future__ import annotations

import os
import select
import tempfile
import unittest
import uuid
from pathlib import Path

from studio.adapters.live import floris_worker
from studio.adapters.native import NativeHost
from studio.staging.application import emoji_keys
from studio.wire import canonical


class KeyboardAcceptance(unittest.TestCase):
    def read(self, fifo, size):
        data = bytearray()
        while len(data) < size:
            self.assertTrue(select.select([fifo], [], [], 30)[0], "Keyboard stopped responding")
            part = os.read(fifo, min(size - len(data), 131072))
            self.assertTrue(part, "Keyboard closed its stream early")
            data.extend(part)
        return data

    def packet(self, fifo, expected, *, emoji=False):
        length = int.from_bytes(self.read(fifo, 2), "big")
        # Java writeUTF encodes each half of a surrogate pair separately.
        value = self.read(fifo, length).decode("utf-8", "surrogatepass")
        self.assertEqual(value.encode("utf-16-le", "surrogatepass"), expected.encode("utf-16-le"))
        count = int.from_bytes(self.read(fifo, 4), "big")
        if emoji or not expected:
            self.assertEqual(count, 2 if emoji else 1)
        else:
            self.assertIn(count, range(2, 11))
        for _ in range(count):
            frame = self.read(fifo, 720 * 617 * 4)
            self.assertEqual(frame[3], 0)  # transparent overlap above the IME
            self.assertEqual(frame[720 * 135 * 4 + 3], 255)

    def test_all_live_keys(self):
        emoji = emoji_keys()
        alphabet = "Ёё" + "".join(chr(n) for n in range(ord("А"), ord("я") + 1))
        symbols = "".join(chr(n) for n in range(32, 127)) + "₽€£¥¢№—–«»…•√π÷×¶∆°✓"
        # Include a page turn inside each reply, then reset across replies and scenes.
        keys = sorted(emoji) + list(alphabet + symbols)
        replies = [keys[i : i + 30] for i in range(0, len(keys), 30)]
        host = NativeHost(Path(os.environ["STUDIO_HOST"]) if os.getenv("STUDIO_HOST") else None)
        with tempfile.TemporaryDirectory() as temp, floris_worker(host, Path(temp)) as ime:
            self.assertIsNotNone(ime, "Set STUDIO_FLORIS_APP to the compiled FlorisBoard app directory")
            for i in range(0, len(replies), 8):
                batch = replies[i : i + 8]
                work = Path(temp, uuid.uuid4().hex)
                (work / "input").mkdir(parents=True)
                (work / "input/live.json").write_bytes(canonical(["".join(reply) for reply in batch]))
                os.mkfifo(work / "keyboard", 0o600)
                with open(work / "keyboard", "rb", buffering=0, opener=self.open_fifo) as pipe:
                    ime.stdin.write((work.name + "\n").encode("ascii"))
                    ime.stdin.flush()
                    fifo = pipe.fileno()
                    self.assertEqual(self.read(fifo, 4), b"FL\x02\x00")
                    self.packet(fifo, "")
                    for reply in batch:
                        for key in reply:
                            try:
                                self.packet(fifo, key, emoji=key in emoji)
                            except AssertionError as error:
                                self.fail(f"Keyboard error on {key!r} in {reply!r}: {error}")
                    self.assertEqual(self.read(fifo, 4), b"\xff" * 4)

    @staticmethod
    def open_fifo(path, flags):
        return os.open(path, flags | os.O_NONBLOCK)


if __name__ == "__main__":
    unittest.main()
