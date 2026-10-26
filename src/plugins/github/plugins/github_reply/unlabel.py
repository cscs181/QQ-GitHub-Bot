"""
@Author         : yanyongyu
@Date           : 2022-10-21 08:13:17
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 17:08:22
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re

from nonebot import logger
from nonebot.typing import T_State
from arclet.alconna import AllParam
from nonebot.adapters.github import ActionFailed, ActionTimeout
from nonebot_plugin_alconna import Args, Alconna, Arparma, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import MESSAGE_INFO
from src.plugins.github.utils import get_github_bot
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.libs.github import ISSUE_REGEX, FULLREPO_REGEX
from src.plugins.github.dependencies import (
    ISSUE,
    AUTHORIZED_USER,
    OPTIONAL_REPLY_TAG,
    bypass_key,
)
from src.plugins.github.cache.message_tag import (
    IssueTag,
    PullRequestTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import REPLY_NAMESPACE

unlabel = on_alconna(
    Alconna(
        "{:(unlabel|移除标签)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@unlabel.handle()
async def parse_arg(
    state: T_State,
    user: AUTHORIZED_USER,  # command need auth
    tag: OPTIONAL_REPLY_TAG,
    result: Arparma,
):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    args = text.split(maxsplit=1)
    # user reply to a issue or pr
    if isinstance(tag, IssueTag | PullRequestTag):
        state["owner"] = tag.owner
        state["repo"] = tag.repo
        state["issue"] = tag.number
        state["label"] = args[0] if args else None
        state["is_pr"] = isinstance(tag, PullRequestTag)
        state["from_tag"] = True
    # user send both issue and label
    elif len(args) == 2:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}#{ISSUE_REGEX}$", args[0])):
            await unlabel.finish(
                UniMessage.text(
                    "Issue 或 PR 信息错误！\n请重新发送要移除标签的 Issue 或 PR，"
                    "例如：「/unlabel owner/repo#number bug」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["issue"] = matched["issue"]
        state["label"] = args[1].strip()
    else:
        await unlabel.finish(
            UniMessage.text(
                "请发送要移除标签的 Issue 或 PR，"
                "例如：「/unlabel owner/repo#number bug」"
            ),
            fallback=False,
        )


@unlabel.handle()
async def check_label(state: T_State):
    if not (state["label"]):
        await unlabel.finish(
            UniMessage.text(
                "标签名不能为空！\n请重新发送要移除标签的 Issue 或 PR，"
                "例如：「/unlabel owner/repo#number bug」"
            ),
            fallback=False,
        )


@unlabel.handle(parameterless=(bypass_key("from_tag"),))
async def check_issue(state: T_State, issue: ISSUE):
    state["is_pr"] = bool(issue.pull_request)


@unlabel.handle()
async def handle_unlabel(
    state: T_State,
    message_info: MESSAGE_INFO,
    user: AUTHORIZED_USER,
):
    bot = get_github_bot()
    owner: str = state["owner"]
    repo: str = state["repo"]
    number: int = int(state["issue"])
    is_pr: bool = state["is_pr"]
    label_: str = state["label"]

    await create_message_tag(
        message_info,
        (
            PullRequestTag(owner=owner, repo=repo, number=number, is_receive=True)
            if is_pr
            else IssueTag(owner=owner, repo=repo, number=number, is_receive=True)
        ),
    )

    try:
        async with bot.as_user(user.access_token):
            await bot.rest.issues.async_remove_label(
                owner=owner, repo=repo, issue_number=number, name=label_
            )
    except ActionTimeout:
        await unlabel.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        if e.response.status_code == 403:
            await unlabel.finish(
                UniMessage.text("权限不足，请尝试使用 /install 安装或刷新授权"),
                fallback=False,
            )
        elif e.response.status_code == 404:
            await unlabel.finish(
                UniMessage.text(f"{owner}/{repo}#{number} 不存在标签 {label_}"),
                fallback=False,
            )
        logger.opt(exception=e).error(f"Failed while unlabel issue: {e}")
        await unlabel.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while unlabel issue: {e}")
        await unlabel.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    message = f"成功为 {owner}/{repo}#{number} 移除了标签 {label_}"
    result = await UniMessage.text(message).send(fallback=False)

    tag = (
        PullRequestTag(owner=owner, repo=repo, number=number, is_receive=False)
        if is_pr
        else IssueTag(owner=owner, repo=repo, number=number, is_receive=False)
    )
    await create_sent_message_tags(result, tag)
