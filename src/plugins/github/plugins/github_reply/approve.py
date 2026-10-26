"""
@Author         : yanyongyu
@Date           : 2022-10-21 07:08:12
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 18:06:16
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re

from nonebot import logger
from githubkit.utils import UNSET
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
    PullRequestTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import REPLY_NAMESPACE

approve = on_alconna(
    Alconna(
        "{:(approve|批准)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@approve.handle()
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
    if isinstance(tag, PullRequestTag):
        state["owner"] = tag.owner
        state["repo"] = tag.repo
        state["issue"] = tag.number
        state["content"] = text
        state["from_tag"] = True
    # user send both issue and content
    elif args:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}#{ISSUE_REGEX}$", args[0])):
            await approve.finish(
                UniMessage.text(
                    "PR 信息错误！\n请重新发送要批准的 PR，"
                    "例如：「/approve owner/repo#number」或者"
                    "「/approve owner/repo#number LGTM」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["issue"] = matched["issue"]
        state["content"] = args[1].strip() if len(args) == 2 else None
    else:
        await approve.finish(
            UniMessage.text(
                "请发送要批准的 PR，例如："
                "「/approve owner/repo#number」或者「/approve owner/repo#number LGTM」"
            ),
            fallback=False,
        )


@approve.handle(parameterless=(bypass_key("from_tag"),))
async def check_issue(state: T_State, issue: ISSUE):
    if not issue.pull_request:
        await approve.finish(
            UniMessage.text(
                "该 issue 不是 PR！\n请重新发送要批准的 PR，"
                "例如：「/approve owner/repo#number」或者"
                "「/approve owner/repo#number LGTM」"
            ),
            fallback=False,
        )


@approve.handle()
async def handle_approve(
    state: T_State,
    message_info: MESSAGE_INFO,
    user: AUTHORIZED_USER,
):
    bot = get_github_bot()
    owner: str = state["owner"]
    repo: str = state["repo"]
    number: int = int(state["issue"])
    content: str = state["content"]

    await create_message_tag(
        message_info,
        PullRequestTag(owner=owner, repo=repo, number=number, is_receive=True),
    )

    try:
        async with bot.as_user(user.access_token):
            await bot.rest.pulls.async_create_review(
                owner=owner,
                repo=repo,
                pull_number=number,
                event="APPROVE",
                body=content or UNSET,
            )
    except ActionTimeout:
        await approve.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        if e.response.status_code == 403:
            await approve.finish(
                UniMessage.text("权限不足，请尝试使用 /install 安装或刷新授权"),
                fallback=False,
            )
        elif e.response.status_code == 404:
            await approve.finish(
                UniMessage.text("批准 PR 失败，可能是因为 PR 已经被合并或关闭"),
                fallback=False,
            )
        elif e.response.status_code == 422:
            await approve.finish(
                UniMessage.text("批准 PR 失败，可能是因为不能批准自己的 PR"),
                fallback=False,
            )
        logger.opt(exception=e).error(f"Failed while approve pr: {e}")
        await approve.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while approve pr: {e}")
        await approve.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    message = f"成功批准了 PR {owner}/{repo}#{number}"
    result = await UniMessage.text(message).send(fallback=False)

    tag = PullRequestTag(owner=owner, repo=repo, number=number, is_receive=False)
    await create_sent_message_tags(result, tag)
