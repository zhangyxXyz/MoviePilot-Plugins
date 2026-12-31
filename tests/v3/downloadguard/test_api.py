"""下载保护仅参与下载前检查和洗版核对，不对外提供修改订阅分数的接口。"""
from app.plugins.downloadguard import DownloadGuard


def test_download_guard_exposes_no_write_endpoints():
    plugin = DownloadGuard()
    plugin.enabled = True
    plugin.block = True
    plugin.quality = True
    assert plugin.get_api() == []
