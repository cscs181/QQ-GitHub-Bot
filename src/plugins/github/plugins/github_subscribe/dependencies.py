"""Subscription target capability checks."""

from nonebot.matcher import Matcher
from nonebot_plugin_alconna import UniMessage

from src.providers.platform import TARGET_INFO, QQGuildUserInfo


async def stop_unavailable_target(matcher: Matcher, target_info: TARGET_INFO) -> None:
    if isinstance(target_info, QQGuildUserInfo):
        await UniMessage.text("当前场景不支持此操作！").send(fallback=False)
        await matcher.finish()
