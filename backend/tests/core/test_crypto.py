import unittest

from alfheim_task.core.crypto import (
    EncryptionNotConfiguredError,
    SecretCipher,
    SecretDecryptionError,
)


class TestSecretCipher(unittest.TestCase):
    def test_encrypt_decrypt_round_trip_and_unique_nonces(self) -> None:
        cipher = SecretCipher("a" * 64)
        self.assertTrue(cipher.is_configured)

        token_1 = cipher.encrypt("super-secret-ha-token", aad="dobby:api_token")
        token_2 = cipher.encrypt("super-secret-ha-token", aad="dobby:api_token")

        self.assertTrue(token_1.startswith("enc:v1:"))
        self.assertNotEqual(token_1, token_2)
        self.assertNotIn("super-secret-ha-token", token_1)
        self.assertEqual(cipher.decrypt(token_1, aad="dobby:api_token"), "super-secret-ha-token")
        self.assertEqual(cipher.decrypt(token_2, aad="dobby:api_token"), "super-secret-ha-token")

    def test_rejects_wrong_aad_wrong_key_and_tampered_payload(self) -> None:
        cipher = SecretCipher("a" * 64)
        other_cipher = SecretCipher("b" * 64)
        token = cipher.encrypt("my-webhook-secret-1234", aad="dobby:webhook_secret")

        with self.assertRaises(SecretDecryptionError):
            cipher.decrypt(token, aad="dobby:api_token")

        with self.assertRaises(SecretDecryptionError):
            cipher.decrypt(token, aad="other-house:webhook_secret")

        with self.assertRaises(SecretDecryptionError):
            other_cipher.decrypt(token, aad="dobby:webhook_secret")

        tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
        with self.assertRaises(SecretDecryptionError):
            cipher.decrypt(tampered, aad="dobby:webhook_secret")

        with self.assertRaises(SecretDecryptionError):
            cipher.decrypt("plaintext-not-encrypted", aad="dobby:webhook_secret")

    def test_unconfigured_cipher_fails_closed_and_short_key_raises(self) -> None:
        unconfigured = SecretCipher("")
        self.assertFalse(unconfigured.is_configured)

        with self.assertRaises(EncryptionNotConfiguredError):
            unconfigured.encrypt("secret", aad="dobby:api_token")

        with self.assertRaises(EncryptionNotConfiguredError):
            unconfigured.decrypt("enc:v1:abc", aad="dobby:api_token")

        with self.assertRaises(ValueError):
            SecretCipher("too-short-key")


if __name__ == "__main__":
    unittest.main()
