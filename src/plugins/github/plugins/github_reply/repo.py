"""
@Author         : yanyongyu
@Date           : 2022-10-21 01:30:44
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 15:59:03
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re

from nonebot.typing import T_State
from arclet.alconna import AllParam
from nonebot_plugin_alconna import Args, Alconna, Arparma, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import MESSAGE_INFO
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.libs.github import FULLREPO_REGEX
from src.plugins.github.dependencies import REPOSITORY, OPTIONAL_REPLY_TAG, bypass_key
from src.plugins.github.cache.message_tag import (
    RepoTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import REPLY_NAMESPACE

repo = on_alconna(
    Alconna("{:(repo|仓库)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@repo.handle()
async def parse_arg(state: T_State, tag: OPTIONAL_REPLY_TAG, result: Arparma):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    # if arg is not empty, use arg as full_name
    if full_name := text:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}$", full_name)):
            await repo.finish(
                UniMessage.text(
                    f"仓库名 {full_name} 错误！\n请重新发送正确的仓库名，"
                    "例如：「/repo owner/repo」"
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
        await repo.finish(
            UniMessage.text("请发送要查看的仓库全名，例如：「/repo owner/repo」"),
            fallback=False,
        )


@repo.handle(parameterless=(bypass_key("from_tag"),))
async def check_repo(repo: REPOSITORY): ...


@repo.handle()
async def handle_content(
    state: T_State,
    message_info: MESSAGE_INFO,
):
    owner: str = state["owner"]
    repo_name: str = state["repo"]

    await create_message_tag(
        message_info, RepoTag(owner=owner, repo=repo_name, is_receive=True)
    )

    message = f"https://github.com/{owner}/{repo_name}"
    result = await UniMessage.text(message).send(fallback=False)

    tag = RepoTag(owner=owner, repo=repo_name, is_receive=False)
    await create_sent_message_tags(result, tag)
