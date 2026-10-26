"""Single-host evaluation artifacts. Reports are immutable; reviews use a process lock."""
import fcntl
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _rows(report: dict) -> list:
    return report.get('cases', report.get('results', []))


class FileKnowledgeEvaluationRepository:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, run_id: str) -> Path:
        return self.root / f'{UUID(str(run_id))}.json'

    def _write(self, path: Path, value: dict | list) -> None:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.root,
                                prefix='.eval-', delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump(value, stream, ensure_ascii=False, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)

    def publish(self, report: dict) -> dict:
        self.root.mkdir(parents=True, exist_ok=True)
        record = {'id': str(uuid4()), 'created_at': _now(), 'report': report}
        self._write(self._path(record['id']), record)
        return self.get_run(record['id'])

    def list_runs(self) -> list[dict]:
        if not self.root.exists():
            return []
        runs = []
        for path in self.root.glob('*.json'):
            try:
                run_id = str(UUID(path.stem))
            except ValueError:
                continue
            record = self.get_run(run_id)
            report = record['report']
            runs.append({
                'id': record['id'], 'created_at': record['created_at'],
                'mode': report.get('mode'), 'split': report.get('split'),
                'case_count': len(_rows(report)), 'summary': report.get('summary', {}),
            })
        return sorted(runs, key=lambda item: item['created_at'], reverse=True)

    def get_run(self, run_id: str) -> dict:
        path = self._path(run_id)
        record = json.loads(path.read_text(encoding='utf-8'))
        review_path = path.with_suffix('.reviews')
        record['reviews'] = (json.loads(review_path.read_text(encoding='utf-8'))
                             if review_path.exists() else [])
        return record

    def save_review(self, run_id: str, row_index: int, reviewer_id: str,
                    judgments: dict, notes: str) -> dict:
        path = self._path(run_id)
        record = self.get_run(run_id)
        if row_index < 0 or row_index >= len(_rows(record['report'])):
            raise IndexError('Evaluation row does not exist')
        review = {'row_index': row_index, 'reviewer_id': str(UUID(str(reviewer_id))),
                  'reviewed_at': _now(), 'judgments': judgments, 'notes': notes}
        with path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                reviews = self.get_run(run_id)['reviews']
                reviews = [item for item in reviews if item['row_index'] != row_index]
                reviews.append(review)
                self._write(path.with_suffix('.reviews'), reviews)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
        return review
