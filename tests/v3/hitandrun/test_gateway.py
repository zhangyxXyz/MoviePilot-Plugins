from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.plugins.hitandrun.gateway import Gateway


@pytest.mark.parametrize(
    ("service_type", "client_attr", "list_method"),
    [("qbittorrent", "qbc", "torrents_info"), ("transmission", "trc", "get_torrents")],
)
def test_snapshot_retries_with_current_downloader_connection(monkeypatch, service_type, client_attr, list_method):
    monkeypatch.setattr(Gateway, "read_sites", staticmethod(list))
    gateway = Gateway([])
    instance = SimpleNamespace(is_inactive=lambda: False, **{client_attr: None})
    gateway.helper = Mock()
    gateway.helper.get_service.return_value = SimpleNamespace(type=service_type, instance=instance)

    with pytest.raises(RuntimeError, match="尚未建立连接"):
        gateway.snapshot("test")

    offline_client = Mock()
    getattr(offline_client, list_method).return_value = None
    setattr(instance, client_attr, offline_client)
    with pytest.raises(RuntimeError, match="未返回任务列表"):
        gateway.snapshot("test")

    recovered_client = Mock()
    getattr(recovered_client, list_method).return_value = []
    recovered_instance = SimpleNamespace(is_inactive=lambda: False, **{client_attr: recovered_client})
    gateway.helper.get_service.return_value = SimpleNamespace(type=service_type, instance=recovered_instance)
    assert gateway.snapshot("test") == []
    getattr(offline_client, list_method).assert_called_once()
    getattr(recovered_client, list_method).assert_called_once()
