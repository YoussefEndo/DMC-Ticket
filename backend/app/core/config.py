from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SUPPORTED_IMAGE_MIME_TYPES = ("image/png", "image/jpeg", "image/webp")


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", PROJECT_ROOT / "backend" / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "DMC Ticket Management API"
    app_version: str = "0.5.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    database_url: str
    frontend_origin: str = "http://localhost:3000"
    storage_dir: Path = PROJECT_ROOT / "storage" / "uploads"
    max_upload_size_mb: int = Field(default=10, ge=1, le=100)
    allowed_image_types: str = "image/png,image/jpeg,image/webp"

    # JWT / session
    jwt_secret_key: SecretStr
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    cookie_samesite: Literal["lax", "strict"] = "lax"

    # Active Directory / LDAPS. Empty values disable LDAP authentication.
    ldap_server: str | None = None
    ldap_port: int = Field(default=636, ge=1, le=65535)
    ldap_base_dn: str | None = None
    ldap_bind_dn: str | None = None
    ldap_bind_password: SecretStr | None = None
    ldap_use_ssl: bool = True
    ldap_ca_cert_path: str | None = None
    ldap_group_search_base: str | None = None
    ldap_group_demandeur_dn: str | None = None
    ldap_group_administrateur_dn: str | None = None
    ldap_group_membership_attribute: str = "memberOf"
    ldap_nested_groups_enabled: bool = False

    @field_validator("storage_dir", mode="after")
    @classmethod
    def resolve_storage_dir(cls, value: Path) -> Path:
        resolved = value.resolve() if value.is_absolute() else (PROJECT_ROOT / value).resolve()
        frontend_root = (PROJECT_ROOT / "frontend").resolve()
        if resolved == frontend_root or resolved.is_relative_to(frontend_root):
            raise ValueError(
                "STORAGE_DIR must not be inside the frontend application directory"
            )
        return resolved

    @field_validator("allowed_image_types", mode="after")
    @classmethod
    def validate_allowed_image_types(cls, value: str) -> str:
        selected = [item.strip().lower() for item in value.split(",") if item.strip()]
        if not selected:
            raise ValueError("ALLOWED_IMAGE_TYPES must contain at least one image MIME type")
        supported = set(SUPPORTED_IMAGE_MIME_TYPES)
        unsupported = [item for item in selected if item not in supported]
        if unsupported:
            raise ValueError(
                "ALLOWED_IMAGE_TYPES contains unsupported types: "
                + ", ".join(unsupported)
            )
        return ",".join(dict.fromkeys(selected))

    @field_validator(
        "ldap_server",
        "ldap_base_dn",
        "ldap_bind_dn",
        "ldap_ca_cert_path",
        "ldap_group_search_base",
        "ldap_group_demandeur_dn",
        "ldap_group_administrateur_dn",
        "ldap_group_membership_attribute",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        return cleaned or None

    @field_validator("ldap_bind_password", mode="before")
    @classmethod
    def empty_bind_password_is_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            return None if value.get_secret_value() == "" else value
        if isinstance(value, str) and value == "":
            return None
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 32 or secret.lower().startswith(("change-me", "changeme")):
            raise ValueError(
                "JWT_SECRET_KEY must be at least 32 characters and must not be a placeholder"
            )
        return value

    @model_validator(mode="after")
    def enforce_ldaps(self) -> "Settings":
        if self.ldap_server and not self.ldap_use_ssl:
            raise ValueError("LDAP_USE_SSL must be true: credentials may only be sent over LDAPS")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def ldap_enabled(self) -> bool:
        return bool(self.ldap_server)

    @property
    def allowed_image_mime_types(self) -> tuple[str, ...]:
        return tuple(self.allowed_image_types.split(","))

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
