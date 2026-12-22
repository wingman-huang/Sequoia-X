"""配置管理属性测试。"""

import os

import pytest
from hypothesis import given, settings as h_settings, HealthCheck
from hypothesis import strategies as st
from pydantic import ValidationError


# Feature: sequoia-x-v2, Property 1: 环境变量覆盖配置默认值
@given(db_path=st.text(min_size=1, max_size=100, alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"), whitelist_characters="/_.-")))
@h_settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_env_overrides_default(db_path: str, monkeypatch) -> None:
    """属性 1：任意合法 db_path 通过环境变量设置后，Settings 实例应反映该值。"""
    import sequoia_x.core.config as cfg_module
    monkeypatch.setenv("DB_PATH", db_path)
    monkeypatch.setenv("FEISHU_WEBHOOK_URL", "https://example.com/hook")
    monkeypatch.setattr(cfg_module, "_settings", None)
    from sequoia_x.core.config import Settings
    s = Settings()
    assert s.db_path == db_path


# Feature: sequoia-x-v2, Property 2: 通知配置为可选
def test_missing_notification_fields_are_optional(monkeypatch) -> None:
    """属性 2：不配置通知平台时，Settings 应允许用于同步等无通知模式。"""
    from sequoia_x.core.config import Settings

    monkeypatch.delenv("FEISHU_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("DINGTALK_WEBHOOK_URL", raising=False)
    for key in list(os.environ):
        if key.upper().startswith(("STRATEGY_WEBHOOK_", "DINGTALK_WEBHOOK_")):
            monkeypatch.delenv(key, raising=False)

    settings = Settings(_env_file=None)

    assert settings.feishu_webhook_url == ""
    assert settings.dingtalk_webhook_url == ""


def test_dingtalk_strategy_webhook_without_default_is_valid(monkeypatch) -> None:
    from sequoia_x.core.config import Settings

    monkeypatch.setenv(
        "DINGTALK_WEBHOOK_TURTLE",
        "https://example.invalid/dingtalk-turtle",
    )

    settings = Settings(_env_file=None)

    assert settings.dingtalk_strategy_webhooks["turtle"] == (
        "https://example.invalid/dingtalk-turtle"
    )


def test_provider_config_selects_separate_databases(tmp_path, monkeypatch) -> None:
    from sequoia_x.core.config import Settings

    env_file = tmp_path / ".env"
    for key in ("DB_PATH", "DATA_PROVIDER", "DATA_PROVIDER_FALLBACKS"):
        monkeypatch.delenv(key, raising=False)
    env_file.write_text(
        'DATA_PROVIDER=tickflow\nDATA_PROVIDER_FALLBACKS=\'["baostock","akshare"]\'\n'
        "DB_PATH=/tmp/primary.db\nFEISHU_WEBHOOK_URL=https://example.invalid\n"
    )
    settings = Settings(_env_file=env_file)

    assert settings.provider_order() == ["tickflow", "baostock", "akshare"]
    assert settings.database_path("tickflow") == "/tmp/primary.db"
    assert settings.database_path("baostock") == "data/sequoia_v2.db"
    assert settings.database_path("akshare") == "data/sequoia_v2_akshare.db"


@pytest.mark.parametrize("legacy_path", [None, "data/sequoia_v2.db", "./data/sequoia_v2.db"])
def test_tickflow_default_uses_its_own_database(tmp_path, monkeypatch, legacy_path) -> None:
    from sequoia_x.core.config import Settings

    for key in ("DB_PATH", "DATA_PROVIDER", "DATA_PROVIDER_FALLBACKS"):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"DB_PATH={legacy_path}\n" if legacy_path is not None else "")
    settings = Settings(_env_file=env_file, feishu_webhook_url="https://example.invalid")

    assert settings.provider_order() == ["tickflow"]
    assert settings.database_path() == "data/sequoia_v2_tickflow.db"
    assert settings.database_path("baostock") == "data/sequoia_v2.db"


def test_default_provider_preserves_a_custom_database_path(monkeypatch) -> None:
    from sequoia_x.core.config import Settings

    monkeypatch.delenv("DATA_PROVIDER", raising=False)
    settings = Settings(_env_file=None, db_path="data/custom.db", feishu_webhook_url="https://x")
    assert settings.database_path() == "data/custom.db"


def test_explicit_source_preserves_the_configured_database_path() -> None:
    from sequoia_x.core.config import Settings

    settings = Settings(
        _env_file=None, data_provider="tickflow", db_path="data/sequoia_v2.db",
        feishu_webhook_url="https://example.invalid",
    )
    assert settings.database_path() == "data/sequoia_v2.db"


def test_settings_repr_does_not_expose_webhook_credentials() -> None:
    from sequoia_x.core.config import Settings

    settings = Settings(
        _env_file=None, feishu_webhook_url="fake-default-webhook",
        strategy_webhooks={"turtle": "fake-strategy-webhook"},
    )
    assert "fake-default-webhook" not in repr(settings)
    assert "fake-strategy-webhook" not in repr(settings)


@pytest.mark.parametrize(
    "configuration",
    [
        {"data_provider": "unknown"},
        {"data_provider": "tushare"},
        {"data_provider_fallbacks": ["tushare"]},
        {"data_provider": "baostock", "data_provider_fallbacks": ["baostock"]},
        {"data_provider_fallbacks": ["tickflow", "tickflow"]},
    ],
)
def test_invalid_provider_configuration_is_rejected(configuration) -> None:
    from sequoia_x.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, feishu_webhook_url="https://example.invalid", **configuration)
