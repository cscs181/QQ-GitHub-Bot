"""About plugin."""

from nonebot.plugin import PluginMetadata
from nonebot_plugin_alconna import Alconna, UniMessage, on_alconna

from src.providers.platform import TARGET_INFO, MESSAGE_INFO
from src.plugins.github.libs.opengraph import get_opengraph_image
from src.plugins.github.helpers import NO_GITHUB_EVENT, image_message
from src.plugins.github.cache.message_tag import (
    RepoTag,
    create_message_tag,
    create_sent_message_tags,
)

__plugin_meta__ = PluginMetadata(
    "关于",
    "获取关于本机器人的信息",
    "使用 /about 命令获取关于本机器人的信息",
)

OWNER = "cscs181"
REPO = "QQ-GitHub-Bot"
HOMEPAGE = f"https://github.com/{OWNER}/{REPO}"

about = on_alconna(
    Alconna("about"),
    aliases={"关于"},
    use_cmd_start=True,
    rule=NO_GITHUB_EVENT,
    priority=10,
    block=True,
)


@about.handle()
async def handle_about(target_info: TARGET_INFO, message_info: MESSAGE_INFO):
    await create_message_tag(
        message_info, RepoTag(owner=OWNER, repo=REPO, is_receive=True)
    )
    tag = RepoTag(owner=OWNER, repo=REPO, is_receive=False)
    if image := await get_opengraph_image(tag):
        receipt = await (await image_message(image, target_info)).send(fallback=False)
    else:
        receipt = await UniMessage.text(HOMEPAGE).send(fallback=False)
    await create_sent_message_tags(receipt, tag)


from . import apis as apis
