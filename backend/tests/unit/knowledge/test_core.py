from datetime import date

import pytest


def test_aliases_do_not_conflate_island_or_branch():
    from src.infrastructure.knowledge.retrieval import resolve_places
    assert resolve_places('厦门', ['厦门园林植物园']) == ['xiamen_botanical_garden']
    assert resolve_places('厦门', ['鼓浪屿', '华侨博物院']) == []
    assert resolve_places('北京', ['菽庄花园']) == []


def test_chinese_tokens_and_rrf_have_stable_ties():
    from src.infrastructure.knowledge.retrieval import reciprocal_rank_fusion, tokenize
    assert '轮椅' in tokenize('轮椅入口')
    assert reciprocal_rank_fusion(['a', 'b'], ['b', 'a']) == ['a', 'b']


def test_dates_do_not_publish_expired_or_future_rules_without_visit_date():
    from src.infrastructure.knowledge.retrieval import applicable
    assert not applicable(date(2020, 1, 1), date(2020, 2, 1), None)
    assert not applicable(date(2099, 1, 1), None, None)
    assert applicable(date(2020, 1, 1), date(2020, 2, 1), date(2020, 1, 15))


def test_embeddings_reject_nonfinite_wrong_dimensions_and_zero_vector():
    from src.infrastructure.knowledge.embedding import validate_vectors
    for vectors in ([[1]], [[float('nan'), 1]], [[0, 0]]):
        with pytest.raises(ValueError):
            validate_vectors(vectors, 1, 2)
    assert validate_vectors([[0.5, 1]], 1, 2) == [[0.5, 1.0]]


async def test_embedding_rejects_oversized_text_before_network(monkeypatch):
    from src.infrastructure.knowledge.embedding import EmbeddingClient
    client = EmbeddingClient(offline=True)
    with pytest.raises(ValueError, match='length'):
        await client.embed(['中' * 12001])


async def test_embedding_response_model_and_dimensions_are_checked(monkeypatch):
    from types import SimpleNamespace

    from src.infrastructure.config import settings
    from src.infrastructure.knowledge import embedding

    monkeypatch.setattr(settings, 'embedding_api_key', 'fake')
    monkeypatch.setattr(settings, 'embedding_base_url', 'http://127.0.0.1:9')
    monkeypatch.setattr(settings, 'embedding_dimensions', 2)

    async def response(**kwargs):
        from litellm.utils import get_optional_params_embeddings

        params = get_optional_params_embeddings(
            model=settings.embedding_model, custom_llm_provider='openai',
            dimensions=kwargs['dimensions'], allowed_openai_params=kwargs.get('allowed_openai_params'))
        assert params['dimensions'] == 2
        return SimpleNamespace(model=settings.embedding_model, usage=None,
                               data=[{'index': 0, 'embedding': [1.0, 0.0]}])
    monkeypatch.setattr(embedding, 'aembedding', response)
    assert await embedding.EmbeddingClient(offline=True).embed(['轮椅']) == [[1.0, 0.0]]

    async def wrong_model(**kwargs):
        return SimpleNamespace(model='different-model', usage=None,
                               data=[{'index': 0, 'embedding': [1.0, 0.0]}])
    monkeypatch.setattr(embedding, 'aembedding', wrong_model)
    with pytest.raises(ValueError, match='model mismatch'):
        await embedding.EmbeddingClient(offline=True).embed(['轮椅'])


async def test_generation_reuses_query_vector_across_visit_dates():
    from src.infrastructure.knowledge.retrieval import PgKnowledgeRetriever

    class CountedEmbedding:
        calls = 0

        async def embed(self, texts):
            self.calls += 1
            return [[1.0, 0.0]]

    embedder = CountedEmbedding()
    retriever = PgKnowledgeRetriever(None, embedder, dimensions=2)
    assert await retriever.query_vector('轮椅') == [1.0, 0.0]
    assert await retriever.query_vector('轮椅') == [1.0, 0.0]
    assert embedder.calls == 1


async def test_empty_scope_records_strategy_without_embedding():
    from src.infrastructure.knowledge.retrieval import PgKnowledgeRetriever
    retriever = PgKnowledgeRetriever(None, None)
    assert await retriever.retrieve('北京', ['菽庄花园'], '入口', strategy='keyword') == []
    assert retriever.last_retrieval_stats['retrieval_mode'] == 'keyword'
    assert retriever.last_retrieval_stats['embedding_requests'] == 0
    with pytest.raises(ValueError, match='strategy'):
        await retriever.retrieve('厦门', ['菽庄花园'], '入口', strategy='unknown')
