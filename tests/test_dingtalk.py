"""钉钉通知属性测试。"""

import json
from unittest.mock import MagicMock, patch

from sequoia_x.core.config import Settings
from sequoia_x.notify.dingtalk import DingTalkNotifier


def make_settings(
    webhook_url: str = "https://oapi.dingtalk.com/robot/send?access_token=test",
) -> Settings:
    return Settings(
        _env_file=None,
        data_provider="baostock",
        db_path="data/test.db",
        start_date="2024-01-01",
        dingtalk_webhook_url=webhook_url,
    )


def test_dingtalk_card_contains_symbols_and_provider() -> None:
    settings = make_settings()
    notifier = DingTalkNotifier(settings)

    with patch.object(notifier, "_get_stock_names", return_value={}):
        card = notifier._build_card(["000001", "600519"], "TestStrategy")

    text = card["markdown"]["text"]
    assert "000001" not in text or "[SZ000001]" in text
    assert "[SZ000001](https://xueqiu.com/S/SZ000001)" in text
    assert "[SH600519](https://xueqiu.com/S/SH600519)" in text


def test_dingtalk_send_routes_by_strategy_webhook() -> None:
    settings = make_settings()
    settings = Settings(
        _env_file=None,
        data_provider="baostock",
        dingtalk_webhook_url="https://example.invalid/default",
        dingtalk_strategy_webhooks={"turtle": "https://example.invalid/turtle"},
    )
    notifier = DingTalkNotifier(settings)

    with (
        patch.object(notifier, "_get_stock_names", return_value={}),
        patch("requests.post") as mock_post,
    ):
        mock_post.return_value = MagicMock(status_code=200)
        mock_post.return_value.json.return_value = {"errcode": 0}
        notifier.send(["000001"], "TurtleTradeStrategy", "turtle")

    assert mock_post.call_args.args[0] == "https://example.invalid/turtle"
    payload = mock_post.call_args.kwargs["json"]
    assert payload["msgtype"] == "markdown"
    assert "000001" in json.dumps(payload)


def test_dingtalk_signed_url_adds_timestamp_and_sign() -> None:
    settings = Settings(
        _env_file=None,
        data_provider="baostock",
        dingtalk_webhook_url="https://example.invalid/robot/send?access_token=test",
        dingtalk_secret="test-secret",
    )
    notifier = DingTalkNotifier(settings)

    signed_url = notifier._signed_url(settings.dingtalk_webhook_url)

    assert "&timestamp=" in signed_url
    assert "&sign=" in signed_url
