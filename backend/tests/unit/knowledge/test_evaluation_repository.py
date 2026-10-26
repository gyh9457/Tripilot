from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from src.infrastructure.evaluations.repository import FileKnowledgeEvaluationRepository


def test_publish_is_immutable_and_reviews_preserve_other_rows(tmp_path):
    repo = FileKnowledgeEvaluationRepository(tmp_path)
    report = {'mode': 'contract', 'cases': [{'case_id': str(i)} for i in range(10)]}
    record = repo.publish(report)
    assert repo.list_runs()[0]['case_count'] == 10
    report['mode'] = 'modified'
    assert repo.get_run(record['id'])['report']['mode'] == 'contract'
    def review(i):
        return repo.save_review(record['id'], i, str(uuid4()), {'rules_satisfied': True}, '')
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(review, range(10)))
    assert len(repo.get_run(record['id'])['reviews']) == 10
    with pytest.raises(IndexError):
        review(10)
    with pytest.raises(ValueError):
        repo.get_run('../escape')
    with pytest.raises(FileNotFoundError):
        repo.get_run(str(uuid4()))


def test_last_reviewer_replaces_one_row_only(tmp_path):
    repo = FileKnowledgeEvaluationRepository(tmp_path)
    run = repo.publish({'cases': [{}]})
    repo.save_review(run['id'], 0, str(uuid4()), {'rules_satisfied': True}, 'first')
    reviewer = str(uuid4())
    repo.save_review(run['id'], 0, reviewer, {'rules_satisfied': False}, 'latest')
    reviews = repo.get_run(run['id'])['reviews']
    assert len(reviews) == 1
    assert reviews[0]['reviewer_id'] == reviewer
    assert reviews[0]['judgments']['rules_satisfied'] is False
