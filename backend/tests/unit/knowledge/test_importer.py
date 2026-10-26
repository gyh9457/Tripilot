import pytest


def test_import_rejects_unreviewed_and_wrong_city_scope():
    from src.infrastructure.knowledge.importer import prepare_source
    with pytest.raises(ValueError):
        prepare_source({'reviewed': False})
    with pytest.raises(ValueError):
        prepare_source({'reviewed': True, 'place_id': 'gulangyu'})


def test_content_hash_changes_and_conditions_stay_in_one_unit():
    from src.infrastructure.knowledge.importer import prepare_source
    source = {'reviewed': True, 'place_id': 'xiamen_museum_main', 'source_id': 'museum',
                  'text': '周一闭馆。\n\n节假日另行公告。', 'facts': {'closed_weekdays': [0]}}
    first = prepare_source(source)
    assert len(first['chunks']) == 1
    assert '节假日' in first['chunks'][0][1]
    assert prepare_source({**source, 'text': 'changed'})['content_hash'] != first['content_hash']


def test_source_requires_audited_url_and_publisher_pair():
    from src.infrastructure.knowledge.importer import verify_provenance
    with pytest.raises(ValueError, match='provenance'):
        verify_provenance({'url': 'https://tourist.example/rules', 'publisher': '官方',
                           'place_id': 'xiamen_museum_main'})
    with pytest.raises(ValueError, match='provenance'):
        verify_provenance({'url': 'https://www.xmmuseum.com/', 'publisher': '伪造发布者',
                           'place_id': 'xiamen_museum_main'})


def test_scope_metadata_changes_version_but_reuses_text_identity():
    import json
    from pathlib import Path

    from src.infrastructure.knowledge.importer import prepare_source

    source = json.loads((Path(__file__).resolve().parents[3] / 'knowledge' / 'xiamen' /
                         'sources' / 'shuzhuang-guide.json').read_text())
    legacy = {**source, 'facts': {key: value for key, value in source['facts'].items()
                                if key != 'citation_scopes'}}
    current, old = prepare_source(source), prepare_source(legacy)
    assert current['content_hash'] != old['content_hash']
    assert current['text_hash'] == old['text_hash']


def test_import_rejects_unregistered_cross_place_scope_metadata():
    from src.infrastructure.knowledge.importer import prepare_source

    source = {'reviewed': True, 'place_id': 'shuzhuang_garden', 'source_id': 'forged',
              'text': '任意新景点在菽庄花园附近。', 'facts': {'citation_scopes': [
                  {'target_name': '任意新景点', 'purpose': 'geographic_relation'}]}}
    with pytest.raises(ValueError, match='scope'):
        prepare_source(source)
