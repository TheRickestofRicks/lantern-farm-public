"""Tests for scripts/privacy_scan.py (the scan itself is run on the tree too)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))

import privacy_scan  # noqa: E402


def _png_with_text(key: str, text: str) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return len(body).to_bytes(4, "big") + kind + body + crc.to_bytes(4, "big")
    ihdr = (1).to_bytes(4, "big") * 2 + bytes([8, 0, 0, 0, 0])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"tEXt", key.encode() + b"\0" + text.encode())
            + chunk(b"IEND", b""))


class PrivacyScanRules(unittest.TestCase):
    def _hits(self, line: str, path: str = "x.md"):
        fails, reviews = [], []
        privacy_scan.scan_line(path, 1, line, fails, reviews)
        return fails, reviews

    def test_private_words_paths_emails_and_ips_fail(self):
        for line in (
            "saved at /home/someone/farm",
            "write to someone@example.com",
            "bound to 192.168.1.20",
            "token ghp_abcdefghijklmnop1234",
            "we live on the prairies",
        ):
            fails, _ = self._hits(line)
            self.assertTrue(fails, line)

    def test_loopback_identifiers_and_game_words_pass(self):
        for line in (
            "open http://127.0.0.1:8790",
            "def test_slow_energy_trickles_while_working_with_travel_boots(self):",
            "class Round2SnowPickaxeHomesickAndCombat(unittest.TestCase):",
            "# ---------------------------------------------------------------- rings",
            "three sisters: corn, bush bean and squash",
        ):
            fails, _ = self._hits(line)
            self.assertEqual(fails, [], line)

    def test_review_words_are_listed_not_failed(self):
        fails, reviews = self._hits("forge a Promise Ring pair")
        self.assertEqual(fails, [])
        self.assertTrue(reviews)

    def test_matches_are_masked(self):
        self.assertEqual(privacy_scan.mask("secretvalue"), "s*********e")

    def test_png_text_chunks_are_read(self):
        data = _png_with_text("Author", "someone@example.com")
        self.assertEqual(privacy_scan.png_text(data), ["Author: someone@example.com"])


class PrivacyScanOnThisTree(unittest.TestCase):
    def test_the_public_tree_has_no_failures(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "privacy_scan.py")],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
