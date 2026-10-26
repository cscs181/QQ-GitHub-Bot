"""Uninfo identities and Alconna message/routing dependencies.

The six pre-migration QQ identity shapes are intentionally unchanged: database
models use JSON equality for OAuth, bindings and subscriptions. Delivery routes
are excluded from identity serialization and persisted separately by Subscription.
"""

from typing import Annotated, TypeAlias

from nonebot.params import Depends
from nonebot.matcher import Matcher
from nonebot.adapters import Bot, Event
from nonebot import logger, require, get_bots
from nonebot.adapters.qq import GuildMessageEvent

require("nonebot_plugin_uninfo")
require("nonebot_plugin_alconna")

from nonebot_plugin_uninfo import Session, UniSession
from nonebot_plugin_alconna.uniseg.tools import reply_fetch
from nonebot_plugin_alconna import Target, get_target, get_message_id

from . import compat as compat
from .targets import QQUserInfo
from .targets import QQGroupInfo
from .targets import UserInfo as UserInfo
from .targets import GroupInfo as GroupInfo
from .targets import TargetInfo as TargetInfo
from .targets import TargetType as TargetType
from .targets import TargetRoute as TargetRoute
from .messages import MessageInfo as MessageInfo
from .targets import (
    QQGuildUserInfo,
    PlatformUserInfo,
    PlatformGroupInfo,
    QQGuildChannelInfo,
    QQOfficialUserInfo,
    QQOfficialGroupInfo,
)

OPTIONAL_SESSION: TypeAlias = Annotated[Session | None, UniSession()]


def _platform(session: Session) -> str | None:
    if isinstance(session.platform, set):
        if len(session.platform) != 1:
            raise ValueError("平台身份不明确，无法保存授权或订阅")
        return next(iter(session.platform))
    return session.platform


def user_from_session(session: Session) -> UserInfo:
    if session.scope == "QQClient":
        return QQUserInfo(type=TargetType.QQ_USER, qq_user_id=int(session.user.id))
    if session.scope == "QQAPI":
        if session.scene.is_channel or session.scene.parent:
            return QQGuildUserInfo(
                type=TargetType.QQGUILD_USER, qqguild_user_id=session.user.id
            )
        return QQOfficialUserInfo(
            type=TargetType.QQ_OFFICIAL_USER, qq_user_open_id=session.user.id
        )
    if session.scope == "Unknown":
        raise ValueError("平台身份未知，无法保存授权或订阅")
    return PlatformUserInfo(
        type=TargetType.PLATFORM_USER,
        scope=str(session.scope),
        platform=_platform(session),
        bot_id=session.self_id,
        platform_user_id=session.user.id,
    )


def group_from_session(session: Session) -> GroupInfo | None:
    scene = session.scene
    if scene.is_private:
        return None
    if session.scope == "QQClient" and scene.is_group:
        return QQGroupInfo(type=TargetType.QQ_GROUP, qq_group_id=int(scene.id))
    if session.scope == "QQAPI":
        if scene.is_group:
            return QQOfficialGroupInfo(
                type=TargetType.QQ_OFFICIAL_GROUP, qq_group_open_id=scene.id
            )
        if scene.is_channel and scene.parent:
            return QQGuildChannelInfo(
                type=TargetType.QQGUILD_CHANNEL,
                qq_guild_id=scene.parent.id,
                qq_channel_id=scene.id,
            )
    if session.scope == "Unknown":
        raise ValueError("平台身份未知，无法保存绑定或订阅")
    return PlatformGroupInfo(
        type=TargetType.PLATFORM_GROUP,
        scope=str(session.scope),
        platform=_platform(session),
        bot_id=session.self_id,
        scene_type=scene.type,
        scene_id=scene.id,
        parent_id=scene.parent.id if scene.parent else "",
    )


async def optional_group(session: OPTIONAL_SESSION) -> GroupInfo | None:
    return group_from_session(session) if session else None


async def optional_private(session: OPTIONAL_SESSION) -> bool | None:
    return session.scene.is_private if session else None


OPTIONAL_GROUP_INFO: TypeAlias = Annotated[GroupInfo | None, Depends(optional_group)]
OPTIONAL_IS_PRIVATE: TypeAlias = Annotated[bool | None, Depends(optional_private)]


async def ensure_user(session: OPTIONAL_SESSION, matcher: Matcher) -> UserInfo:
    if session is None:
        await matcher.finish("当前平台无法提供用户身份")
    return user_from_session(session)


