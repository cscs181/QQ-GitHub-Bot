"""
@Author         : yanyongyu
@Date           : 2022-10-18 03:18:14
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 15:59:12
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
from src.plugins.github.libs.github import FULLREPO_REGEX
from src.plugins.github.cache.message_tag import (
    RepoTag,
    create_message_tag,
    create_sent_message_tags,
)
from src.plugins.github.dependencies import (
    REPOSITORY,
    AUTHORIZED_USER,
    OPTIONAL_REPLY_TAG,
    bypass_key,
)

from . import REPLY_NAMESPACE

star = on_alconna(
    Alconna("star", Args["text", AllParam, None], namespace=REPLY_NAMESPACE),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@star.handle()
async def parse_arg(
    state: T_State,
    user: AUTHORIZED_USER,  # command need auth
    tag: OPTIONAL_REPLY_TAG,
    result: Arparma,
):
    argument: UniMessage | None = result.query("text")
    text = argument.extract_plain_text().strip() if argument is not None else ""
    # if arg is not empty, use arg as full_name
    if full_name := text:
        if not (matched := re.match(rf"^{FULLREPO_REGEX}$", full_name)):
            await star.finish(
                UniMessage.text(
                    f"仓库名 {full_name} 错误！\n请重新发送正确的仓库名，"
                    "例如：「/star owner/repo」"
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
        await star.finish(
            UniMessage.text("请发送正确的仓库名，例如：「/star owner/repo」"),
            fallback=False,
        )


@star.handle(parameterless=(bypass_key("from_tag"),))
async def check_repo(repo: REPOSITORY): ...


@star.handle()
async def handle_star(
    state: T_State,
    message_info: MESSAGE_INFO,
    user: AUTHORIZED_USER,
):
    bot = get_github_bot()
    owner = state["owner"]
    repo = state["repo"]

    await create_message_tag(
        message_info, RepoTag(owner=owner, repo=repo, is_receive=True)
    )

    async with bot.as_user(user.access_token):
        # check starred
        message: str | None = None
        try:
            await bot.rest.activity.async_check_repo_is_starred_by_authenticated_user(
                owner=owner, repo=repo
            )
            message = f"你已经为 {owner}/{repo} 点过 star 了"
        except ActionTimeout:
            await star.finish(
                UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
            )
        except ActionFailed as e:
            if e.response.status_code == 401:
                await star.finish(
                    UniMessage.text(
                        "你的 GitHub 帐号授权已过期，请使用 /auth 进行刷新"
                    ),
                    fallback=False,
                )
            elif e.response.status_code == 403:
                await star.finish(
                    UniMessage.text("权限不足，请尝试使用 /auth 刷新授权"),
                    fallback=False,
                )
            elif e.response.status_code != 404:
                logger.opt(exception=e).error(
                    f"Failed while checking repo in star: {e}"
                )
                await star.finish(
                    UniMessage.text("未知错误发生，请尝试重试或联系管理员"),
                    fallback=False,
                )
        except Exception as e:
            logger.opt(exception=e).error(f"Failed while checking repo in star: {e}")
            await star.finish(
                UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
            )

        if message is None:
            try:
                await bot.rest.activity.async_star_repo_for_authenticated_user(
                    owner=owner, repo=repo
                )
                message = f"成功为 {owner}/{repo} star"
            except ActionTimeout:
                await star.finish(
                    UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
                )
            except ActionFailed as e:
                if e.response.status_code == 403:
                    await star.finish(
                        UniMessage.text(f"权限不足，{owner}/{repo} 未安装 APP"),
                        fallback=False,
                    )
                elif e.response.status_code == 404:
                    await star.finish(
                        UniMessage.text(f"仓库 {owner}/{repo} 不存在"), fallback=False
                    )
                logger.opt(exception=e).error(
                    f"Failed while checking repo in star: {e}"
                )
                await star.finish(
                    UniMessage.text("未知错误发生，请尝试重试或联系管理员"),
                    fallback=False,
                )
            except Exception as e:
                logger.opt(exception=e).error(
                    f"Failed while checking repo in star: {e}"
                )
                await star.finish(
                    UniMessage.text("未知错误发生，请尝试重试或联系管理员"),
                    fallback=False,
                )

    result = await UniMessage.text(message).send(fallback=False)

    tag = RepoTag(owner=owner, repo=repo, is_receive=False)
    await create_sent_message_tags(result, tag)
