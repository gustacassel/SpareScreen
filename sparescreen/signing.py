"""Checks a minisign signature (https://jedisct1.github.io/minisign/), so an update can prove
who made it and not only that the download is intact (see update.py).

Verify only, on purpose: the private key never comes near this code. Ed25519 is written out
here (RFC 8032, section 5.1) because Python has none built in and a compiled dependency for
one check per update isn't worth it. Nothing here is secret, so it needn't be constant time.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Optional, Tuple

P = 2 ** 255 - 19  # the field
L = 2 ** 252 + 27742317777372353535851937790883648493  # the base point's order
D = -121665 * pow(121666, P - 2, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)

Point = Tuple[int, int, int, int]  # extended coordinates: x = X/Z, y = Y/Z, x*y = T/Z


def _add(p: Point, q: Point) -> Point:
    a = (p[1] - p[0]) * (q[1] - q[0]) % P
    b = (p[1] + p[0]) * (q[1] + q[0]) % P
    c = 2 * p[3] * q[3] * D % P
    d = 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % P, g * h % P, f * g % P, e * h % P


def _multiply(scalar: int, point: Point) -> Point:
    total: Point = (0, 1, 1, 0)
    while scalar:
        if scalar & 1:
            total = _add(total, point)
        point = _add(point, point)
        scalar >>= 1
    return total


def _decode(data: bytes) -> Optional[Point]:
    """The 32 bytes of a point -> the point; None when they aren't one."""
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    if y >= P:
        return None
    square = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(square, (P + 3) // 8, P)
    if (x * x - square) % P:
        x = x * SQRT_M1 % P
    if (x * x - square) % P or (x == 0 and sign):
        return None
    if x & 1 != sign:
        x = P - x
    return x, y, 1, x * y % P


def _encode(point: Point) -> bytes:
    inverse = pow(point[2], P - 2, P)
    x, y = point[0] * inverse % P, point[1] * inverse % P
    return (y | (x & 1) << 255).to_bytes(32, "little")


_base = _decode((4 * pow(5, P - 2, P) % P).to_bytes(32, "little"))
assert _base is not None
BASE: Point = _base


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    key = _decode(public_key)
    s = int.from_bytes(signature[32:], "little")
    if key is None or s >= L:  # a larger s would be a second valid signature for the same message
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % L
    minus_key = (P - key[0], key[1], 1, P - key[3])
    return _encode(_add(_multiply(s, BASE), _multiply(h, minus_key))) == signature[:32]


def minisign_verify(public_key: str, data: bytes, signature_file: str) -> bool:
    """True when `signature_file` (the text of a .minisig) is a signature of `data` by
    `public_key` (the "RW..." line of minisign.pub). Anything malformed is just False."""
    lines = signature_file.strip().splitlines()
    if len(lines) != 4 or not lines[2].startswith("trusted comment: "):
        return False
    try:
        key = base64.b64decode(public_key.strip(), validate=True)
        signed = base64.b64decode(lines[1].strip(), validate=True)
        comment_signature = base64.b64decode(lines[3].strip(), validate=True)
    except (binascii.Error, ValueError):
        return False
    # Key: "Ed", key id (8), key (32). Signature: "Ed" (of the data) or "ED" (of its hash,
    # what minisign does today), key id (8), signature (64).
    if len(key) != 42 or key[:2] != b"Ed" or len(signed) != 74 or signed[2:10] != key[2:10]:
        return False
    if signed[:2] == b"ED":
        data = hashlib.blake2b(data).digest()
    elif signed[:2] != b"Ed":
        return False
    # The second signature covers the first and the trusted comment.
    comment = lines[2][len("trusted comment: "):].encode("utf-8")
    return (ed25519_verify(key[10:], data, signed[10:])
            and ed25519_verify(key[10:], signed[10:] + comment, comment_signature))
