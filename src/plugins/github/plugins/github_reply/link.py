"""
@Author         : yanyongyu
@Date           : 2021-03-26 14:31:37
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 15:26:29
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"


from arclet.alconna import AllParam
from nonebot_plugin_alconna import Args, Alconna, UniMessage, on_alconna

from src.plugins.github import config
from src.providers.platform import MESSAGE_INFO
from src.plugins.github.helpers import NO_GITHUB_EVENT
from src.plugins.github.dependencies import REPLY_TAG, OPTIONAL_REPLY_TAG
from src.plugins.github.cache.message_tag import (
    IssueTag,
    CommitTag,
    ReleaseTag,
    PullRequestTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import REPLY_NAMESPACE

link = on_alconna(
    Alconna("{:(link|链接)}", Args["text", AllParam, None], namespace=REPLY_NAMESPACE),
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=config.github_command_priority,
    block=True,
)


@link.handle()
async def handle_no_reply(tag: OPTIONAL_REPLY_TAG):
    if tag is None:
        await link.finish(
            UniMessage.text("请回复 GitHub 相关消息来获取链接"), fallback=False
        )


@link.handle()
async def handle_link(
    message_info: MESSAGE_INFO,
    tag: REPLY_TAG,
):
    await create_message_tag(
        message_info,
        tag.copy(update={"is_receive": True}),
    )

    url = f"https://github.com/{tag.owner}/{tag.repo}"
    match tag:
        case IssueTag():
            url += f"/issues/{tag.number}"
        case PullRequestTag():
            url += f"/pull/{tag.number}"
        case CommitTag():
            url += f"/commit/{tag.commit}"
        case ReleaseTag():
            url += f"/releases/tag/{tag.tag}"

    result = await UniMessage.text(url).send(fallback=False)

    tag = tag.copy(update={"is_receive": False})
    await create_sent_message_tags(result, tag)
