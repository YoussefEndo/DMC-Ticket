class AuthenticationError(Exception):
    """Base class for safe, non-diagnostic authentication failures."""


class InvalidCredentialsError(AuthenticationError):
    """The supplied credentials are not valid."""


class AccountDisabledError(AuthenticationError):
    """The local or directory account is disabled."""


class RoleResolutionError(AuthenticationError):
    """The directory groups do not map to exactly one DMC role."""


class RoleConflictError(RoleResolutionError):
    """The account belongs to both role groups."""


class MissingRoleGroupError(RoleResolutionError):
    """The account belongs to none of the configured role groups."""


class AuthenticationUnavailableError(AuthenticationError):
    """The authentication backend cannot currently be used safely."""


class LdapConfigurationError(AuthenticationUnavailableError):
    """The LDAP configuration is incomplete or unsafe."""
