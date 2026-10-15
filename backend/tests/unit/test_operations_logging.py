"""Real process output must include safe planning transitions with OTLP disabled."""
import subprocess
import sys


def test_planning_logs_visible_once_without_enabling_third_party_info():
    result = subprocess.run([sys.executable, '-c', '''
import logging
from types import SimpleNamespace
from src.infrastructure.observability.diagnostics import configure_diagnostics
config = SimpleNamespace(jwt_secret='synthetic-hidden-key')
configure_diagnostics(config)
configure_diagnostics(config)
logging.getLogger('src.infrastructure.persistence.planning_operations').info(
    'planning.transition operation_id=op-check run_id=run-check state=succeeded synthetic-hidden-key')
logging.getLogger('src.infrastructure.jobs.maintenance').info('planning.owner owner_instance=owner-check')
logging.getLogger('third.party').info('unexpected-third-party-info')
'''], text=True, capture_output=True, timeout=15, check=True)
    output = result.stdout + result.stderr
    assert output.count('planning.transition') == 1
    assert 'operation_id=op-check run_id=run-check state=succeeded' in output
    assert 'owner_instance=owner-check' in output
    assert 'synthetic-hidden-key' not in output
    assert 'unexpected-third-party-info' not in output
