class OAuthError(Exception):
    """Error del protocolo OAuth2 (RFC 6749 §5.2).

    `error_code` es el valor estándar del campo `error` de la respuesta.
    El código HTTP no vive aquí: lo decide el adaptador HTTP.
    """

    error_code = "server_error"

    def __init__(self, description: str | None = None) -> None:
        self.description = description
        super().__init__(description or self.error_code)


class InvalidClientError(OAuthError):
    """El client no existe o su secreto es incorrecto (no se dice cuál)."""

    error_code = "invalid_client"


class UnsupportedGrantTypeError(OAuthError):
    error_code = "unsupported_grant_type"


class InvalidScopeError(OAuthError):
    error_code = "invalid_scope"


class InvalidTargetError(OAuthError):
    """La audiencia pedida no está permitida para este client (RFC 8707)."""

    error_code = "invalid_target"
