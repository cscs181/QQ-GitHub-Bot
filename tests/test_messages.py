import pytest
import nonebot


async def test_reply_tags_do_not_cross_accounts_or_conversations(message_cache):
    from nonebot_plugin_alconna import Target
    from nonebot.adapters.onebot.v11 import Bot, Adapter

    from src.providers.platform import MessageInfo
    from src.plugins.github.cache.message_tag import (
        IssueTag,
        get_message_tag,
        message_tag_key,
        create_message_tag,
    )

    bot = Bot(nonebot.get_adapter(Adapter), "1001")
    other_bot = Bot(nonebot.get_adapter(Adapter), "1002")
    original = MessageInfo.from_target(Target("100", scope="QQClient"), bot, "90001")
    other_scene = MessageInfo.from_target(Target("101", scope="QQClient"), bot, "90001")
    other_account = MessageInfo.from_target(
        Target("100", scope="QQClient"), other_bot, "90001"
    )
    tag = IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False)
    try:
        await create_message_tag(original, tag)
        assert await get_message_tag(original) == tag
        assert await get_message_tag(other_scene) is None
        assert await get_message_tag(other_account) is None
    finally:
        await message_cache.delete(message_tag_key(original))


async def test_every_message_in_split_receipt_can_be_replied_to(message_cache):
    from nonebot.adapters.onebot.v11 import Bot, Adapter
    from nonebot_plugin_alconna import Target, UniMessage
    from nonebot_plugin_alconna.uniseg import Receipt, get_exporter

    from src.providers.platform import MessageInfo
    from src.plugins.github.cache.message_tag import (
        IssueTag,
        get_message_tag,
        message_tag_key,
        create_sent_message_tags,
    )

    bot = Bot(nonebot.get_adapter(Adapter), "1001")
    target = Target("100", scope="QQClient", adapter="OneBot V11", self_id="1001")
    exporter = get_exporter(bot)
    assert exporter is not None
    receipt = Receipt(
        bot,
        target,
        exporter,
        [{"message_id": 90002}, {"message_id": 90003}],
        UniMessage,
    )
    received = IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=True)
    sent = IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False)
    messages = [MessageInfo.from_target(target, bot, mid) for mid in ("90002", "90003")]
    try:
        await create_sent_message_tags(receipt, received)
        assert received.is_receive
        assert [await get_message_tag(message) for message in messages] == [sent, sent]
    finally:
        await message_cache.delete(*(message_tag_key(message) for message in messages))


async def test_webhook_send_uses_pinned_bot_and_caches_actual_receipt(
    app, message_cache, monkeypatch
):
    from nonebot.adapters.onebot.v11 import Bot, Adapter, Message

    from src.plugins.github.models import Subscription
    from src.plugins.github.webhooks import _dependencies as delivery
    from src.providers.platform.targets import TargetType, QQGroupInfo
    from src.providers.platform import MessageInfo, TargetRoute, get_delivery_target
    from src.plugins.github.cache.message_tag import (
        IssueTag,
        get_message_tag,
        message_tag_key,
    )

    info = QQGroupInfo(type=TargetType.QQ_GROUP, qq_group_id=100)
    info.route = TargetRoute(
        id="100", self_id="1001", adapter="OneBot V11", scope="QQClient"
    )
    tag = IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False)
    async with app.test_api() as ctx:
        bot = ctx.create_bot(
            base=Bot,
            adapter=nonebot.get_adapter(Adapter),
            self_id="1001",
            auto_connect=False,
        )
        from src.providers import platform

        monkeypatch.setattr(platform, "get_bots", lambda: {"1001": bot})
        ctx.should_call_api(
            "send_msg",
            {
                "message_type": "group",
                "group_id": 100,
                "message": Message("issue opened"),
            },
            result={"message_id": 90004},
        )
        monkeypatch.setattr(delivery, "SEND_INTERVAL", 0)
        subscribers = [
            Subscription(
                subscriber=info.model_dump(),
                route={**info.route.model_dump(), "self_id": bot_id},
            )
            for bot_id in ("offline", "1001")
        ]
        await delivery.notify_subscribers(subscribers, "issue opened", tag)
        message = MessageInfo.from_target(get_delivery_target(info), bot, "90004")
        try:
            assert await get_message_tag(message) == tag
        finally:
            await message_cache.delete(message_tag_key(message))


