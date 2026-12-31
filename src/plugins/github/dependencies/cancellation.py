"""
@Author         : yanyongyu
@Date           : 2022-09-07 12:14:01
@LastEditors    : yanyongyu
@LastEditTime   : 2023-03-30 21:15:27
@Description    : Cancellation helpers
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re

from nonebot_plugin_waiter import waiter
from nonebot.adapters import Event, Message
from nonebot_plugin_alconna import UniMessage
from nonebot.matcher import Matcher, current_event
from nonebot_plugin_uninfo import Scene, Uninfo, Session

CHINESE_CANCELLATION_WORDS = {"算", "别", "不", "停", "取消"}
CHINESE_CANCELLATION_REGEX_1 = re.compile(r"^那?[算别不停]\w{0,3}了?吧?$")
CHINESE_CANCELLATION_REGEX_2 = re.compile(r"^那?(?:[给帮]我)?取消了?吧?$")


def is_cancellation(message: Message | str) -> bool:
    """Check if the given message or plain text is a cancellation message."""

    text = message.extract_plain_text() if isinstance(message, Message) else message
    return any(kw in text for kw in CHINESE_CANCELLATION_WORDS) and bool(
        CHINESE_CANCELLATION_REGEX_1.match(text)
        or CHINESE_CANCELLATION_REGEX_2.match(text)
    )


async def wait_for_text(session: Session, matcher: Matcher) -> str:
    """Wait for this bot, scene and user; handle cancellation and timeout."""

    @waiter(["message"], matcher=matcher, keep_session=True)
    async def receive(event: Event, current: Uninfo) -> Event | None:
        if (
            current.basic != session.basic
            or current.platform != session.platform
            or current.user.id != session.user.id
        ):
            return None
        current_scene: Scene | None = current.scene
        original_scene: Scene | None = session.scene
        while current_scene is not None and original_scene is not None:
            if (current_scene.type, current_scene.id) != (
                original_scene.type,
                original_scene.id,
            ):
                return None
            current_scene = current_scene.parent
            original_scene = original_scene.parent
        if current_scene is not None or original_scene is not None:
            return None
        return event

    event = await receive.wait()
    if event is None:
        await UniMessage.text("等待超时，已取消").send(fallback=False)
        await matcher.finish()
    # Resume sending in this task with the latest accepted input event.
    current_event.set(event)
    text = event.get_plaintext().strip()
    if is_cancellation(text):
        await UniMessage.text("已取消").send(fallback=False)
        await matcher.finish()
    return text
