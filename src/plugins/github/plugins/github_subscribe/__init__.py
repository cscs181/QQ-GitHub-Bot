"""GitHub 仓库事件订阅。"""

import re

from nonebot import logger
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot.matcher import Matcher
from nonebot_plugin_uninfo import Uninfo
from nonebot.plugin import PluginMetadata
from nonebot.adapters.qq import Bot as QQBot
from arclet.alconna import AllParam, namespace
from nonebot.exception import MatcherException
from nonebot.adapters.qq import UnauthorizedException
from nonebot.adapters.github import ActionFailed, ActionTimeout
from nonebot.adapters.qq.models import APIPermissionDemandIdentify
from nonebot.adapters.qq import GuildMessageEvent as QQGuildMessageEvent
from nonebot_plugin_alconna import Args, Match, Alconna, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import TARGET_INFO
from src.plugins.github.utils import get_github_bot
from src.plugins.github.models import SubData, Subscription
from src.plugins.github.dependencies.repo import read_repo_name
from src.plugins.github.dependencies.cancellation import wait_for_text, is_cancellation
from src.plugins.github.dependencies import (
    SUBSCRIPTIONS,
    AUTHORIZED_USER,
    GITHUB_REPO_INSTALLATION,
)
from src.plugins.github.helpers import (
    PRIVATE_PERM,
    GROUP_SUPERPERM,
    NO_GITHUB_EVENT,
    MATCH_WHEN_PRIVATE_OR_GROUP,
)

from .dependencies import stop_unavailable_target

__plugin_meta__ = PluginMetadata(
    "GitHub 事件订阅",
    "订阅 GitHub 仓库事件",
    "/subscribe: 查看当前已有订阅\n"
    "/subscribe owner/repo [event/action ...]: 订阅指定仓库的某类事件\n"
    "/unsubscribe owner/repo [event/action ...]: 取消订阅指定仓库的某类事件",
)

with namespace("github_subscribe") as SUBSCRIBE_NAMESPACE:
    SUBSCRIBE_NAMESPACE.disable_builtin_options = {"help", "shortcut", "completion"}

SUBSCRIBE_DEFAULT_MESSAGE = "默认"
DEFAULT_SUBSCRIPTION = {
    "issues": ["opened", "edited", "closed", "reopened"],
    "issue_comment": ["created", "edited"],
    "pull_request": ["opened", "closed", "reopened"],
    "release": ["published"],
}
UNSUBSCRIBE_ALL_MESSAGE = "全部"


def subscriptions_to_message(subscriptions: list[Subscription]) -> str:
    repos: dict[str, list[str]] = {}
    for sub in subscriptions:
        if sub.action == []:
            continue
        events = repos.setdefault(f"{sub.owner}/{sub.repo}", [])
        events.append(
            f"{sub.event}/[{', '.join(sub.action)}]" if sub.action else sub.event
        )
    return (
        "\n".join(f"{repo}: {', '.join(events)}" for repo, events in repos.items())
        or "无订阅"
    )


def parse_event_types(events: str) -> dict[str, set[str] | None]:
    processed: dict[str, set[str] | None] = {}
    if not events.strip():
        raise ValueError("空列表")
    for event in events.split():
        if not (
            matched := re.fullmatch(
                r"(?P<event>[a-zA-Z_]+)(?:/(?P<action>[a-zA-Z_]+))?", event
            )
        ):
            raise ValueError(event)
        if matched["action"] is None:
            processed[matched["event"]] = None
        elif (actions := processed.setdefault(matched["event"], set())) is not None:
            actions.add(matched["action"])
    return processed


subscribe = on_alconna(
    Alconna(
        "subscribe",
        Args["full_name?", str]["events?", AllParam],
        namespace=SUBSCRIBE_NAMESPACE,
    ),
    aliases={"订阅"},
    use_cmd_start=True,
    rule=MATCH_WHEN_PRIVATE_OR_GROUP & NO_GITHUB_EVENT,
    permission=PRIVATE_PERM | GROUP_SUPERPERM,
    priority=config.github_command_priority,
    block=True,
)


@subscribe.handle(parameterless=(Depends(stop_unavailable_target),))
async def process_subscribe_arg(
    state: T_State,
    user: AUTHORIZED_USER,
    full_name: Match[str],
):
    state["subscription_full_name"] = full_name.result if full_name.available else ""


@subscribe.handle()
async def warn_qq_guild_rate_limit(bot: QQBot, event: QQGuildMessageEvent):
    try:
        settings = await bot.get_message_setting(guild_id=event.guild_id)
    except UnauthorizedException:
        try:
            await bot.post_api_permission_demand(
                guild_id=event.guild_id,
                channel_id=event.channel_id,
                api_identify=APIPermissionDemandIdentify(
                    path="/guilds/{guild_id}/message/setting", method="GET"
                ),
                desc="获取频道消息推送设置",
            )
        except Exception:
            await subscribe.finish(
                "频道消息推送设置获取失败，请授予机器人获取频道消息频率设置信息"
            )
        await subscribe.finish()
    except Exception as e:
        logger.opt(exception=e).error(
            f"Failed while getting guild message setting in group subscribe: {e}"
        )
        return
    if settings.disable_push_msg:
        await subscribe.finish("频道消息推送已关闭，请允许本机器人推送消息后重试")
    elif event.channel_id not in settings.channel_ids:
        await subscribe.finish("当前子频道未允许推送消息，请添加本频道至允许列表后重试")
    elif settings.channel_push_max_num <= 5:
        await UniMessage.text("当前频道最大消息推送数量较低，请考虑提升限额").send(
            fallback=False
        )


