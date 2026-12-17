from app.auth.errors import AccountDisabledError, InvalidCredentialsError
from app.auth.models import AuthenticatedIdentity
from app.core.security import verify_dummy_password, verify_password
from app.models.enums import AuthProvider
from app.models.user import User


class LocalAuthenticator:
    """Authenticate PostgreSQL-managed accounts with Argon2."""

    def authenticate(self, user: User, password: str) -> AuthenticatedIdentity:
        if user.password_hash:
            password_valid = verify_password(password, user.password_hash)
        else:
            verify_dummy_password(password)
            password_valid = False

        if user.auth_provider is not AuthProvider.LOCAL or not password_valid:
            raise InvalidCredentialsError
        if not user.is_active:
            raise AccountDisabledError

        return AuthenticatedIdentity(
            username=user.username,
            full_name=user.full_name,
            email=user.email,
            auth_provider=AuthProvider.LOCAL,
            role=user.role,
        )

    def reject_unknown(self, password: str) -> None:
        verify_dummy_password(password)
