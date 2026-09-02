class DomainError(Exception):
    http_status = 400
    code = "domain_error"


class InvalidDateRangeError(DomainError):
    code = "invalid_date_range"


class TripNotFoundError(DomainError):
    http_status = 404
    code = "trip_not_found"


class ConversationNotFoundError(DomainError):
    http_status = 404
    code = "conversation_not_found"


class InvalidCredentialsError(DomainError):
    http_status = 401
    code = "invalid_credentials"


class EmailAlreadyRegisteredError(DomainError):
    http_status = 409
    code = "email_already_registered"


class InvalidTokenError(DomainError):
    http_status = 401
    code = "invalid_token"


class IncompleteRequirementError(DomainError):
    code = "incomplete_requirement"
