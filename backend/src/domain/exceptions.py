class DomainError(Exception):
    http_status = 400
    code = "domain_error"


class InvalidDateRangeError(DomainError):
    http_status = 422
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


class RegistrationClosedError(DomainError):
    http_status = 403
    code = "registration_closed"


class RateLimitUnavailableError(DomainError):
    code = "rate_limit_unavailable"
    http_status = 503


class RateLimitExceededError(DomainError):
    code = "rate_limit_exceeded"
    http_status = 429

    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


class RequirementLimitError(DomainError):
    code = "requirement_limit_exceeded"
    http_status = 422


class ModelAdmissionError(DomainError):
    """A refusal must escape parser retries and planner fallbacks unchanged."""


class ModelActorRequiredError(ModelAdmissionError):
    code = "model_actor_required"
    http_status = 401


class ModelAccountInactiveError(ModelAdmissionError):
    code = "model_account_inactive"
    http_status = 403


class ModelUnavailableError(ModelAdmissionError):
    code = "model_unavailable"
    http_status = 503


class ModelQuotaUnavailableError(ModelAdmissionError):
    code = "model_quota_unavailable"
    http_status = 503


class ModelQuotaExceededError(ModelAdmissionError):
    code = "model_quota_exceeded"
    http_status = 429

    def __init__(self, reset_at, retry_after: int):
        super().__init__(f"今日模型调用额度已用尽，请于 {reset_at.isoformat()} 后重试。")
        self.reset_at = reset_at
        self.retry_after = retry_after


class PlanningAdmissionError(ModelAdmissionError):
    """Safe, durable concurrency refusal, also bypassing model fallbacks."""

    def __init__(self, code: str, message: str | None = None, *, operation_id=None,
                 run_id=None, http_status: int | None = None, retry_after: int | None = None):
        self.code = code
        self.http_status = http_status or {
            "user_concurrency_exceeded": 429,
            "operation_in_progress": 409,
            "operation_cancelled": 409,
            "idempotency_conflict": 409,
            "generation_in_progress": 409,
            "operation_not_found": 404,
            "stale_itinerary_version": 409,
        }.get(code, 503)
        self.retry_after = retry_after if retry_after is not None else (
            5 if code in {"system_capacity_exceeded", "external_capacity_unavailable"} else None
        )
        self.operation_id = operation_id
        self.run_id = run_id
        super().__init__(message or {
            "user_concurrency_exceeded": "已有操作处理中，请等待完成。",
            "system_capacity_exceeded": "服务当前繁忙，请稍后手动重试。",
            "external_capacity_unavailable": "外部服务当前繁忙，请稍后手动重试。",
            "operation_in_progress": "原操作正在处理，请查看操作状态。",
            "idempotency_conflict": "操作标识与原请求不一致。",
            "generation_in_progress": "当前会话已有操作处理中。",
            "operation_not_found": "操作不存在。",
            "operation_cancelled": "操作已取消。",
            "queue_unavailable": "任务派发失败，请手动重试。",
            "operation_timeout": "操作超时，请手动重试。",
            "operation_interrupted": "操作已中断，请手动重试。",
            "stale_itinerary_version": "行程已更新，请基于当前方案重新提出修改。",
        }.get(code, "暂时无法确认操作结果，请查看原操作状态。"))
