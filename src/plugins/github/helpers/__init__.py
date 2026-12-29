"""
@Author         : yanyongyu
@Date           : 2022-09-07 12:17:55
@LastEditors    : yanyongyu
@LastEditTime   : 2024-06-02 16:49:07
@Description    : Helpers for github plugin
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from nonebot_plugin_alconna import At, Text, UniMessage

from .image import image_message as image_message

# isort: split

from .rule import REPLY_PR as REPLY_PR
from .rule import REPLY_ANY as REPLY_ANY
from .rule import NO_GITHUB_EVENT as NO_GITHUB_EVENT
from .rule import MATCH_WHEN_GROUP as MATCH_WHEN_GROUP
from .rule import REPLY_ISSUE_OR_PR as REPLY_ISSUE_OR_PR
from .rule import MATCH_WHEN_PRIVATE as MATCH_WHEN_PRIVATE
from .rule import MATCH_WHEN_PRIVATE_OR_GROUP as MATCH_WHEN_PRIVATE_OR_GROUP

# isort: split

from .permission import PRIVATE_PERM as PRIVATE_PERM
from .permission import GROUP_SUPERPERM as GROUP_SUPERPERM


def command_text(message: UniMessage | None) -> str:
    """Keep textual mentions such as Telegram @user without inventing GitHub names."""
    if message is None:
        return ""
    parts: list[str] = []
    for segment in message:
        if isinstance(segment, Text):
            parts.append(segment.text)
        elif isinstance(segment, At):
            if segment.origin is not None and segment.origin.is_text():
                parts.append(str(segment.origin))
    return "".join(parts).strip()
