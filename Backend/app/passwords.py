"""Argon2id password hashes. The hash never leaves this module in an API response."""

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

_hasher = PasswordHasher()
_DUMMY = _hasher.hash("westcrew-dummy-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY, password)
        matched = password_hash is not None
    except (VerifyMismatchError, VerificationError):
        return False
    if matched and _hasher.check_needs_rehash(password_hash):
        return True
    return matched


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
