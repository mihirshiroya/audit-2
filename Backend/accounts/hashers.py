import bcrypt
from django.contrib.auth.hashers import BCryptPasswordHasher


class LegacyBCryptPasswordHasher(BCryptPasswordHasher):
    def encode(self, password, salt):
        # bcryptjs used only the first 72 UTF-8 bytes. Django upgrades the hash after verification.
        digest = bcrypt.hashpw(password.encode()[:72], salt).decode("ascii")
        return f"{self.algorithm}${digest}"
