"""
@Author         : yanyongyu
@Date           : 2022-11-07 08:35:10
@LastEditors    : yanyongyu
@LastEditTime   : 2024-06-02 16:52:21
@Description    : Webhook dependencies
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from datetime import timedelta
from typing import Generic, TypeVar, Annotated, TypeAlias

from nonebot.params import Depends
from nonebot.matcher import Matcher
from nonebot.adapters.github import Event
from nonebot_plugin_alconna import UniMessage
from nonebot.adapters.github.utils import get_attr_or_item
from nonebot.adapters.qq.exception import ActionFailed as QQOfficialActionFailed

from src.providers.redis import redis_client
from src.plugins.github.models import Subscription
from src.plugins.github.helpers import image_message
from src.plugins.github.cache.message_tag import Tag, create_sent_message_tags
from src.providers.platform import TargetInfo, get_target_bot, get_delivery_target

T = TypeVar("T", bound=Event)

SEND_INTERVAL = 0.5
THROTTLE_KEY = "cache:github:webhooks:throttle:{identifier}"


async def get_event_info(
    event: Event, matcher: Matcher
) -> tuple[str, str, str, str | None]:
    repository = get_attr_or_item(event.payload, "repository")
    full_name = get_attr_or_item(repository, "full_name")
    if not repository or not full_name:
        await matcher.finish()
    owner, repo = full_name.split("/", 1)
    action = get_attr_or_item(event.payload, "action")
    if not all((owner, repo, event.name)):
        await matcher.finish()
    return owner, repo, event.name, action


EVENT_INFO: TypeAlias = Annotated[
    tuple[str, str, str, str | None], Depends(get_event_info)
]


async def list_subscribers(event_info: EVENT_INFO) -> list[Subscription]:
    owner, repo, event_name, action = event_info
    return await Subscription.list_subscribers(owner, repo, event_name, action)


SUBSCRIBERS: TypeAlias = Annotated[list[Subscription], Depends(list_subscribers)]


async def send_subscriber_text(target_info: TargetInfo, text: str, tag: Tag) -> None:
    bot = await get_target_bot(target_info)
    target = get_delivery_target(target_info)
    try:
        receipt = await UniMessage.text(text).send(
            target=target, bot=bot, fallback=False
        )
    except QQOfficialActionFailed as e:
        if e.code in (304045, 304046, 304047, 304048, 304049, 304050):
            return
        raise
    await create_sent_message_tags(receipt, tag)


async def send_subscriber_image(
    target_info: TargetInfo, image: bytes, tag: Tag
) -> None:
    bot = await get_target_bot(target_info)
    target = get_delivery_target(target_info)
    try:
        receipt = await (await image_message(image, target_info)).send(
            target=target, bot=bot, fallback=False
        )
    except QQOfficialActionFailed as e:
        if e.code in (304045, 304046, 304047, 304048, 304049, 304050):
            return
        raise
    await create_sent_message_tags(receipt, tag)


async def send_subscriber_image_url(
    target_info: TargetInfo, image: str, tag: Tag
) -> None:
    bot = await get_target_bot(target_info)
    target = get_delivery_target(target_info)
    try:
        receipt = await UniMessage.image(url=image).send(
            target=target, bot=bot, fallback=False
        )
    except QQOfficialActionFailed as e:
        if e.code in (304045, 304046, 304047, 304048, 304049, 304050):
            return
        raise
    await create_sent_message_tags(receipt, tag)


class Throttle(Generic[T]):
    def __init__(
        self,
        event_type: tuple[type[T], ...],
        expire: timedelta,
    ):
        self.event_type = event_type
        self.expire = expire

    @classmethod
    def get_key(cls, event: Event) -> str:
        username: str = get_attr_or_item(
            get_attr_or_item(event.payload, "sender"), "login"
        )
        action: str | None = get_attr_or_item(event.payload, "action")
        event_type: str = event.name + (f"/{action}" if action else "")
        repository = get_attr_or_item(event.payload, "repository")
        repo_name = repository and get_attr_or_item(repository, "full_name")
        identifier = f"{username}:{event_type}" + (f":{repo_name}" if repo_name else "")
        return THROTTLE_KEY.format(identifier=identifier)

    async def __call__(self, event: Event, matcher: Matcher):
        # do nothing to other event
        if not isinstance(event, self.event_type):
            return

        # check exists identity
        key = self.get_key(event)
        exists = await redis_client.get(key)
        if exists is not None:
            matcher.skip()
        else:
            await redis_client.set(key, 1, ex=self.expire)