@pytest.mark.parametrize("supports_image", [True, False])
async def test_telegram_webhook_keeps_forum_route_and_reply_tag(
    monkeypatch, message_cache, supports_image
):
    from nonebot_plugin_alconna import Target
    from nonebot_plugin_uninfo import SceneType
    from nonebot.adapters.telegram import Bot, Adapter
    from nonebot.adapters.telegram.config import BotConfig
    from nonebot_plugin_alconna.uniseg import Image, get_exporter

    from src.providers import platform
    from src.providers.platform import MessageInfo, TargetRoute
    from src.providers.platform.targets import TargetType, PlatformGroupInfo
    from src.plugins.github.webhooks._dependencies import send_subscriber_message
    from src.plugins.github.cache.message_tag import (
        IssueTag,
        get_message_tag,
        message_tag_key,
    )

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1001", config=BotConfig(token="1001:migration-test"))
    target = Target(
        "-100123",
        scope="Telegram",
        adapter="Telegram",
        self_id="1001",
        extra={"message_thread_id": 77},
    )
    info = PlatformGroupInfo(
        type=TargetType.PLATFORM_GROUP,
        scope="Telegram",
        platform=None,
        bot_id="1001",
        scene_type=SceneType.CHANNEL_TEXT,
        scene_id="77",
        parent_id="-100123",
    )
    info.route = TargetRoute.from_target(target, self_id="1001", adapter="Telegram")
    monkeypatch.setattr(platform, "get_bots", lambda: {"1001": bot})
    if not supports_image:
        exporter = get_exporter(bot)
        assert exporter is not None
        monkeypatch.delitem(exporter._mapping, Image)
    calls = []

    async def wire(current, api, **data):
        calls.append((api, data))
        return {
            "message_id": 90005,
            "date": 1700000000,
            "chat": {"id": -100123, "type": "supergroup", "title": "Test"},
            "message_thread_id": 77,
        }

    monkeypatch.setattr(adapter, "_call_api", wire)
    tag = IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False)
    message = MessageInfo.from_target(target, bot, "90005")
    try:
        await send_subscriber_message(info, "issue opened", tag, b"test-image-payload")
        assert len(calls) == 1
        assert str(calls[0][1]["chat_id"]) == "-100123"
        assert calls[0][1]["message_thread_id"] == 77
        if supports_image:
            assert calls[0][0] == "send_photo"
            assert calls[0][1]["photo"] == ("image.png", b"test-image-payload")
        else:
            assert calls[0][0] == "send_message"
            assert calls[0][1]["text"] == "issue opened"
        assert await get_message_tag(message) == tag
    finally:
        await message_cache.delete(message_tag_key(message))


async def test_qq_large_image_uses_filehost_without_changing_small_or_guild_images(
    message_cache,
):
    from hashlib import sha256

    from nonebot_plugin_alconna import Image

    from src.providers.filehost import CACHE_KEY
    from src.plugins.github.helpers import image_message
    from src.providers.platform.targets import (
        TargetType,
        QQGuildChannelInfo,
        QQOfficialGroupInfo,
    )

    group = QQOfficialGroupInfo(
        type=TargetType.QQ_OFFICIAL_GROUP, qq_group_open_id="100"
    )
    guild = QQGuildChannelInfo(
        type=TargetType.QQGUILD_CHANNEL, qq_guild_id="10", qq_channel_id="100"
    )
    small = b"x" * (2 * 1024 * 1024)
    large = small + b"x"
    key = CACHE_KEY.format(signature=sha256(large).hexdigest())
    try:
        small_message = await image_message(small, group)
        large_message = await image_message(large, group)
        guild_message = await image_message(large, guild)
        assert small_message[Image, 0].raw_bytes == small
        assert guild_message[Image, 0].raw_bytes == large
        url = large_message[Image, 0].url
        assert url is not None
        assert url.startswith("https://migration.invalid/")
        assert await message_cache.get(key) == large
    finally:
        await message_cache.delete(key)
