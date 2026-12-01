"""Domain enumerations shared across models, schemas, and engine rules."""

from enum import Enum


class EntityType(str, Enum):
    PROJECT = "project"
    APPLICATION = "application"
    SERVICE = "service"
    SERVER = "server"
    PERSON = "person"
    ORGANIZATION = "organization"
    LOCATION = "location"
    OTHER = "other"


class SourceType(str, Enum):
    OFFICIAL_DOC = "official_doc"
    ARCHITECTURE_DECISION = "architecture_decision"
    COMMIT = "commit"
    TICKET = "ticket"
    USER_STATEMENT = "user_statement"
    CHAT = "chat"
    MANUAL = "manual"
    UNVERIFIED_RUMOR = "unverified_rumor"


class MemoryStatus(str, Enum):
    CURRENT = "CURRENT"
    HISTORICAL = "HISTORICAL"
    PENDING_REVIEW = "PENDING_REVIEW"
    DISPUTED = "DISPUTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"


class VerificationStatus(str, Enum):
    CONFIRMED = "CONFIRMED"
    PROVISIONAL = "PROVISIONAL"
    UNVERIFIED = "UNVERIFIED"
    REFUTED = "REFUTED"


class CertaintyLevel(str, Enum):
    DEFINITE = "DEFINITE"
    PROBABLE = "PROBABLE"
    UNCERTAIN = "UNCERTAIN"


class TemporalPrecision(str, Enum):
    EXACT_DATE = "EXACT_DATE"
    APPROXIMATE = "APPROXIMATE"
    FUTURE = "FUTURE"
    UNKNOWN = "UNKNOWN"


class ResolutionCategory(str, Enum):
    INSERT = "INSERT"
    DUPLICATE_MERGE = "DUPLICATE_MERGE"
    SUPERSEDE = "SUPERSEDE"
    COEXIST = "COEXIST"
    CONTRADICT = "CONTRADICT"
    REJECT = "REJECT"
    REVIEW = "REVIEW"


class ResolutionState(str, Enum):
    AUTO_RESOLVED = "AUTO_RESOLVED"
    OPEN = "OPEN"
    HUMAN_APPROVED = "HUMAN_APPROVED"
    HUMAN_REJECTED = "HUMAN_REJECTED"


class RelationType(str, Enum):
    SUPERSEDES = "SUPERSEDES"
    COEXISTS_WITH = "COEXISTS_WITH"
    CONFLICTS_WITH = "CONFLICTS_WITH"
    SUPPORTS = "SUPPORTS"
    DEPENDS_ON = "DEPENDS_ON"


class QueryIntent(str, Enum):
    CURRENT_STATE = "CURRENT_STATE"
    POINT_IN_TIME = "POINT_IN_TIME"
    HISTORY_TIMELINE = "HISTORY_TIMELINE"
    CONTEXT_SPECIFIC = "CONTEXT_SPECIFIC"
    CONFLICT_AUDIT = "CONFLICT_AUDIT"
    PROVENANCE_EVIDENCE = "PROVENANCE_EVIDENCE"

