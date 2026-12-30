from enum import StrEnum


class RelationshipType(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    PARTIALLY_SUPPORTS = "partially_supports"
    CONTEXTUALIZES = "contextualizes"
    DOES_NOT_ADDRESS = "does_not_address"
    INSUFFICIENT_INFORMATION = "insufficient_information"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    CONTRADICTED = "contradicted"
    INSUFFICIENT = "insufficient"


class VerificationMethod(StrEnum):
    MODEL = "model"
    RULE = "rule"
    HUMAN = "human"


class SourceTier(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    TERTIARY = "tertiary"
    UNRATED = "unrated"


class SourceType(StrEnum):
    PEER_REVIEWED_PAPER = "peer_reviewed_paper"
    PREPRINT = "preprint"
    OFFICIAL_DOCUMENTATION = "official_documentation"
    OFFICIAL_REPORT = "official_report"
    CODE_REPOSITORY = "code_repository"
    NEWS_ARTICLE = "news_article"
    BLOG_POST = "blog_post"
    WIKI_ARTICLE = "wiki_article"
    FORUM_POST = "forum_post"
    SOCIAL_POST = "social_post"
    OTHER = "other"


class Modality(StrEnum):
    TEXT = "text"
    TABLE = "table"
    FIGURE = "figure"
    CHART = "chart"
    DIAGRAM = "diagram"
    IMAGE = "image"
    CODE = "code"
    STRUCTURED_RECORD = "structured_record"
    SPREADSHEET_RANGE = "spreadsheet_range"
    TRANSCRIPT = "transcript"
    FILING_FACT = "filing_fact"
    EMAIL = "email"
    HEALTH_RECORD = "health_record"
    # Kept beyond the plan's list: transcripts of audio and video use them (2.12).
    AUDIO = "audio"
    VIDEO = "video"


class AnswerStatus(StrEnum):
    STRONG = "strong"
    LIMITED = "limited"
    CONTRADICTORY = "contradictory"
    OUTDATED = "outdated"
    UNRELIABLE = "unreliable"
    INSUFFICIENT = "insufficient"
    NONE = "none"


class QueryType(StrEnum):
    COMPARISON = "comparison"
    VERIFICATION = "verification"
    SYNTHESIS = "synthesis"
    CAPABILITY_CHECK = "capability_check"
