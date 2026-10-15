import io
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from pydantic import BaseModel, Field

from src.infrastructure.observability.diagnostics import (
    RedactingSpanExporter,
    configure_diagnostics,
)
from src.presentation.error_handlers import register_exception_handlers


def test_future_handler_formatted_exception_and_console_reset():
    configure_diagnostics()
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    logger = logging.getLogger('diagnostic-test')
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        try:
            raise ValueError('password=plain-secret Authorization: Bearer abc-secret https://user:pass@example.com/?token=url-secret')
        except ValueError:
            logger.exception('request_id=req-123 Cookie: access=cookie-secret')
        from src.infrastructure.email.console_email import ConsoleEmailSender
        email_logger = logging.getLogger('src.infrastructure.email.console_email')
        email_logger.addHandler(handler)
        email_logger.setLevel(logging.INFO)
        ConsoleEmailSender().send_reset_link('private@example.com', 'https://example.com/?token=reset-secret')
        email_logger.removeHandler(handler)
    finally:
        logger.removeHandler(handler)
    result = output.getvalue()
    for secret in ('plain-secret', 'abc-secret', 'cookie-secret', 'url-secret', 'reset-secret', 'private@example.com', 'user:pass'):
        assert secret not in result
    assert 'req-123' in result


def test_validation_password_error_keeps_business_input():
    class Payload(BaseModel):
        password: str = Field(min_length=20)
        destination: str = Field(min_length=20)
    app = FastAPI()
    register_exception_handlers(app)
    @app.post('/')
    def route(payload: Payload):
        return payload
    response = TestClient(app).post('/', json={'password': 'plain-secret', 'destination': 'Paris'})
    assert response.status_code == 422
    assert 'plain-secret' not in response.text
    assert 'Paris' in response.text


def test_exported_spans_are_sanitized():
    class Capture(SpanExporter):
        def __init__(self):
            self.spans = []
        def export(self, spans):
            self.spans.extend(spans)
            return SpanExportResult.SUCCESS
    capture = Capture()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(RedactingSpanExporter(capture)))
    with provider.get_tracer(__name__).start_as_current_span('request') as span:
        span.set_attribute('http.url', 'https://user:pass@example.com/?key=url-secret')
        span.set_attribute('request.id', 'req-123')
        span.set_attribute('gen_ai.usage.input_tokens', 12)
        span.record_exception(ValueError('password=plain-secret'))
    exported = capture.spans[0]
    assert 'url-secret' not in str(exported.attributes)
    assert 'user:pass' not in str(exported.attributes)
    assert 'plain-secret' not in str(exported.events)
    assert exported.attributes['request.id'] == 'req-123'
    assert exported.attributes['gen_ai.usage.input_tokens'] == 12


def test_dynamic_keys_and_structured_logging():
    from types import SimpleNamespace
    config = SimpleNamespace(llm_api_key='initial-custom-key', jwt_secret='custom-jwt-key')
    configure_diagnostics(config)
    config.llm_api_key = 'changed-custom-key'
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    logger = logging.getLogger('structured-test')
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        logger.info('run_id=run-123 %s', {'password': 'structured-secret', 'detail': 'changed-custom-key custom-jwt-key'})
    finally:
        logger.removeHandler(handler)
    result = output.getvalue()
    assert 'structured-secret' not in result
    assert 'changed-custom-key' not in result
    assert 'custom-jwt-key' not in result
    assert 'run-123' in result


def test_sqlalchemy_exception_formatted_output_hides_positional_parameters():
    from sqlalchemy.exc import IntegrityError
    configure_diagnostics()
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    logger = logging.getLogger('sql-test')
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        try:
            raise IntegrityError('INSERT INTO users VALUES (?)', ('positional-password',), ValueError('positional-password'))
        except IntegrityError:
            logger.exception('request_id=req-sql')
    finally:
        logger.removeHandler(handler)
    assert 'positional-password' not in output.getvalue()
    assert 'IntegrityError' in output.getvalue()
    assert 'req-sql' in output.getvalue()


async def test_provider_secrets_are_not_persisted_as_failure_messages():
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from tests.unit.application.test_trip_use_cases import (
        FakeConversationRepository,
        FakePlanner,
        FakeTripRepository,
        _seed_conversation,
        make_dest,
        make_prefs,
        make_range,
        make_uc,
    )
    repo = FakeTripRepository()
    conversations = FakeConversationRepository()
    planner = FakePlanner()
    planner.generate = AsyncMock(side_effect=RuntimeError('provider password=plain-secret api_key=sk-secret token=raw-token'))
    use_case = make_uc(repo, planner, conv_repo=conversations)
    user_id = uuid4()
    conversation_id = await _seed_conversation(conversations, user_id)
    trip, _ = await use_case.create_trip(user_id, make_dest(), make_range(), make_prefs(), conversation_id=conversation_id)
    await use_case.complete_generation(trip.id, user_id)
    assert len(conversations.messages) == 1
    assert conversations.messages[0].content == '生成暂时失败，请稍后重试。'


def test_auth_wrong_root_arrays_do_not_echo_nested_credentials():
    from unittest.mock import Mock

    from src.presentation.app import create_app
    from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter

    app = create_app()
    auth = Mock()
    app.dependency_overrides[get_auth_use_cases] = lambda: auth
    app.dependency_overrides[get_rate_limiter] = lambda: Mock()
    body = [{'password': 'array-password-secret', 'token': 'array-token-secret',
             'destination': 'Paris', 'nested': [{'password': 'nested-password-secret',
                                                'token': 'nested-token-secret',
                                                'note': 'password=ordinary-business-text'}]}]
    for path in ('login', 'reset-password'):
        response = TestClient(app).post(f'/api/v1/auth/{path}', json=body,
                                       headers={'Origin': 'http://localhost:3000'})
        assert response.status_code == 422
        detail = response.json()['detail']
        assert detail[0]['loc'] == ['body']
        assert detail[0]['type'] == 'model_attributes_type'
        for secret in ('array-password-secret', 'array-token-secret',
                       'nested-password-secret', 'nested-token-secret'):
            assert secret not in response.text
        assert detail[0]['input'][0]['destination'] == 'Paris'
        assert detail[0]['input'][0]['nested'][0]['note'] == 'password=ordinary-business-text'
    auth.assert_not_called()


def test_arq_start_log_redacts_job_arguments_and_preserves_run_id():
    import io
    import logging
    from src.infrastructure.observability.diagnostics import ArqJobArgumentFilter
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(ArqJobArgumentFilter())
    record = logging.LogRecord("arq.worker", logging.INFO, "worker.py", 589,
        "%6.2fs → %s(%s)%s", (0.5, "run-id:generate_itinerary", "trip-id, user-secret-id, PlanningContext(private itinerary)", ""), None)
    handler.handle(record)
    rendered = stream.getvalue()
    assert "run-id:generate_itinerary" in rendered
    assert "user-secret-id" not in rendered
    assert "private itinerary" not in rendered
