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


class ConversationMessageConflictError(DomainError):
    http_status = 409
    code = "conversation_message_conflict"


class ConversationRequiredError(DomainError):
    # 行程创建未携带 conversation_id：行程不能脱离会话独立存在（trip-generation spec）。
    # 应用层防御性抛错；正常路径由 presentation 层 Pydantic 必填校验先于 use case 拦截。
    http_status = 400
    code = "conversation_required"


class InvalidCredentialsError(DomainError):
    http_status = 401
    code = "invalid_credentials"


class EmailAlreadyRegisteredError(DomainError):
    http_status = 409
    code = "email_already_registered"


class InvalidTokenError(DomainError):
    http_status = 401
    code = "invalid_token"


class ResetTokenError(DomainError):
    # 密码重置链接过期 / 无效（type 不符 / 篡改 / 用户不存在），统一 400 由前端提示引导重申请。
    http_status = 400
    code = "reset_token_invalid"


class IncompleteRequirementError(DomainError):
    code = "incomplete_requirement"
