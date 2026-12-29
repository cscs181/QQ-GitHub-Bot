"""
@Author         : yanyongyu
@Date           : 2023-10-08 14:02:23
@LastEditors    : yanyongyu
@LastEditTime   : 2023-11-30 12:13:04
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from typing import Annotated, TypeAlias

from nonebot import logger
from nonebot.params import Depends
from nonebot.matcher import Matcher

from src.plugins.github.models import Group
from src.plugins.github.cache.message_tag import Tag, RepoTag, get_message_tag
from src.providers.platform import OPTIONAL_GROUP_INFO, OPTIONAL_REPLY_MESSAGE_INFO


async def get_reply_tag(
    reply_info: OPTIONAL_REPLY_MESSAGE_INFO,
    group_info: OPTIONAL_GROUP_INFO,
) -> Tag | None:
    # get tag from cache if reply anything
    if reply_info:
        return await get_message_tag(reply_info)
    # else create tag from group binded repo
    if group_info and (group := await Group.from_info(group_info)) and group.bind_repo:
        owner, repo = group.bind_repo.split("/")
        return RepoTag(owner=owner, repo=repo, is_receive=True)


OPTIONAL_REPLY_TAG: TypeAlias = Annotated[
    Tag | None, Depends(get_reply_tag, use_cache=True)
]
"""Replied message tag."""


async def ensure_reply_tag(matcher: Matcher, reply_tag: OPTIONAL_REPLY_TAG) -> Tag:
    if reply_tag is None:
        logger.error("Reply tag not found")
        await matcher.finish()
    return reply_tag


REPLY_TAG: TypeAlias = Annotated[Tag, Depends(ensure_reply_tag)]