@subscribe.handle()
async def parse_subscribe_repo(
    matcher: Matcher,
    state: T_State,
    session: Uninfo,
    subscriptions: SUBSCRIPTIONS,
):
    name = state["subscription_full_name"]
    if not name and subscriptions:
        await subscribe.finish(
            UniMessage.text("当前已订阅：\n" + subscriptions_to_message(subscriptions)),
            fallback=False,
        )
    state["owner"], state["repo"] = await read_repo_name(name, "订阅", session, matcher)


@subscribe.handle()
async def handle_subscribe_repo(
    state: T_State,
    user: AUTHORIZED_USER,
    repo_installation: GITHUB_REPO_INSTALLATION,
):
    bot = get_github_bot()
    full_name = f"{state['owner']}/{state['repo']}"
    try:
        async with bot.as_user(user.access_token):
            async for accessible_repo in bot.github.paginate(
                bot.rest.apps.async_list_installation_repos_for_authenticated_user,
                map_func=lambda r: r.parsed_data.repositories,
                installation_id=repo_installation.id,
            ):
                if accessible_repo.full_name == full_name:
                    break
            else:
                await subscribe.finish(
                    UniMessage.text(f"你没有权限访问仓库 {full_name} ！"),
                    fallback=False,
                )
    except MatcherException:
        raise
    except ActionTimeout:
        await subscribe.finish("GitHub API 超时，请稍后再试")
    except ActionFailed as e:
        if e.response.status_code in {403, 404}:
            await subscribe.finish(
                UniMessage.text(f"你没有权限访问仓库 {full_name} ！"), fallback=False
            )
        logger.opt(exception=e).error(
            f"Failed while checking user permission in group subscribe: {e}"
        )
        await subscribe.finish("未知错误发生，请尝试重试或联系管理员")
    except Exception as e:
        logger.opt(exception=e).error(
            f"Failed while checking user permission in group subscribe: {e}"
        )
        await subscribe.finish("未知错误发生，请尝试重试或联系管理员")


unsubscribe = on_alconna(
    Alconna(
        "unsubscribe",
        Args["full_name?", str]["events?", AllParam],
        namespace=SUBSCRIBE_NAMESPACE,
    ),
    aliases={"取消订阅"},
    use_cmd_start=True,
    rule=MATCH_WHEN_PRIVATE_OR_GROUP & NO_GITHUB_EVENT,
    permission=PRIVATE_PERM | GROUP_SUPERPERM,
    priority=config.github_command_priority,
    block=True,
)


@unsubscribe.handle(parameterless=(Depends(stop_unavailable_target),))
async def process_unsubscribe_repo(
    matcher: Matcher,
    state: T_State,
    session: Uninfo,
    full_name: Match[str],
):
    name = full_name.result if full_name.available else ""
    state["owner"], state["repo"] = await read_repo_name(
        name, "取消订阅", session, matcher
    )


@subscribe.handle()
@unsubscribe.handle()
async def process_events(
    matcher: Matcher, state: T_State, session: Uninfo, events: Match[UniMessage]
):
    subscribing = isinstance(matcher, subscribe)
    text = events.result.extract_plain_text().strip() if events.available else ""
    if not text:
        action = "订阅" if subscribing else "取消订阅"
        hint = (
            "或者发送「默认」以订阅默认事件列表"
            if subscribing
            else "或者发送「全部」以取消订阅该仓库全部事件列表"
        )
        await matcher.send(
            f"请发送想要{action}的事件类型列表，事件类型格式为「event[/action]」，类型之间以空格分割，"
            f"例如：「issues/opened release/published」\n{hint}"
        )
        text = await wait_for_text(session, matcher)
    elif is_cancellation(text):
        await matcher.finish("已取消")

    while True:
        if subscribing and text == SUBSCRIBE_DEFAULT_MESSAGE:
            actions = DEFAULT_SUBSCRIPTION
            break
        if not subscribing and text == UNSUBSCRIBE_ALL_MESSAGE:
            state["processed_events"] = None
            return
        try:
            actions = parse_event_types(text)
            break
        except ValueError as e:
            await UniMessage.text(
                f"事件类型 {e} 错误！\n请重新发送正确的事件类型列表，"
                "例如：「issues/opened」\n或发送「取消」以取消"
            ).send(fallback=False)
            text = await wait_for_text(session, matcher)

    state["processed_events"] = [
        SubData(
            owner=state["owner"],
            repo=state["repo"],
            event=event,
            action=list(values) if values is not None else None,
        )
        for event, values in actions.items()
    ]


@subscribe.handle()
async def create_subscriptions(target_info: TARGET_INFO, state: T_State):
    try:
        await Subscription.subscribe_by_info(target_info, *state["processed_events"])
    except Exception as e:
        logger.opt(exception=e).error(f"Failed to create or update subscription: {e}")
        await subscribe.finish("订阅失败，请尝试重试或联系管理员")
    await subscribe.finish(
        UniMessage.text(
            "订阅成功，当前订阅：\n"
            + subscriptions_to_message(await Subscription.from_info(target_info))
        ),
        fallback=False,
    )


@unsubscribe.handle()
async def delete_subscriptions(target_info: TARGET_INFO, state: T_State):
    try:
        if state["processed_events"] is None:
            await Subscription.unsubscribe_all_by_info(
                target_info, state["owner"], state["repo"]
            )
        else:
            await Subscription.unsubscribe_by_info(
                target_info, *state["processed_events"]
            )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed to delete subscription: {e}")
        await unsubscribe.finish("取消订阅失败，请尝试重试或联系管理员")
    await unsubscribe.finish(
        UniMessage.text(
            "取消订阅成功，当前订阅：\n"
            + subscriptions_to_message(await Subscription.from_info(target_info))
        ),
        fallback=False,
    )
