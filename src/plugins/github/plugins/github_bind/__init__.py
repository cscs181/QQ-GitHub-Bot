"""GitHub 群仓库绑定。"""

import re

from nonebot import logger
from nonebot.typing import T_State
from nonebot.matcher import Matcher
from nonebot_plugin_uninfo import Uninfo
from nonebot.plugin import PluginMetadata
from arclet.alconna import AllParam, namespace
from nonebot_plugin_alconna import Args, Match, Alconna, UniMessage, on_alconna

from src.plugins.github import config
from src.plugins.github.models import Group
from src.providers.platform import GROUP_INFO
from src.plugins.github.libs.github import FULLREPO_REGEX
from src.plugins.github.dependencies.cancellation import wait_for_text, is_cancellation
from src.plugins.github.dependencies import (
    GROUP,
    BINDED_GROUP,
    GITHUB_REPO_INSTALLATION,
)
from src.plugins.github.helpers import (
    GROUP_SUPERPERM,
    NO_GITHUB_EVENT,
    MATCH_WHEN_GROUP,
)

__plugin_meta__ = PluginMetadata(
    "GitHub 群仓库绑定",
    "群绑定 GitHub 仓库以进行快捷 Issue、PR 相关操作（仅限群管理员）",
    "/bind [owner/repo]: 群查询或绑定 GitHub 仓库（仅仓库安装 APP 后有效）\n"
    "/unbind: 群解绑 GitHub 仓库",
)

with namespace("github_bind") as BIND_NAMESPACE:
    BIND_NAMESPACE.disable_builtin_options = {"help", "shortcut", "completion"}

bind = on_alconna(
    Alconna("bind", Args["full_name?", AllParam], namespace=BIND_NAMESPACE),
    aliases={"绑定"},
    use_cmd_start=True,
    rule=MATCH_WHEN_GROUP & NO_GITHUB_EVENT,
    permission=GROUP_SUPERPERM,
    priority=config.github_command_priority,
    block=True,
)


@bind.handle()
async def process_repo(
    matcher: Matcher,
    state: T_State,
    session: Uninfo,
    group: GROUP,
    full_name: Match[UniMessage],
):
    name = full_name.result.extract_plain_text().strip() if full_name.available else ""
    if not name and group and group.bind_repo is not None:
        await bind.finish(
            UniMessage.text(f"当前已绑定仓库：{group.bind_repo}"), fallback=False
        )
    if not name:
        await UniMessage.text("请发送要绑定的仓库全名，例如：「owner/repo」").send(
            fallback=False
        )
        name = await wait_for_text(session, matcher)
    while True:
        if is_cancellation(name):
            await bind.finish(UniMessage.text("已取消"), fallback=False)
        if matched := re.fullmatch(FULLREPO_REGEX, name):
            state["owner"], state["repo"] = matched["owner"], matched["repo"]
            return
        await UniMessage.text(
            f"仓库名 {name} 错误！\n请重新发送正确的仓库名，"
            "例如：「owner/repo」\n或发送「取消」以取消"
        ).send(fallback=False)
        name = await wait_for_text(session, matcher)


@bind.handle()
async def handle_bind(
    state: T_State, group_info: GROUP_INFO, repo_installation: GITHUB_REPO_INSTALLATION
):
    owner, repo = state["owner"], state["repo"]
    try:
        await Group.create_or_update_by_info(group_info, bind_repo=f"{owner}/{repo}")
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while binding group: {e}")
        await bind.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    await bind.finish(
        UniMessage.text(f"本群成功绑定仓库 {owner}/{repo} ！"), fallback=False
    )


unbind = on_alconna(
    Alconna("unbind"),
    aliases={"解绑"},
    use_cmd_start=True,
    rule=MATCH_WHEN_GROUP & NO_GITHUB_EVENT,
    permission=GROUP_SUPERPERM,
    priority=config.github_command_priority,
    block=True,
)


@unbind.handle()
async def process_unbind(group: BINDED_GROUP):
    try:
        await group.unbind()
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while unbind group: {e}")
        await unbind.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    await unbind.finish(UniMessage.text("成功解绑仓库！"), fallback=False)
