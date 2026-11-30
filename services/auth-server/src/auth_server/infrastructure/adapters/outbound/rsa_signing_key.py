import base64
import hashlib
import json
from collections.abc import Mapping
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

ALGORITHM = "RS256"


class RsaSigningKey:
    """Implementa TokenSigner con una clave RSA y publica su parte pública (JWKS).

    La clave privada nunca sale de este objeto. Los agentes solo ven la
    pública, a través de `jwks()`, y con ella verifican las firmas.
    """

    def __init__(self, private_key: rsa.RSAPrivateKey) -> None:
        self._private_key = private_key
        public_jwk: dict[str, Any] = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        self.kid = _thumbprint(public_jwk)
        self._public_jwk = {
            **public_jwk,
            "kid": self.kid,
            "use": "sig",
            "alg": ALGORITHM,
        }

    @classmethod
    def generate(cls) -> "RsaSigningKey":
        return cls(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    def sign(self, claims: Mapping[str, object]) -> str:
        return jwt.encode(
            dict(claims),
            self._private_key,
            algorithm=ALGORITHM,
            headers={"kid": self.kid},
        )

    def jwks(self) -> dict[str, Any]:
        return {"keys": [dict(self._public_jwk)]}


def _thumbprint(jwk: Mapping[str, Any]) -> str:
    """`kid` derivado de la propia clave (RFC 7638).

    Una clave nueva produce un `kid` nuevo, así los agentes que tienen el JWKS
    en caché ven un `kid` desconocido y saben que deben refrescarlo.
    """
    canonical = json.dumps(
        {"e": jwk["e"], "kty": jwk["kty"], "n": jwk["n"]},
        separators=(",", ":"),
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
