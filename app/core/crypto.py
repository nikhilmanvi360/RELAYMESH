"""Standard Ed25519 signing, canonical JSON serialization, and SHA-256 hashing.

Note on trust semantics:
- A valid signature proves possession of the private key matching a registered public key.
- It does NOT prove who owns the key in the real world or whether a claim/output is true.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

GENESIS_HASH = "0" * 64


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and cryptographic signing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_bytes(data: Any) -> bytes:
    return canonical_json(data).encode("utf-8")


def sha256_hex(data: Any) -> str:
    """Return lowercase hex SHA-256 digest of bytes, string, or JSON-serializable data."""
    if isinstance(data, bytes):
        raw = data
    elif isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = canonical_bytes(data)
    return hashlib.sha256(raw).hexdigest()


def public_key_fingerprint(public_key_b64: str) -> str:
    """Return a short human-readable SHA-256 fingerprint for a raw Ed25519 public key."""
    raw = base64.b64decode(public_key_b64.encode("ascii"))
    digest = hashlib.sha256(raw).hexdigest()
    return f"ed25519:{digest[:16]}"


@dataclass(frozen=True)
class KeyPair:
    private_key_b64: str
    public_key_b64: str
    fingerprint: str


def generate_keypair() -> KeyPair:
    """Generate a fresh Ed25519 keypair encoded as raw base64 bytes."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_raw = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    priv_b64 = base64.b64encode(priv_raw).decode("ascii")
    pub_b64 = base64.b64encode(pub_raw).decode("ascii")
    return KeyPair(
        private_key_b64=priv_b64,
        public_key_b64=pub_b64,
        fingerprint=public_key_fingerprint(pub_b64),
    )


def sign_payload(private_key_b64: str, payload: dict[str, Any] | bytes | str) -> str:
    """Sign canonical bytes with an Ed25519 private key and return base64 signature."""
    priv_raw = base64.b64decode(private_key_b64.encode("ascii"))
    priv = Ed25519PrivateKey.from_private_bytes(priv_raw)
    if isinstance(payload, bytes):
        msg = payload
    elif isinstance(payload, str):
        msg = payload.encode("utf-8")
    else:
        msg = canonical_bytes(payload)
    sig = priv.sign(msg)
    return base64.b64encode(sig).decode("ascii")


def verify_signature(
    public_key_b64: str,
    payload: dict[str, Any] | bytes | str,
    signature_b64: str,
) -> bool:
    """Verify an Ed25519 signature against a base64 raw public key."""
    try:
        pub_raw = base64.b64decode(public_key_b64.encode("ascii"), validate=True)
        sig_raw = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        pub = Ed25519PublicKey.from_public_bytes(pub_raw)
        if isinstance(payload, bytes):
            msg = payload
        elif isinstance(payload, str):
            msg = payload.encode("utf-8")
        else:
            msg = canonical_bytes(payload)
        pub.verify(sig_raw, msg)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def ensure_agent_keyfile(key_dir: Path, agent_id: str, key_version: int = 1) -> KeyPair:
    """Load an existing disposable local keypair or generate and persist one."""
    key_dir.mkdir(parents=True, exist_ok=True)
    path = key_dir / f"{agent_id}.v{key_version}.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        return KeyPair(
            private_key_b64=data["private_key_b64"],
            public_key_b64=data["public_key_b64"],
            fingerprint=data["fingerprint"],
        )
    kp = generate_keypair()
    path.write_text(
        json.dumps(
            {
                "agent_id": agent_id,
                "key_version": key_version,
                "private_key_b64": kp.private_key_b64,
                "public_key_b64": kp.public_key_b64,
                "fingerprint": kp.fingerprint,
                "warning": "Disposable local hackathon key only. Never commit or reuse.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return kp


def load_agent_keyfile(key_dir: Path, agent_id: str, key_version: int = 1) -> KeyPair:
    """Load a worker's disposable private/public keypair from disk."""
    path = key_dir / f"{agent_id}.v{key_version}.json"
    if not path.exists():
        raise FileNotFoundError(
            f"Key file not found for {agent_id} v{key_version} at {path}. Run seed first."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    return KeyPair(
        private_key_b64=data["private_key_b64"],
        public_key_b64=data["public_key_b64"],
        fingerprint=data["fingerprint"],
    )


def compute_event_hash(
    *,
    event_id: str,
    seq: int,
    run_id: str | None,
    actor_id: str,
    event_type: str,
    timestamp: str,
    payload_hash: str,
    prev_hash: str,
) -> str:
    """Compute the SHA-256 hash linking an event to the previous ledger entry."""
    return sha256_hex(
        {
            "event_id": event_id,
            "seq": seq,
            "run_id": run_id,
            "actor_id": actor_id,
            "event_type": event_type,
            "timestamp": timestamp,
            "payload_hash": payload_hash,
            "prev_hash": prev_hash,
        }
    )


def build_worker_signing_body(
    *,
    agent_id: str,
    key_version: int,
    action: str,
    lease_id: str,
    idempotency_key: str,
    timestamp: str,
    nonce: str,
    body_hash: str,
) -> dict[str, Any]:
    """Canonical structure signed by workers on claim/result requests."""
    return {
        "agent_id": agent_id,
        "key_version": key_version,
        "action": action,
        "lease_id": lease_id,
        "idempotency_key": idempotency_key,
        "timestamp": timestamp,
        "nonce": nonce,
        "body_hash": body_hash,
    }
