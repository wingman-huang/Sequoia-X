"""钉钉通知模块：将选股结果通过群机器人 Webhook 推送。"""

import base64
import hashlib
import hmac
import time
import urllib.parse

import requests

from sequoia_x.core.config import Settings
from sequoia_x.core.logger import get_logger
from sequoia_x.data.engine import DataEngine, shanghai_today
from sequoia_x.notify.feishu import FeishuNotifier

logger = get_logger(__name__)


class DingTalkNotifier:
    """钉钉群机器人 Webhook 推送器。"""

    def __init__(
        self,
        settings: Settings,
        *,
        engine: DataEngine | None = None,
        show_market_source: bool = True,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.show_market_source = show_market_source

    def _to_xueqiu_code(self, code: str) -> str:
        if self.engine is not None:
            instrument = self.engine.get_instrument(code)
            if instrument is not None:
                return f"{instrument.exchange}{code}"
        if code.startswith("6"):
            return "SH" + code
        if code.startswith(("4", "8", "920")):
            return "BJ" + code
        return "SZ" + code

    def _get_stock_names(self, symbols: list[str]) -> dict[str, str]:
        helper = FeishuNotifier(
            self.settings,
            engine=self.engine,
            show_market_source=self.show_market_source,
        )
        return helper._get_stock_names(symbols)

    def _build_card(self, symbols: list[str], strategy_name: str) -> dict:
        today = shanghai_today()
        source_line = ""
        if self.engine is not None and self.show_market_source:
            if self.engine.trade_date is not None:
                today = self.engine.trade_date
            source_line = f"\n- **行情源：** {self.engine.source}"

        names = self._get_stock_names(symbols)
        links = []
        for code in symbols:
            xueqiu_code = self._to_xueqiu_code(code)
            name = names.get(code, xueqiu_code)
            links.append(f"[{name}](https://xueqiu.com/S/{xueqiu_code})")

        symbol_text = " ".join(links) if links else "（无选股结果）"
        text = (
            f"### Sequoia-X 选股播报 | {strategy_name}\n"
            f"- **日期：** {today}{source_line}\n"
            f"- **策略：** {strategy_name}\n"
            f"- **选股数量：** {len(symbols)}\n\n"
            f"**选股列表：**\n\n{symbol_text}"
        )
        return {
            "msgtype": "markdown",
            "markdown": {
                "title": f"Sequoia-X 选股播报 | {strategy_name}",
                "text": text,
            },
        }

    def _signed_url(self, url: str) -> str:
        if self.settings.dingtalk_secret is None:
            return url
        secret = self.settings.dingtalk_secret.get_secret_value().strip()
        if not secret:
            return url

        timestamp = str(round(time.time() * 1000))
        digest = hmac.new(
            secret.encode("utf-8"),
            f"{timestamp}\n{secret}".encode(),
            digestmod=hashlib.sha256,
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(digest).decode("utf-8"))
        separator = "&" if "?" in url else "?"
        return f"{url}{separator}timestamp={timestamp}&sign={sign}"

    def send(
        self,
        symbols: list[str],
        strategy_name: str,
        webhook_key: str = "default",
    ) -> None:
        """通过钉钉群机器人发送选股 Markdown 消息。"""
        url = self.settings.get_dingtalk_webhook_url(webhook_key)
        if not url:
            return

        payload = self._build_card(symbols, strategy_name)
        try:
            response = requests.post(
                self._signed_url(url),
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
            try:
                result = response.json()
            except requests.JSONDecodeError:
                result = {}

            if response.status_code != 200 or result.get("errcode") != 0:
                logger.error(
                    "钉钉推送失败 [%s] HTTP状态=%s 钉钉响应码=%s",
                    webhook_key,
                    response.status_code,
                    result.get("errcode"),
                )
            else:
                logger.info("钉钉推送成功 [%s]，共 %d 只股票", webhook_key, len(symbols))
        except requests.RequestException as exc:
            logger.error("钉钉推送请求异常 [%s]：%s", webhook_key, type(exc).__name__)
