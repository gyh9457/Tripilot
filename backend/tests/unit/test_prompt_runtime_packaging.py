"""Exercise knowledge evaluation imports from the runtime COPY payload."""

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


def test_runtime_source_payload_can_import_knowledge_evaluation(tmp_path):
    backend = Path(__file__).resolve().parents[2]
    for line in (backend / 'Dockerfile').read_text().splitlines():
        if not line.startswith('COPY '):
            continue
        tokens = shlex.split(line)
        if not tokens or tokens[0] != 'COPY' or any(t.startswith('--from=') for t in tokens):
            continue
        paths = [t for t in tokens[1:] if not t.startswith('--')]
        source = paths[0]
        if source != 'src' and not source.startswith('evals/'):
            continue
        destination = paths[1]
        target = tmp_path / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        if (backend / source).is_dir():
            shutil.copytree(backend / source, target)
        else:
            shutil.copy2(backend / source, target)
    result = subprocess.run(
        [sys.executable, '-c', ('import evals.travel_knowledge.runner; '
         'from evals.prompt_tracking import new_tracking; '
         'assert len(new_tracking("contract")["definitions"]) == 5')],
        cwd=tmp_path, env={**os.environ, 'PYTHONPATH': str(tmp_path)},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
