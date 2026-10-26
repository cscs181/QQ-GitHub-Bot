"""GitHub 搜索。"""

from nonebot import logger
from nonebot.typing import T_State
from nonebot.matcher import Matcher
from nonebot.adapters import Bot, Event
from nonebot_plugin_uninfo import Uninfo
from nonebot.plugin import PluginMetadata
from arclet.alconna import AllParam, namespace
from arclet.alconna.argv import set_namespace_argv_type
from nonebot.adapters.github import ActionFailed, ActionTimeout
from nonebot_plugin_alconna import (
    Args,
    Check,
    Alconna,
    Arparma,
    Subcommand,
    UniMessage,
    on_alconna,
)

from src.plugins.github import config
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.argv import PreservingMessageArgv
from src.plugins.github.dependencies import AUTHORIZED_USER, GITHUB_PUBLIC_CONTEXT
from src.plugins.github.dependencies.cancellation import wait_for_text, is_cancellation

__plugin_meta__ = PluginMetadata(
    "GitHub 搜索",
    "快速搜索 GitHub",
    "/search code: 搜索 GitHub 代码\n"
    "/search repo: 搜索 GitHub 仓库\n"
    "/search user: 搜索 GitHub 用户\n",
)

with namespace("github_search") as SEARCH_NAMESPACE:
    SEARCH_NAMESPACE.disable_builtin_options = {"help", "shortcut", "completion"}

set_namespace_argv_type(SEARCH_NAMESPACE.name, PreservingMessageArgv)

search_command = Alconna(
    "{command:search}",
    Args["query?", AllParam],
    Subcommand("code", Args["query?", AllParam]),
    Subcommand("repo", Args["query?", AllParam]),
    Subcommand("user", Args["query?", AllParam]),
    namespace=SEARCH_NAMESPACE,
)
search = on_alconna(
    search_command,
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
)
chinese_search = on_alconna(
    Alconna(
        "{command:(搜索代码|搜索仓库|搜索用户|搜索)}",
        Args["query?", AllParam],
        namespace=SEARCH_NAMESPACE,
    ),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
)


async def is_code_search(
    _event: Event, _bot: Bot, _state: T_State, result: Arparma
) -> bool:
    return "code" in result.subcommands or result.header["command"] == "搜索代码"


@search.handle(parameterless=(Check(is_code_search),))
@chinese_search.handle(parameterless=(Check(is_code_search),))
async def authorize_code_search(user: AUTHORIZED_USER):
    """Code search requires an authorized user because of GitHub rate limits."""


@search.handle()
@chinese_search.handle()
async def parse_query(
    matcher: Matcher, session: Uninfo, result: Arparma, state: T_State
):
    kind = next(
        (name for name in ("code", "repo", "user") if name in result.subcommands),
        {"搜索代码": "code", "搜索用户": "user"}.get(result.header["command"], "repo"),
    )
    content = (
        result.query(f"{kind}.query") if result.subcommands else result.query("query")
    )
    query = content.extract_plain_text().strip() if content is not None else ""
    subject = {"code": "内容", "repo": "仓库", "user": "用户"}[kind]
    if not query:
        await UniMessage.text(f"请发送想要搜索的{subject}").send(fallback=False)
    while True:
        if not query:
            query = await wait_for_text(session, matcher)
        if is_cancellation(query):
            await search.finish(UniMessage.text("已取消"), fallback=False)
        if query:
            break
        await UniMessage.text(
            f"搜索{subject}不能为空！\n请重新发送想要搜索的{subject}，"
            "例如：「nonebot」\n或发送「取消」以取消"
        ).send(fallback=False)
    state["search_kind"] = kind
    state["search_query"] = query


@search.handle()
@chinese_search.handle()
async def do_search(state: T_State, context: GITHUB_PUBLIC_CONTEXT):
    kind = state["search_kind"]
    query = state["search_query"]

    try:
        async with context() as bot:
            if kind == "code":
                code_result = (
                    await bot.rest.search.async_code(q=query, per_page=5)
                ).parsed_data
                total_count = code_result.total_count
                entries = [item.html_url for item in code_result.items]
            elif kind == "user":
                user_result = (
                    await bot.rest.search.async_users(q=query, per_page=5)
                ).parsed_data
                total_count = user_result.total_count
                entries = [
                    f"{item.html_url}\n{item.bio or '暂无描述'}"
                    for item in user_result.items
                ]
            else:
                repo_result = (
                    await bot.rest.search.async_repos(q=query, per_page=5)
                ).parsed_data
                total_count = repo_result.total_count
                entries = [
                    f"{item.html_url}\n{item.description or '无仓库描述'}"
                    for item in repo_result.items
                ]
    except ActionTimeout:
        await search.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        if e.response.status_code == 401:
            await search.finish(
                UniMessage.text("你的 GitHub 帐号授权已过期，请使用 /auth 进行刷新"),
                fallback=False,
            )
        if e.response.status_code in {403, 429}:
            await search.finish(
                UniMessage.text("GitHub API 调用次数超过限制，请稍后再试"),
                fallback=False,
            )
        logger.opt(exception=e).error(f"Failed while searching {kind}: {e}")
        await search.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while searching {kind}: {e}")
        await search.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    if not entries:
        await search.finish(
            UniMessage.text(
                f"未找到相关{ {'code': '代码', 'repo': '仓库', 'user': '用户'}[kind] }"
            ),
            fallback=False,
        )
    await search.finish(
        UniMessage.text(f"共计 {total_count} 个结果\n\n" + "\n\n".join(entries)),
        fallback=False,
    )
