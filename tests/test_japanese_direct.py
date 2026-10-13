import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from grepzztranslate.japanese_direct import JapaneseDirectService
from grepzztranslate.translation import TranslationService


def test_direct_route_needs_no_english_bridge(tmp_path):
    service = TranslationService(tmp_path)
    service.japanese_direct.available = lambda: True
    service.japanese_direct.translate = lambda text: '不要贬低自己。'
    service._translate_pair = lambda *args: pytest.fail('Direct Japanese must not use the English bridge')
    assert service.available('Japanese')
    assert not service.available('English')
    assert service.translate('自分をけなさない', 'Japanese') == '不要贬低自己。'


def test_missing_direct_files(tmp_path):
    service = JapaneseDirectService(tmp_path)
    assert not service.available()
    with pytest.raises(RuntimeError, match='不完整'):
        service.translate('日本語')


@pytest.mark.parametrize('error_type', [Exception, ValueError, TimeoutError])
def test_generation_failure_is_not_partial_or_private(tmp_path, monkeypatch, error_type):
    service = JapaneseDirectService(tmp_path)
    monkeypatch.setattr(service, 'available', lambda: True)
    def broken(text):
        raise error_type('PRIVATE QUERY')
    monkeypatch.setattr(service, '_generate', broken)
    with pytest.raises(RuntimeError) as error:
        service.translate('PRIVATE QUERY')
    assert 'PRIVATE' not in str(error.value) and error.value.__suppress_context__
    with pytest.raises(ValueError, match='1200'):
        service.translate('字' * 1201)


def fake_engine(end_token, token_count=2):
    cfg = dict(dec_layers=1, conv_kernel=2, conv_dim=1, n_ssm_heads=1, d_state=1, ssm_head_dim=1,
               eos_token_id=2, bos_token_id=1)
    tok = SimpleNamespace(encode=lambda *a, **kw: SimpleNamespace(ids=[5] * token_count), decode=lambda *a, **kw: '部分译文')
    encoder = SimpleNamespace(run=lambda *a: [np.zeros((1, 1, 1), dtype=np.float32)])
    cross = SimpleNamespace(run=lambda *a: [np.zeros(1), np.zeros(1)])
    logits = np.zeros((1, 1, 4)); logits[0, 0, end_token] = 1
    decoder = SimpleNamespace(run=lambda *a: [logits, np.zeros(1), np.zeros(1)])
    return cfg, tok, [encoder, cross, decoder]


def test_no_silent_truncation(tmp_path, monkeypatch):
    service = JapaneseDirectService(tmp_path)
    monkeypatch.setattr(service, '_load', lambda: fake_engine(3))
    with pytest.raises(ValueError, match='未显示截断'):
        service._generate('日本語')
    monkeypatch.setattr(service, '_load', lambda: fake_engine(2, 1024))
    with pytest.raises(ValueError, match='未截断原文'):
        service._generate('日本語')


def test_generation_deadline(tmp_path, monkeypatch):
    service = JapaneseDirectService(tmp_path)
    monkeypatch.setattr(service, '_load', lambda: fake_engine(3))
    times = iter([0, 41])
    monkeypatch.setattr('grepzztranslate.japanese_direct.time.monotonic', lambda: next(times))
    with pytest.raises(TimeoutError, match='超时'):
        service._generate('日本語')


@pytest.mark.parametrize('text, expected', [
    ('自分をけなさないでください。', ('不要', '贬低', '自己')),
    ('彼が来ないとは限らない。', ('未必', '来')),
    ('この本は難しい。しかし、読む価値がないわけではない。', ('不是没有', '价值')),
    ('現実から目をそむけずに、世の中と関わっていく。', ('不逃避现实',)),
])
def test_direct_model_preserves_negation_and_readings(text, expected):
    from grepzztranslate.lookup import LookupService
    from grepzztranslate.paths import PathManager
    from grepzztranslate.resources import ResourceManager
    root = Path(__file__).resolve().parents[1]
    service = LookupService(ResourceManager(PathManager(root)))
    if not service.translation.japanese_direct.available():
        pytest.skip('Install the direct model for integration tests')
    result = service.lookup(text)
    assert result.translated and all(word in result.meaning for word in expected)
    assert result.normalized_text == text and result.reading and result.tokens
    assert '日→中' in result.source and 'NanoSakura' in result.source
