"""Passwordless KDE wallet: the key matches kwallet's empty-password derivation."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aiws import wallet  # noqa: E402


class WalletTest(unittest.TestCase):
    def test_key_is_pbkdf2_sha512_of_empty_password(self):
        salt = bytes(range(56))
        key = wallet.empty_password_key(salt)
        self.assertEqual(len(key), 56)
        self.assertEqual(key, hashlib.pbkdf2_hmac("sha512", b"", salt, 50000, 56))

    def test_wallet_file_names_are_encoded_like_kwallet(self):
        self.assertEqual(wallet._encoded("kdewallet"), "kdewallet")
        self.assertEqual(wallet._encoded("my wallet"), "my;20wallet")


if __name__ == "__main__":
    unittest.main()
