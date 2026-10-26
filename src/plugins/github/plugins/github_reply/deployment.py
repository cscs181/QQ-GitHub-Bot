"""
@Author         : yanyongyu
@Date           : 2023-11-28 11:04:29
@LastEditors    : yanyongyu
@LastEditTime   : 2024-09-08 11:44:27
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
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.libs.github import FULLREPO_REGEX
from src.plugins.github.cache.message_tag import (
    RepoTag,
    create_message_tag,
    create_sent_message_tags,
)
from src.plugins.github.dependencies import (
    REPOSITORY,
    OPTIONAL_REPLY_TAG,
    GITHUB_PUBLIC_CONTEXT,
    bypass_key,
)

from . import REPLY_NAMESPACE

deployment = on_alconna(
    Alconna(
        "{:(deployment|部署|部署记录)}",
        Args["text", AllParam, None],
        namespace=REPLY_NAMESPACE,
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@deployment.handle()
async def parse_arg(state: T_State, tag: OPTIONAL_REPLY_TAG, result: Arparma):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    # if arg is not empty, use arg as full_name
    if full_name := text:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}$", full_name)):
            await deployment.finish(
                UniMessage.text(
                    f"仓库名 {full_name} 错误！\n请重新发送正确的仓库名，"
                    "例如：「/deployment owner/repo」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
    elif tag:
        state["owner"] = tag.owner
        state["repo"] = tag.repo
        state["from_tag"] = True
    else:
        await deployment.finish(
            UniMessage.text(
                "请发送要查看部署的仓库全名，例如：「/deployment owner/repo」"
            ),
            fallback=False,
        )


@deployment.handle(parameterless=(bypass_key("from_tag"),))
async def check_repo(repo: REPOSITORY): ...


@deployment.handle()
async def handle_content(
    state: T_State,
    message_info: MESSAGE_INFO,
    context: GITHUB_PUBLIC_CONTEXT,
):
    owner: str = state["owner"]
    repo: str = state["repo"]

    await create_message_tag(
        message_info, RepoTag(owner=owner, repo=repo, is_receive=True)
    )

    try:
        async with context() as bot:
            resp = await bot.rest.repos.async_list_deployments(
                owner=owner,
                repo=repo,
                sha=UNSET,
                ref=UNSET,
                task=UNSET,
                environment=UNSET,
                per_page=3,
            )
            result = resp.parsed_data
    except ActionTimeout:
        await deployment.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        logger.opt(exception=e).error(f"Failed while getting repo readme: {e}")
        await deployment.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while getting repo readme: {e}")
        await deployment.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    if not result:
        msg = "该仓库没有部署记录"
    else:
        msg = "\n\n".join(
            f"Deploy ID: {d.id}"
            + f"\nDeployed to {d.environment}"
            + (f" by {d.creator.login}" if d.creator else "")
            + f"\n创建于 {d.created_at.isoformat()}"
            + (
                f"\n更新于 {d.updated_at.isoformat()}"
                if d.updated_at != d.created_at
                else ""
            )
            for d in result
        )

    result = await UniMessage.text(msg).send(fallback=False)

    tag = RepoTag(owner=owner, repo=repo, is_receive=False)
    await create_sent_message_tags(result, tag)
