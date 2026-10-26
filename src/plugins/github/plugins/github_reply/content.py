"""
@Author         : yanyongyu
@Date           : 2021-03-26 14:45:05
@LastEditors    : yanyongyu
@LastEditTime   : 2024-09-08 11:44:18
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re

from nonebot import logger
from nonebot.typing import T_State
from arclet.alconna import AllParam
from nonebot.adapters.github import ActionTimeout
from playwright.async_api import Error, TimeoutError
from nonebot_plugin_alconna import Args, Alconna, Arparma, UniMessage, on_alconna

from src.plugins.github import config
from src.plugins.github.libs.renderer import issue_to_image
from src.providers.platform import TARGET_INFO, MESSAGE_INFO
from src.plugins.github.helpers import NO_GITHUB_EVENT, image_message
from src.plugins.github.libs.github import ISSUE_REGEX, FULLREPO_REGEX
from src.plugins.github.dependencies import (
    ISSUE,
    OPTIONAL_REPLY_TAG,
    GITHUB_PUBLIC_CONTEXT,
)
from src.plugins.github.cache.message_tag import (
    IssueTag,
    PullRequestTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import REPLY_NAMESPACE

content = on_alconna(
    Alconna(
        "{:(content|内容)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@content.handle()
async def parse_arg(state: T_State, tag: OPTIONAL_REPLY_TAG, result: Arparma):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    # if arg is not empty, use arg as full_name
    if full_name := text:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}#{ISSUE_REGEX}$", full_name)):
            await content.finish(
                UniMessage.text(
                    "Issue 或 PR 信息错误！\n请重新发送要查看的 Issue 或 PR，"
                    "例如：「/content owner/repo#number」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["issue"] = matched["issue"]
    # user reply to a issue or pr
    elif isinstance(tag, IssueTag | PullRequestTag):
        state["owner"] = tag.owner
        state["repo"] = tag.repo
        state["issue"] = tag.number
        state["is_pr"] = isinstance(tag, PullRequestTag)
        state["from_tag"] = True
    else:
        await content.finish(
            UniMessage.text(
                "请发送要查看的 Issue 或 PR，例如：「/content owner/repo#number」"
            ),
            fallback=False,
        )


@content.handle()
async def check_issue(state: T_State, issue: ISSUE):
    state["issue_info"] = issue
    state["is_pr"] = bool(issue.pull_request)


@content.handle()
async def handle_content(
    state: T_State,
    target_info: TARGET_INFO,
    message_info: MESSAGE_INFO,
    context: GITHUB_PUBLIC_CONTEXT,
):
    owner: str = state["owner"]
    repo: str = state["repo"]
    number: int = int(state["issue"])
    is_pr: bool = state["is_pr"]
    issue_info: ISSUE = state["issue_info"]

    await create_message_tag(
        message_info,
        (
            PullRequestTag(owner=owner, repo=repo, number=number, is_receive=True)
            if is_pr
            else IssueTag(owner=owner, repo=repo, number=number, is_receive=True)
        ),
    )

    try:
        async with context() as bot:
            img = await issue_to_image(bot, issue_info)
    except ActionTimeout:
        await content.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except TimeoutError:
        await content.finish(
            UniMessage.text("生成图片超时！请稍后再试"), fallback=False
        )
    except Error:
        await content.finish(
            UniMessage.text("生成图片出错！请稍后再试"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while generating issue image: {e}")
        await content.finish(
            UniMessage.text("生成图片出错！请稍后再试"), fallback=False
        )

    result = await (await image_message(img, target_info)).send(fallback=False)

    tag = (
        PullRequestTag(owner=owner, repo=repo, number=number, is_receive=False)
        if is_pr
        else IssueTag(owner=owner, repo=repo, number=number, is_receive=False)
    )
    await create_sent_message_tags(result, tag)
