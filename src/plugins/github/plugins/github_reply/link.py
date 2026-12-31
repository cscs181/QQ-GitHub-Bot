"""
@Author         : yanyongyu
@Date           : 2021-03-26 14:31:37
@LastEditors    : yanyongyu
@LastEditTime   : 2023-12-11 15:26:29
@Description    : None
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"


from nonebot_plugin_alconna import UniMessage

from src.providers.platform import MESSAGE_INFO
from src.plugins.github.dependencies import REPLY_TAG, OPTIONAL_REPLY_TAG
from src.plugins.github.cache.message_tag import (
    IssueTag,
    CommitTag,
    ReleaseTag,
    PullRequestTag,
    create_message_tag,
    create_sent_message_tags,
)

from . import on_reply_command

link = on_reply_command("{:(link|链接)}")


@link.handle()
async def handle_no_reply(tag: OPTIONAL_REPLY_TAG):
    if tag is None:
        await link.finish("请回复 GitHub 相关消息来获取链接")


@link.handle()
async def handle_link(
    message_info: MESSAGE_INFO,
    tag: REPLY_TAG,
):
    await create_message_tag(
        message_info,
        tag.model_copy(update={"is_receive": True}),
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
    await create_sent_message_tags(result, tag)