async def ensure_group(group: OPTIONAL_GROUP_INFO, matcher: Matcher) -> GroupInfo:
    if group is None:
        await matcher.finish("当前会话不是受支持的群组或频道")
    return group


async def ensure_target(
    bot: Bot, event: Event, session: OPTIONAL_SESSION, matcher: Matcher
) -> TargetInfo:
    if session is None:
        await matcher.finish("当前平台无法提供会话身份")
    info = group_from_session(session) or user_from_session(session)
    target = get_target(event, bot)
    info.route = TargetRoute.from_target(
        target, self_id=bot.self_id, adapter=bot.adapter.get_name()
    )
    return info


async def optional_message(
    bot: Bot, event: Event, session: OPTIONAL_SESSION
) -> MessageInfo | None:
    if session is None or event.get_type() != "message":
        return None
    try:
        message_id = get_message_id(event, bot)
    except NotImplementedError:
        logger.warning("当前平台不提供消息 ID，无法建立引用映射")
        return None
    return MessageInfo.from_target(get_target(event, bot), bot, message_id)


async def optional_reply_message(
    bot: Bot, event: Event, session: OPTIONAL_SESSION
) -> MessageInfo | None:
    if session is None or event.get_type() != "message":
        return None
    reply = await reply_fetch(event, bot)
    if reply is not None:
        return MessageInfo.from_target(get_target(event, bot), bot, reply.id)
    # QQ may fail to fetch the quoted message body while the event still carries
    # its real native reference. Preserve that fact; never retry or invent an ID.
    if isinstance(event, GuildMessageEvent) and event.message_reference is not None:
        return MessageInfo.from_target(
            get_target(event, bot), bot, event.message_reference.message_id
        )
    return None


OPTIONAL_REPLY_MESSAGE_INFO: TypeAlias = Annotated[
    MessageInfo | None, Depends(optional_reply_message)
]


async def ensure_message(
    matcher: Matcher,
    message: Annotated[MessageInfo | None, Depends(optional_message)],
) -> MessageInfo:
    if message is None:
        await matcher.finish("当前平台没有提供消息 ID，无法建立引用映射")
    return message


USER_INFO: TypeAlias = Annotated[UserInfo, Depends(ensure_user)]
GROUP_INFO: TypeAlias = Annotated[GroupInfo, Depends(ensure_group)]
TARGET_INFO: TypeAlias = Annotated[TargetInfo, Depends(ensure_target)]
MESSAGE_INFO: TypeAlias = Annotated[MessageInfo, Depends(ensure_message)]


def legacy_target(info: TargetInfo) -> Target:
    """Old subscriptions lack bot IDs; preserve QQ client/API and guild semantics."""
    match info:
        case QQUserInfo():
            return Target(
                info.user_id, private=True, adapter="OneBot V11", scope="QQClient"
            )
        case QQGroupInfo():
            return Target(str(info.qq_group_id), adapter="OneBot V11", scope="QQClient")
        case QQOfficialUserInfo():
            return Target(info.user_id, private=True, adapter="QQ", scope="QQAPI")
        case QQOfficialGroupInfo():
            return Target(info.qq_group_open_id, adapter="QQ", scope="QQAPI")
        case QQGuildChannelInfo():
            return Target(
                info.qq_channel_id,
                info.qq_guild_id,
                channel=True,
                adapter="QQ",
                scope="QQAPI",
            )
        case QQGuildUserInfo():
            raise ValueError(
                "旧 QQ 频道私信订阅缺少来源频道，不能主动发送；请在频道私信中重新订阅"
            )
        case _:
            raise ValueError("订阅缺少投递路由，请重新订阅")


async def get_target_bot(info: TargetInfo) -> Bot:
    """Resolve exactly one bot; never let Target.select silently pick another."""
    target = info.route.to_target() if info.route else legacy_target(info)
    candidates = []
    for bot in get_bots().values():
        if target.self_id and bot.self_id != target.self_id:
            continue
        if target.adapter != bot.adapter.get_name():
            continue
        if target.platform and getattr(bot, "platform", None) not in target.platform:
            continue
        # No network probing: explicit modern routes pin the delivering account;
        # old routes are safe only when the adapter has one connected account.
        candidates.append(bot)
    if len(candidates) != 1:
        raise ValueError("订阅投递账号离线或不唯一，请使用目标机器人重新订阅")
    return candidates[0]


def get_delivery_target(info: TargetInfo) -> Target:
    return info.route.to_target() if info.route else legacy_target(info)
