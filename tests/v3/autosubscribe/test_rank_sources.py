"""离线验证豆瓣榜单切换、缓存和来源隔离，不创建任何订阅。"""
import hashlib
import importlib
import json
import sys
import time
import types
from pathlib import Path
from unittest.mock import Mock

import pytest
from requests import Response, Timeout


PACKAGE = Path(__file__).resolve().parents[3] / 'plugins.v3/autosubscribe'
pkg = types.ModuleType('auto_rank_candidate')
pkg.__path__ = [str(PACKAGE)]
sys.modules[pkg.__name__] = pkg
gateway = importlib.import_module('auto_rank_candidate.gateway')

WEEKLY = 'https://m.douban.com/rexxar/api/v2/subject_collection/movie_weekly_best/items'
RSS = 'https://rsshub.rssforever.com/douban/movie/weekly'
CUSTOM = 'https://feed.example.org/my-list.xml?token=private-test-value'
WEEKLY_TASK = {'ranks': ['movie-weekly'], 'rss_urls': []}
XML = """<rss><channel>
    <link>https://m.douban.com/subject_collection/movie_weekly_best</link>
    <item><title>备用电影</title><link>https://movie.douban.com/subject/456/</link>
    <description>豆瓣评分：8.1</description></item>
</channel></rss>"""


def response(data, status=200):
    result = Response()
    result.status_code = status
    result.encoding = 'utf-8'
    result._content = (data if isinstance(data, str) else json.dumps(data)).encode()
    return result


def collection(items, rank='movie_weekly_best'):
    return {'subject_collection': {'id': rank}, 'subject_collection_items': items}


def movie(mid='123'):
    return {'id': mid, 'title': '榜单电影', 'type': 'movie', 'rating': {'value': 8.4}}


def legacy_cache(url, age, xml=XML):
    # 已安装版本按完整 RSS 地址分桶，升级后仍要能读取旧数据。
    key = 'rss_' + hashlib.sha256(url.encode()).hexdigest()[:16]
    return {key: {'time': time.time() - age, 'xml': xml}}


@pytest.fixture
def feed(monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, 'time', lambda: now)
    client = object.__new__(gateway.Gateway)
    client.stopped = lambda: False
    client.resolve_douban = lambda item: item
    cache = {}
    client.load = cache.get
    client.save = Mock(side_effect=cache.__setitem__)
    get = Mock()
    monkeypatch.setattr(gateway.RequestUtils, 'get_res', get)
    return client, cache, get


def urls(get):
    return [(call.args[0] if call.args else call.kwargs['url']).split('?')[0]
            for call in get.call_args_list]


def test_weekly_preserves_order_and_reuses_valid_response(feed):
    client, _, get = feed
    get.return_value = response(collection([movie('123'), movie('100')]))
    items = list(client.douban(WEEKLY_TASK))
    assert [item['douban_id'] for item in items] == ['123', '100']
    assert items[0]['douban_rating'] == 8.4
    assert list(client.douban(WEEKLY_TASK)) == items
    assert urls(get) == [WEEKLY]


@pytest.mark.parametrize('failure', [
    None, Timeout('network timeout'), response('busy', 503),
    response('<html>请登录</html>'), response({}), response(collection([])),
    response(collection([movie()], 'movie_top250')),
    response({'subject_collection_items': [movie()]}),
    response(collection([{'type': 'movie', 'title': '没有 ID'}])),
    response(collection([{**movie(), 'type': 'tv'}])),
], ids=['no-response', 'timeout', 'server-error', 'login-page', 'missing-fields',
        'empty-list', 'wrong-rank', 'unknown-rank', 'missing-id', 'wrong-media-type'])
def test_invalid_weekly_result_uses_matching_rss(feed, failure):
    client, _, get = feed
    get.side_effect = [failure, response(XML)]
    items = list(client.douban(WEEKLY_TASK))
    assert [item['douban_id'] for item in items] == ['456']
    assert urls(get) == [WEEKLY, RSS]
    client.save.assert_called_once()


