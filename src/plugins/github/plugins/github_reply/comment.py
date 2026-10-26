"""
@Author         : yanyongyu
@Date           : 2023-03-04 17:55:56
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 16:45:48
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

comment = on_alconna(
    Alconna(
        "{:(comment|reply|评论|回复)}",
        Args["text", AllParam, None],
        namespace=REPLY_NAMESPACE,
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@comment.handle()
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
        state["content"] = text
        state["is_pr"] = isinstance(tag, PullRequestTag)
        state["from_tag"] = True
    # user send both issue and content
    elif len(args) == 2:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}#{ISSUE_REGEX}$", args[0])):
            await comment.finish(
                UniMessage.text(
                    "Issue 或 PR 信息错误！\n请重新发送要评论的 Issue 或 PR，"
                    "例如：「/comment owner/repo#number LGTM」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["issue"] = matched["issue"]
        state["content"] = args[1].strip()
    else:
        await comment.finish(
            UniMessage.text(
                "请发送要评论的 Issue 或 PR，例如：「/comment owner/repo#number LGTM」"
            ),
            fallback=False,
        )


@comment.handle()
async def check_content(state: T_State):
    if not state["content"]:
        await comment.finish(
            UniMessage.text(
                "评论内容不能为空！请重新发送要评论的内容\n"
                "例如：「/comment owner/repo#number LGTM」"
            ),
            fallback=False,
        )


@comment.handle(parameterless=(bypass_key("from_tag"),))
async def check_issue(state: T_State, issue: ISSUE):
    state["is_pr"] = bool(issue.pull_request)


@comment.handle()
async def handle_comment(
    state: T_State,
    message_info: MESSAGE_INFO,
    user: AUTHORIZED_USER,
):
    bot = get_github_bot()
    owner: str = state["owner"]
    repo: str = state["repo"]
    number: int = int(state["issue"])
    is_pr: bool = state["is_pr"]
    content: str = state["content"]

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
            await bot.rest.issues.async_create_comment(
                owner=owner,
                repo=repo,
                issue_number=number,
                body=content,
            )
    except ActionTimeout:
        await comment.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        if e.response.status_code == 403:
            await comment.finish(
                UniMessage.text("权限不足，请尝试使用 /install 安装或刷新授权"),
                fallback=False,
            )
        logger.opt(exception=e).error(f"Failed while comment issue: {e}")
        await comment.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while comment issue: {e}")
        await comment.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    message = f"成功评论 {owner}/{repo}#{number}"
    result = await UniMessage.text(message).send(fallback=False)

    tag = (
        PullRequestTag(owner=owner, repo=repo, number=number, is_receive=False)
        if is_pr
        else IssueTag(owner=owner, repo=repo, number=number, is_receive=False)
    )
    await create_sent_message_tags(result, tag)
