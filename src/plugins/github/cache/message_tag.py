"""
@Author         : yanyongyu
@Date           : 2022-09-13 15:56:01
@LastEditors    : yanyongyu
@LastEditTime   : 2024-03-05 14:48:21
@Description    : Message tag cache
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import json
from hashlib import sha256
from datetime import timedelta
from typing import Literal, Annotated

from nonebot import logger, get_bots
from pydantic import Field, BaseModel, TypeAdapter
from nonebot_plugin_alconna.uniseg import Receipt
from nonebot_plugin_alconna import Target, get_target

from src.providers.redis import redis_client
from src.providers.platform import MessageInfo

LEGACY_MESSAGE_TAG_CACHE_KEY = "cache:github:message:{type}:{message_id}:tag"
MESSAGE_TAG_CACHE_KEY = "cache:github:message:v2:{digest}:tag"
MESSAGE_TAG_CACHE_EXPIRE = timedelta(days=1)


class RepoTag(BaseModel):
    """Repo tag"""

    type: Literal["repo"] = "repo"
    owner: str
    repo: str
    is_receive: bool


class IssueTag(RepoTag):
    """Issue tag"""

    type: Literal["issue"] = "issue"
    number: int


class PullRequestTag(RepoTag):
    """Pull request tag"""

    type: Literal["pull_request"] = "pull_request"
    number: int


class CommitTag(RepoTag):
    """Commit tag"""

    type: Literal["commit"] = "commit"
    commit: str


class ReleaseTag(RepoTag):
    """Release tag"""

    type: Literal["release"] = "release"
    tag: str


Tag = Annotated[
    RepoTag | IssueTag | PullRequestTag | CommitTag | ReleaseTag,
    Field(discriminator="type"),
]
"""Tag types"""


def message_tag_key(message: MessageInfo) -> str:
    """Hash a structured namespace, not delimiter-concatenated untrusted IDs."""
    canonical = json.dumps(
        message.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    digest = sha256(canonical.encode()).hexdigest()
    return MESSAGE_TAG_CACHE_KEY.format(digest=digest)


async def create_message_tag(message: MessageInfo, tag: Tag) -> None:
    await redis_client.set(
        message_tag_key(message),
        tag.model_dump_json(),
        ex=MESSAGE_TAG_CACHE_EXPIRE,
    )


async def create_sent_message_tags(receipt: Receipt, tag: Tag) -> None:
    """Tag every real, referenceable message in a multi-message receipt."""
    target = (
        receipt.context
        if isinstance(receipt.context, Target)
        else get_target(receipt.context, receipt.bot)
    )
    if tag.is_receive:
        tag = tag.model_copy(update={"is_receive": False})
    if not receipt.msg_ids:
        logger.warning("平台未返回消息回执，已发送消息无法建立引用映射")
    for index in range(len(receipt.msg_ids)):
        reply = receipt.get_reply(index)
        if reply is None or not reply.id:
            logger.warning("平台未提供可引用消息 ID，该条已发送消息无法建立引用映射")
            continue
        message = MessageInfo.from_target(target, receipt.bot, str(reply.id))
        await create_message_tag(message, tag)


async def get_message_tag(message: MessageInfo) -> Tag | None:
    data = await redis_client.get(message_tag_key(message))
    if data is not None:
        return TypeAdapter(Tag).validate_json(data)

    # Old cache entries have a one-day TTL and lack a bot/conversation namespace.
    # No new code writes or renews old keys: their remaining TTL bounds compatibility.
    # Never consult them where multiple accounts could own the same message ID.
    legacy_adapter = {
        "qq_user": "OneBot V11",
        "qq_group": "OneBot V11",
        "qq_official_user": "QQ",
        "qq_official_group": "QQ",
        "qqguild_user": "QQ",
        "qqguild_channel": "QQ",
    }.get(message.type.value)
    if legacy_adapter != message.adapter:
        return None
    bots = [
        bot for bot in get_bots().values() if bot.adapter.get_name() == legacy_adapter
    ]
    if len(bots) != 1 or bots[0].self_id != message.bot_id:
        return None
    data = await redis_client.get(
        LEGACY_MESSAGE_TAG_CACHE_KEY.format(
            type=message.type.value, message_id=message.id
        )
    )
    if data is not None:
        return TypeAdapter(Tag).validate_json(data)
