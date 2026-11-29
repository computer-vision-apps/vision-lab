"""Verify a provider-issued access token without network requests or token-directed key discovery."""

from __future__ import annotations

import hashlib
import json

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from vision_lab.errors import ConfigError
from vision_lab.service.profile import ServiceProfile

MAX_TOKEN_BYTES = 8192
MIN_RSA_BITS = 2048


class AccessTokens:
    def __init__(self, profile: ServiceProfile) -> None:
        try:
            key = load_pem_public_key(profile.public_key.read_bytes())
        except (OSError, ValueError) as exc:
            raise ConfigError("cannot load OIDC_PUBLIC_KEY") from exc
        if not isinstance(key, RSAPublicKey) or key.key_size < MIN_RSA_BITS:
            raise ConfigError("OIDC_PUBLIC_KEY must contain an RSA public key of at least 2048 bits")
        self.key = key
        self.profile = profile

    def owner(self, authorization: str) -> str | None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token or len(token) > MAX_TOKEN_BYTES:
            return None
        try:
            header = jwt.get_unverified_header(token)
            if header.get("typ") not in {"at+jwt", "application/at+jwt"}:
                return None
            claims = jwt.decode(
                token, self.key, algorithms=["RS256"], audience=self.profile.audience, issuer=self.profile.issuer,
                options={"require": ["iss", "sub", "aud", "iat", "exp", "client_id", "jti"]},
            )
            subject = claims["sub"]
            if any(not isinstance(claims[name], str) or not claims[name] for name in ("sub", "client_id", "jti")):
                return None
            principal = json.dumps([self.profile.issuer, subject], separators=(",", ":"))
            return hashlib.sha256(principal.encode()).hexdigest()
        except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
            return None
