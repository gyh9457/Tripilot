from uuid import uuid4


def test_payload_fingerprint_is_key_order_stable_but_binds_content():
    from src.application.operation_identity import fingerprint
    assert fingerprint({"text": "hello", "nested": {"a": 1, "b": 2}}) == fingerprint({"nested": {"b": 2, "a": 1}, "text": "hello"})
    assert fingerprint({"text": "hello"}) != fingerprint({"text": "changed"})


def test_capacity_configuration_rejects_invalid_relationships():
    from pydantic import ValidationError
    import pytest
    from src.infrastructure.config import Settings
    for values in [{"planning_user_limit": 4}, {"planning_execution_limit": 5}]:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **values)


def test_capacity_errors_preserve_own_identifiers_and_retry_semantics():
    from src.domain.exceptions import PlanningAdmissionError
    operation_id = uuid4()
    user_error = PlanningAdmissionError("user_concurrency_exceeded", operation_id=operation_id)
    assert user_error.http_status == 429
    assert user_error.retry_after is None
    assert user_error.operation_id == operation_id
    system_error = PlanningAdmissionError("system_capacity_exceeded")
    assert system_error.http_status == 503
    assert system_error.retry_after == 5
