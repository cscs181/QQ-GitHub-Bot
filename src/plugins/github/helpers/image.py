"""Prepare media without changing delivery or unsupported-media errors."""

from nonebot_plugin_alconna import UniMessage

from src.providers.filehost import save_image
from src.providers.platform import TargetInfo
from src.providers.platform.targets import QQOfficialUserInfo, QQOfficialGroupInfo

QQOFFICIAL_IMAGE_MAX_SIZE = 2 * 1024 * 1024


async def image_message(image: bytes, target_info: TargetInfo) -> UniMessage:
    """QQ C2C/group multipart uploads are limited to 2 MiB; guilds are not."""
    if (
        isinstance(target_info, QQOfficialUserInfo | QQOfficialGroupInfo)
        and len(image) > QQOFFICIAL_IMAGE_MAX_SIZE
    ):
        return UniMessage.image(url=await save_image(image))
    return UniMessage.image(raw=image)
