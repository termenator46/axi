import hashlib
import secrets
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

Role = Literal["viewer", "operator", "approver", "admin"]
hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def verify(encoded: str, supplied: str) -> bool:
    try:
        return hasher.verify(encoded, supplied)
    except (InvalidHashError, VerificationError):
        return False


def can_submit(role: str) -> bool:
    return role in {"operator", "admin"}
