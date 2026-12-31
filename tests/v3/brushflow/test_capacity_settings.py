"""容量策略、保护时长和站点覆盖在 API 中的输入边界。"""

import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

spec = importlib.util.spec_from_file_location(
    "brushflow_settings_models", Path(__file__).resolve().parents[3] / "plugins.v3/brushflow/models.py"
)
models = importlib.util.module_from_spec(spec)
spec.loader.exec_module(models)
Settings = models.BrushFlowSettingsPayload
Task = models.BrushTaskPayload
SITE = dict(name="测试", site_id=1, downloader="Flow")
ACTIVE = dict(
    global_proxy_delete=True, global_delete_size_range="450-550", global_cleanup_mode="reclaim",
    global_disksize=600, global_cleanup_roots=["/media/Flow"], global_on_demand_cleanup=True,
)


@pytest.mark.parametrize("value, expected", [(None, None), ("", None), ("0", 0), (0, 0), (168, 168), (1.5, 1.5)])
def test_preserve_explicit_zero_and_inherited_blanks(value, expected):
    assert Task(**SITE, min_seed_hours=value).model_dump()["min_seed_hours"] == expected
    assert Settings(global_min_seed_hours=value).model_dump()["global_min_seed_hours"] == expected


@pytest.mark.parametrize("value", [True, False, -1, " ", float("nan"), float("inf")])
def test_not_a_seed_duration(value):
    with pytest.raises(ValidationError):
        Task(**SITE, min_seed_hours=value)
    with pytest.raises(ValidationError):
        Settings(global_min_seed_hours=value)


def test_reclaim_settings_defaults_and_roundtrip():
    settings = Settings()
    assert settings.global_min_seed_hours is None
    assert settings.global_queued_retention_hours == 168
    assert settings.global_stale_demand_hours == 0
    assert not settings.global_on_demand_cleanup
    enabled = Settings(**ACTIVE, global_min_seed_hours=0, global_queued_retention_hours=0, global_stale_demand_hours=48)
    assert Settings.model_validate(enabled.model_dump()) == enabled


@pytest.mark.parametrize("override", [
    dict(global_proxy_delete=False), dict(global_cleanup_mode="retire"), dict(global_cleanup_mode="preview"),
    dict(global_on_demand_cleanup="true"), dict(global_on_demand_cleanup=1),
    dict(global_disksize=0), dict(global_disksize=None), dict(global_disksize=float("inf")),
])
def test_on_demand_requires_explicit_enabled_reclaim_and_cap(override):
    with pytest.raises(ValidationError):
        Settings(**{**ACTIVE, **override})


@pytest.mark.parametrize("key", ["global_queued_retention_hours", "global_stale_demand_hours"])
def test_integer_guardrails(key):
    for invalid in [True, False, "0", None, "", 0.5, -1, 87601]:
        with pytest.raises(ValidationError):
            Settings(**{key: invalid})
    for valid in (0, 48, 87600):
        assert getattr(Settings(**{key: valid}), key) == valid
    if key == "global_stale_demand_hours":
        for invalid in (1, 24, 47):
            with pytest.raises(ValidationError):
                Settings(**{key: invalid})


def test_small_upload_opt_in_roundtrip():
    assert Settings().global_low_yield_reclaim is False
    with pytest.raises(ValidationError):
        Settings(global_low_yield_reclaim='false')
    active = Settings(**ACTIVE, global_low_yield_reclaim=True, global_low_yield_mib=1, global_inactive_hours=24)
    assert Settings.model_validate(active.model_dump()).global_low_yield_reclaim is True
