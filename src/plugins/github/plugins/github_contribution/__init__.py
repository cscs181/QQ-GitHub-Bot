"""
@Author         : yanyongyu
@Date           : 2024-05-30 17:30:18
@LastEditors    : yanyongyu
@LastEditTime   : 2024-08-18 17:11:14
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from datetime import date, datetime

from nonebot import logger
from nonebot.plugin import PluginMetadata
from arclet.alconna import AllParam, namespace
from playwright.async_api import Error, TimeoutError
from nonebot.adapters.github import ActionFailed, GraphQLError, ActionTimeout
from nonebot_plugin_alconna import Args, Match, Alconna, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import TARGET_INFO
from src.plugins.github.utils import get_github_bot
from src.plugins.github.dependencies import AUTHORIZED_USER
from src.plugins.github.helpers import NO_GITHUB_EVENT, image_message
from src.plugins.github.libs.renderer import user_contribution_to_image

__plugin_meta__ = PluginMetadata(
    "GitHub 贡献查询", "查询 GitHub 贡献", "/contribution: 查看个人贡献"
)


CONTRIBUTION_QUERY: str = """
query ($from: DateTime, $to: DateTime) {
  viewer {
    login
    avatarUrl
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionLevel
            date
          }
        }
      }
    }
  }
}
"""

with namespace("github_contribution") as CONTRIBUTION_NAMESPACE:
    CONTRIBUTION_NAMESPACE.disable_builtin_options = {"help", "shortcut", "completion"}


contribution = on_alconna(
    Alconna("contribution", Args["year?", AllParam], namespace=CONTRIBUTION_NAMESPACE),
    use_cmd_start=True,
    aliases={"contribute", "contri", "贡献", "贡献查询", "tile"},
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
)


@contribution.handle()
async def handle_contribution(
    target_info: TARGET_INFO, user: AUTHORIZED_USER, year: Match[UniMessage]
):
    arg = year.result.extract_plain_text().strip() if year.available else ""

    from_date: date | None = None
    to_date: date | None = None
    if arg:
        try:
            selected_year = int(arg)
            if selected_year <= 0:
                raise ValueError
            from_date = date.min.replace(year=selected_year)
            to_date = date.max.replace(year=selected_year)
        except ValueError:
            await contribution.finish(
                UniMessage.text(
                    f"年份 {arg} 错误！请发送有效年份，例如：「/contribute 2024」"
                ),
                fallback=False,
            )

    bot = get_github_bot()

    try:
        async with bot.as_user(user.access_token):
            resp = await bot.async_graphql(
                query=CONTRIBUTION_QUERY,
                variables={
                    "from": (
                        from_date
                        and datetime.fromordinal(from_date.toordinal()).isoformat()
                    ),
                    "to": (
                        to_date
                        and datetime.fromordinal(to_date.toordinal()).isoformat()
                    ),
                },
            )
    except ActionTimeout:
        await contribution.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except ActionFailed as e:
        logger.opt(exception=e).error(f"Failed while get user contribution: {e}")
        await contribution.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except GraphQLError as e:
        logger.opt(exception=e).error(f"Failed while get user contribution: {e}")
        await contribution.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(f"Failed while get user contribution: {e}")
        await contribution.finish(
            UniMessage.text("未知错误发生，请尝试重试或联系管理员"), fallback=False
        )

    username = resp["viewer"]["login"]
    user_avatar = resp["viewer"]["avatarUrl"]
    collection = resp["viewer"]["contributionsCollection"]
    total_commit_contributions: int = collection["totalCommitContributions"]
    total_issue_contributions: int = collection["totalIssueContributions"]
    total_pull_request_contributions: int = collection["totalPullRequestContributions"]
    total_pull_request_review_contributions: int = collection[
        "totalPullRequestReviewContributions"
    ]
    calendar = collection["contributionCalendar"]
    total_contributions: int = calendar["totalContributions"]
    weeks: list[list[tuple[str, date]]] = [
        [
            (day["contributionLevel"], date.fromisoformat(day["date"]))
            for day in week["contributionDays"]
        ]
        for week in calendar["weeks"]
    ]

    try:
        img = await user_contribution_to_image(
            username,
            user_avatar,
            total_contributions,
            total_commit_contributions,
            total_issue_contributions,
            total_pull_request_contributions,
            total_pull_request_review_contributions,
            weeks,
        )
    except ActionTimeout:
        await contribution.finish(
            UniMessage.text("GitHub API 超时，请稍后再试"), fallback=False
        )
    except TimeoutError:
        await contribution.finish(
            UniMessage.text("生成图片超时！请稍后再试"), fallback=False
        )
    except Error:
        await contribution.finish(
            UniMessage.text("生成图片出错！请稍后再试"), fallback=False
        )
    except Exception as e:
        logger.opt(exception=e).error(
            f"Failed while generating contribution image: {e}"
        )
        await contribution.finish(
            UniMessage.text("生成图片出错！请稍后再试"), fallback=False
        )

    await (await image_message(img, target_info)).send(fallback=False)