@pytest.mark.parametrize('bad_xml', [
    '<rss>', '<rss><channel/></rss>', '<!DOCTYPE rss>' + XML,
])
def test_daily_schedule_drift_can_use_previous_weekly_cache(feed, bad_xml):
    client, cache, get = feed
    cache.update(legacy_cache(RSS, 24 * 3600 + 8))
    get.side_effect = [None, response(bad_xml)]
    assert [item['douban_id'] for item in client.douban(WEEKLY_TASK)] == ['456']
    assert urls(get) == [WEEKLY, RSS]
    client.save.assert_not_called()


def test_weekly_ignores_rss_explicitly_pointing_to_another_collection(feed):
    client, cache, get = feed
    cache.update(legacy_cache(RSS, 7200))
    other = XML.replace('movie_weekly_best', 'movie_top250').replace('/456/', '/999/')
    get.side_effect = [None, response(other)]
    assert [item['douban_id'] for item in client.douban(WEEKLY_TASK)] == ['456']
    client.save.assert_not_called()


@pytest.mark.parametrize('link', [
    'https://notdouban.com/subject/123/',
    'https://movie.douban.com.example.org/subject/123/',
    'https://example.org/douban.com/subject/123/',
    'https://example.org/?redirect=https://movie.douban.com/subject/123/',
])
def test_rss_only_accepts_douban_subject_links(link):
    external = f'<item><title>站外链接</title><link>{link}</link></item>'
    items = gateway.parse_rss(XML.replace('</channel>', external + '</channel>'))
    assert [item['douban_id'] for item in items] == ['456']


def test_invalid_fresh_cache_cannot_mask_recovery(feed):
    client, cache, get = feed
    cache.update(legacy_cache(RSS, 10, xml='<html/>'))
    get.return_value = response(collection([movie()]))
    assert [item['douban_id'] for item in client.douban(WEEKLY_TASK)] == ['123']
    assert urls(get) == [WEEKLY]


@pytest.mark.parametrize('age,requests_made', [(3599, []), (3601, [WEEKLY, RSS]),
                                                (48 * 3600 - 1, [WEEKLY, RSS])])
def test_cache_lifetime_is_not_extended_by_failure(feed, age, requests_made):
    client, cache, get = feed
    cache.update(legacy_cache(RSS, age))
    get.return_value = None
    assert [item['douban_id'] for item in client.douban(WEEKLY_TASK)] == ['456']
    assert urls(get) == requests_made
    client.save.assert_not_called()


@pytest.mark.parametrize('task,url,ttl', [
    (WEEKLY_TASK, RSS, 48),
    ({'ranks': ['tv-hot'], 'rss_urls': []}, RSS + '/tv_hot', 24),
    ({'ranks': [], 'rss_urls': [CUSTOM]}, CUSTOM, 24),
], ids=['weekly', 'other-rank', 'custom'])
def test_expired_cache_fails_without_crossing_sources_or_exposing_url(feed, task, url, ttl):
    client, cache, get = feed
    cache.update(legacy_cache(url, ttl * 3600 + 1))
    get.side_effect = Timeout('request failed ' + CUSTOM)
    with pytest.raises(ValueError) as exc:
        list(client.douban(task))
    assert 'private-test-value' not in str(exc.value)
    assert 'https://' not in str(exc.value)
    assert urls(get) == ([WEEKLY, RSS] if task == WEEKLY_TASK else [url.split('?')[0]])
    client.save.assert_not_called()


def test_custom_feed_is_not_replaced_by_weekly_cache(feed):
    client, cache, get = feed
    cache.update(legacy_cache(RSS, 10))
    get.return_value = response(XML.replace('/456/', '/999/'))
    rows = list(client.douban({'ranks': [], 'rss_urls': [CUSTOM]}))
    assert [item['douban_id'] for item in rows] == ['999']
    assert urls(get) == [CUSTOM.split('?')[0]]


def test_stopped_task_does_not_contact_any_source(feed):
    client, _, get = feed
    client.stopped = lambda: True
    assert list(client.douban(WEEKLY_TASK)) == []
    get.assert_not_called()
