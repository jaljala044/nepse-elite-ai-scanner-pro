"""Structural verification only; hashes do not establish source rights."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import hmac
import re


@dataclass(frozen=True)
class CaptureCheck:
    integrity_valid: bool
    causal: bool
    reasons: tuple[str, ...]
    rights_verified: bool = False
    admission_allowed: bool = False


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("timezone required")
    return parsed


def verify_capture(raw: bytes, expected_sha256: str, expected_size: int,
                   captured_at: str, available_at: str, cutoff: str):
    reasons = []
    digest_valid = (isinstance(expected_sha256, str)
                    and re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is not None
                    and hmac.compare_digest(sha256(raw).hexdigest(), expected_sha256))
    size_valid = type(expected_size) is int and expected_size > 0 and len(raw) == expected_size
    if not digest_valid:
        reasons.append("hash_mismatch")
    if not size_valid:
        reasons.append("size_mismatch")
    try:
        causal = timestamp(captured_at) <= timestamp(available_at) <= timestamp(cutoff)
    except (ValueError, TypeError, AttributeError, OverflowError):
        causal = False
    if not causal:
        reasons.append("availability_unverified")
    return CaptureCheck(digest_valid and size_valid, causal, tuple(reasons))
