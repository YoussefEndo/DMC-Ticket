from dataclasses import dataclass

from app.models.enums import AuthProvider, Role


@dataclass(frozen=True)
class AuthenticatedIdentity:
    """Normalized identity returned by an authentication provider."""

    username: str
    full_name: str
    email: str | None
    auth_provider: AuthProvider
    role: Role
