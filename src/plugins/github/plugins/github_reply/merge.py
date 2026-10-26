"""
@Author         : yanyongyu
@Date           : 2023-04-04 18:54:22
@LastEditors    : yanyongyu
@LastEditTime   : 2024-05-16 00:36:30
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re
from typing import Literal

from nonebot import logger
from githubkit.utils import UNSET
from nonebot.typing import T_State
from arclet.alconna import AllParam
from nonebot.exception import MatcherException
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

MERGE_METHODS: dict[str, Literal["merge", "squash", "rebase"]] = {
    "merge": "merge",
    "squash": "squash",
    "rebase": "rebase",
    "合并": "merge",
    "压缩合并": "squash",
    "变基合并": "rebase",
}


merge = on_alconna(
    # Aliases rewrite the header, so capture the actual merge method.
    Alconna(
        "{method:merge|squash|rebase|合并|压缩合并|变基合并}",
        Args["text", AllParam, None],
        namespace=REPLY_NAMESPACE,
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@merge.handle()
async def parse_arg(
    state: T_State,
    user: AUTHORIZED_USER,  # command need auth
    tag: OPTIONAL_REPLY_TAG,
    result: Arparma,
):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    cmd: str = result.header["method"]

    state["cmd"] = cmd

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
            await merge.finish(
                UniMessage.text(
                    "PR 信息错误！\n请重新发送要合并的 PR，"
                    f"例如：「/{cmd} owner/repo#number」"
                    f"或者「/{cmd} owner/repo#number title」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["issue"] = matched["issue"]
        state["content"] = args[1].strip() if len(args) == 2 else None
    else:
        await merge.finish(
            UniMessage.text(
                "请发送要合并的 PR，例如："
                f"「/{cmd} owner/repo#number」或者「/{cmd} owner/repo#number title」"
            ),
            fallback=False,
        )


@merge.handle(parameterless=(bypass_key("from_tag"),))
async def check_issue(state: T_State, issue: ISSUE):
    cmd = state["cmd"]
    if not issue.pull_request:
        await merge.finish(
            UniMessage.text(
                "该 issue 不是 PR！\n请重新发送要合并的 PR，"
                f"例如：「/{cmd} owner/repo#number」"
                f"或者「/{cmd} owner/repo#number title」"
            ),
            fallback=False,
        )


@merge.handle()
async def handle_merge(
    state: T_State,
    message_info: MESSAGE_INFO,
    user: AUTHORIZED_USER,
):
    bot = get_github_bot()
    cmd: str = state["cmd"]
    owner: str = state["owner"]
    repo: str = state["repo"]
    number: int = int(state["issue"])
    content: str | None = state["content"]

    await create_message_tag(
        message_info,
        PullRequestTag(owner=owner, repo=repo, number=number, is_receive=True),
    )

    async with bot.as_user(user.access_token):
        try:
            pull_request = await bot.rest.pulls.async_get(
                owner=owner, repo=repo, pull_number=number
            )
            mergeable = pull_request.parsed_data.mergeable
        except ActionTimeout:
            await merge.finish(
                UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
            )
        except ActionFailed as e:
            if e.response.status_code == 404:
                await merge.finish(
                    UniMessage.text(f"未找到 {owner}/{repo}#{number} 对应的 PR"),
                    fallback=False,
                )
            logger.opt(exception=e).error(f"Failed while merge pr: {e}")
            await merge.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )
        except Exception as e:
            logger.opt(exception=e).error(f"Failed while merge pr: {e}")
            await merge.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )

        if mergeable is None:
            await merge.finish(
                UniMessage.text(
                    f"GitHub 正在检查 PR {owner}/{repo}#{number} 是否可合并，请稍后再试"
                ),
                fallback=False,
            )
        elif mergeable is not True:
            await merge.finish(
                UniMessage.text(f"PR {owner}/{repo}#{number} 当前无法合并"),
                fallback=False,
            )

        try:
            await bot.rest.pulls.async_check_if_merged(
                owner=owner, repo=repo, pull_number=number
            )
            await merge.finish(
                UniMessage.text(f"PR {owner}/{repo}#{number} 已经合并"), fallback=False
            )
        except MatcherException:
            raise
        except ActionTimeout:
            await merge.finish(
                UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
            )
        except ActionFailed as e:
            if e.response.status_code != 404:
                logger.opt(exception=e).error(f"Failed while merge pr: {e}")
                await merge.finish(
                    UniMessage.text("未知错误发生，请尝试重试或联系管理员"),
                    fallback=False,
                )
        except Exception as e:
            logger.opt(exception=e).error(f"Failed while merge pr: {e}")
            await merge.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )

        try:
            await bot.rest.pulls.async_merge(
                owner=owner,
                repo=repo,
                pull_number=number,
                merge_method=MERGE_METHODS[cmd],
                commit_title=content or UNSET,
            )
        except ActionTimeout:
            await merge.finish(
                UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
            )
        except ActionFailed as e:
            if e.response.status_code == 403:
                await merge.finish(
                    UniMessage.text("权限不足，请尝试使用 /install 安装或刷新授权"),
                    fallback=False,
                )
            elif e.response.status_code == 404:
                await merge.finish(
                    UniMessage.text(f"未找到 {owner}/{repo}#{number} 对应的 PR"),
                    fallback=False,
                )
            elif e.response.status_code == 405:
                await merge.finish(
                    UniMessage.text(f"合并 {owner}/{repo}#{number} 请求不允许"),
                    fallback=False,
                )
            # status code 409 not processed
            logger.opt(exception=e).error(f"Failed while merge pr: {e}")
            await merge.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )
        except Exception as e:
            logger.opt(exception=e).error(f"Failed while merge pr: {e}")
            await merge.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )

    message = f"成功合并了 PR {owner}/{repo}#{number}"
    result = await UniMessage.text(message).send(fallback=False)

    tag = PullRequestTag(owner=owner, repo=repo, number=number, is_receive=False)
    await create_sent_message_tags(result, tag)
