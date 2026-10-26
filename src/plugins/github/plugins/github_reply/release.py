"""
@Author         : yanyongyu
@Date           : 2023-11-27 13:46:17
@LastEditors    : yanyongyu
@LastEditTime   : 2024-09-08 11:45:06
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

import re
import secrets

from nonebot import logger
from nonebot.typing import T_State
from arclet.alconna import AllParam
from nonebot.adapters.github import ActionFailed, ActionTimeout
from nonebot_plugin_alconna import Args, Alconna, Arparma, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import MESSAGE_INFO
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.libs.github import FULLREPO_REGEX
from src.plugins.github.cache.message_tag import (
    ReleaseTag,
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

release = on_alconna(
    Alconna(
        "{:(release|发布)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@release.handle()
async def parse_arg(
    state: T_State,
    tag: OPTIONAL_REPLY_TAG,
    result: Arparma,
):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    args = text.split(maxsplit=1)
    # user send both repo and tag or send repo only
    if len(args) == 2 or (args and ("/" in args[0] or tag is None)):
        if not (matched := re.match(rf"^{FULLREPO_REGEX}$", args[0])):
            await release.finish(
                UniMessage.text(
                    f"仓库名 {args[0]} 错误！\n请重新发送正确的仓库名，"
                    "例如：「/release owner/repo」或者「/release owner/repo tag」"
                ),
                fallback=False,
            )
        state["owner"] = matched["owner"]
        state["repo"] = matched["repo"]
        state["target_tag"] = args[1] if len(args) == 2 else None
    elif tag:
        state["owner"] = tag.owner
        state["repo"] = tag.repo
        state["target_tag"] = (
            args[0] if args else (tag.tag if isinstance(tag, ReleaseTag) else None)
        )
        state["from_tag"] = True
    else:
        await release.finish(
            UniMessage.text(
                "请发送要查看发布的仓库全名，例如："
                "「/release owner/repo」或者「/release owner/repo tag」"
            ),
            fallback=False,
        )


@release.handle(parameterless=(bypass_key("from_tag"),))
async def check_repo(repo: REPOSITORY): ...


@release.handle()
async def handle_content(
    state: T_State,
    message_info: MESSAGE_INFO,
    context: GITHUB_PUBLIC_CONTEXT,
):
    owner: str = state["owner"]
    repo: str = state["repo"]
    target_tag: str | None = state["target_tag"]

    try:
        async with context() as bot:
            if target_tag:
                resp = await bot.rest.repos.async_get_release_by_tag(
                    owner=owner, repo=repo, tag=target_tag
                )
            else:
                resp = await bot.rest.repos.async_get_latest_release(
                    owner=owner, repo=repo
                )
            release_data = resp.parsed_data
    except ActionTimeout:
        await release.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        if e.response.status_code == 404:
            if target_tag:
                await release.finish(
                    UniMessage.text(f"找不到 {owner}/{repo} 的 {target_tag} 发布"),
                    fallback=False,
                )
            else:
                await release.finish(
                    UniMessage.text(f"找不到 {owner}/{repo} 的最新发布"), fallback=False
                )
        logger.opt(exception=e).error(f"Failed while getting repo release: {e}")
        await release.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while getting repo release: {e}")
        await release.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    await create_message_tag(
        message_info,
        ReleaseTag(
            owner=owner,
            repo=repo,
            tag=release_data.tag_name,
            is_receive=True,
        ),
    )

    image_url = (
        f"https://opengraph.githubassets.com/{secrets.token_urlsafe(16)}/"
        f"{owner}/{repo}/releases/tag/{release_data.tag_name}"
    )
    result = await UniMessage.image(url=image_url).send(fallback=False)

    tag = ReleaseTag(
        owner=owner, repo=repo, tag=release_data.tag_name, is_receive=False
    )
    await create_sent_message_tags(result, tag)
