"""
@Author         : yanyongyu
@Date           : 2023-10-07 17:19:14
@LastEditors    : yanyongyu
@LastEditTime   : 2023-11-11 14:58:42
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from typing import Literal, Annotated, TypeAlias

from pydantic import Field
from nonebot_plugin_uninfo import SceneType

from ._base import TargetType, BaseTargetInfo


class BaseGroupInfo(BaseTargetInfo):
    """Group entity."""

    type: TargetType


class QQGroupInfo(BaseGroupInfo):
    """QQ group entity."""

    type: Literal[TargetType.QQ_GROUP]
    qq_group_id: int


class QQOfficialGroupInfo(BaseGroupInfo):
    """QQ official group entity."""

    type: Literal[TargetType.QQ_OFFICIAL_GROUP]
    qq_group_open_id: str


class QQGuildChannelInfo(BaseGroupInfo):
    """QQ guild channel entity."""

    type: Literal[TargetType.QQGUILD_CHANNEL]
    qq_guild_id: str
    qq_channel_id: str


class PlatformGroupInfo(BaseGroupInfo):
    """A group or channel in a bot-scoped platform namespace."""

    type: Literal[TargetType.PLATFORM_GROUP]
    scope: str
    platform: str | None
    bot_id: str
    scene_type: SceneType
    scene_id: str
    parent_id: str = ""


GroupInfo: TypeAlias = Annotated[
    QQGroupInfo | QQOfficialGroupInfo | QQGuildChannelInfo | PlatformGroupInfo,
    Field(discriminator="type"),
]
