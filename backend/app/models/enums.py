from enum import Enum


class AuthProvider(str, Enum):
    LOCAL = "LOCAL"
    LDAP = "LDAP"


class Role(str, Enum):
    DEMANDEUR = "DEMANDEUR"
    ADMINISTRATEUR = "ADMINISTRATEUR"


class TicketStatus(str, Enum):
    NOUVEAU = "NOUVEAU"
    EN_COURS = "EN_COURS"
    EN_ATTENTE_VALIDATION = "EN_ATTENTE_VALIDATION"
    CLOTURE = "CLOTURE"


class ValidationStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class IncidentType(str, Enum):
    ERRONEOUS_DECLARATION = "ERRONEOUS_DECLARATION"
    MISSING_DECLARATION = "MISSING_DECLARATION"
    NEW_MOLD_VALIDATION = "NEW_MOLD_VALIDATION"
    OTHER = "OTHER"


class TicketSource(str, Enum):
    APPLICATION = "APPLICATION"
    EMAIL = "EMAIL"
    MANUAL_IMPORT = "MANUAL_IMPORT"


class DeclarationCompleteness(str, Enum):
    COMPLETE = "COMPLETE"
    PENDING_INFORMATION = "PENDING_INFORMATION"


class ProductionValidationStatus(str, Enum):
    NOT_READY = "NOT_READY"
    AWAITING_PRODUCTION = "AWAITING_PRODUCTION"
    VALIDATED = "VALIDATED"
    FAILED = "FAILED"
