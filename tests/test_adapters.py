from urllib.parse import parse_qs, urlparse

import pytest
import nonebot


def telegram_event(text, *, chat=42, user=42, message=101):
    from nonebot.adapters.telegram.event import MessageEvent

    return MessageEvent.parse_event(
        {
            "message_id": message,
            "date": 1700000000,
            "chat": {"id": chat, "type": "private", "first_name": "Test"},
            "from": {"id": user, "is_bot": False, "first_name": "Test"},
            "text": text,
        }
    )


async def test_telegram_auth_command_runs_through_native_event_pipeline(
    monkeypatch, message_cache
):
    from nonebot.message import handle_event
    from nonebot.adapters.telegram import Bot, Adapter
    from nonebot.adapters.telegram.config import BotConfig

    from src.plugins.github.cache import get_state, delete_state

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1001", config=BotConfig(token="1001:migration-test"))
    calls = []

    async def wire(current, api, **data):
        calls.append((api, data))
        if api == "get_user_profile_photos":
            return {"total_count": 0, "photos": []}
        assert api == "send_message"
        return {
            "message_id": 90101,
            "date": 1700000000,
            "chat": {"id": 42, "type": "private", "first_name": "Test"},
            "text": data["text"],
        }

    monkeypatch.setattr(adapter, "_call_api", wire)
    await handle_event(bot, telegram_event("/授权"))
    outputs = [data for api, data in calls if api == "send_message"]
    assert len(outputs) == 1
    assert str(outputs[0]["chat_id"]) == "42"
    assert outputs[0]["text"].startswith(
        "请前往以下链接进行授权：\nhttps://github.com/login/oauth/authorize?"
    )
    state_id = parse_qs(urlparse(outputs[0]["text"].splitlines()[-1]).query)["state"][0]
    try:
        user = await get_state(state_id)
        assert user is not None
        assert user.model_dump(mode="json") == {
            "type": "platform_user",
            "scope": "Telegram",
            "platform": None,
            "bot_id": "1001",
            "platform_user_id": "42",
        }
    finally:
        await delete_state(state_id)


def discord_event(text):
    from nonebot.adapters.discord.event import DirectMessageCreateEvent

    return DirectMessageCreateEvent.model_validate(
        {
            "id": "201",
            "channel_id": "4200",
            "author": {
                "id": "42",
                "username": "Test",
                "discriminator": "0",
                "avatar": None,
            },
            "content": text,
            "timestamp": "2024-01-01T00:00:00Z",
            "edited_timestamp": None,
            "tts": False,
            "mention_everyone": False,
            "mentions": [],
            "mention_roles": [],
            "attachments": [],
            "embeds": [],
            "pinned": False,
            "type": 0,
        }
    )


async def test_discord_auth_command_runs_through_native_event_pipeline(
    monkeypatch, message_cache
):
    from nonebot.message import handle_event
    from nonebot.adapters.discord import Bot, Adapter
    from nonebot.adapters.discord.config import BotInfo
    from nonebot.adapters.discord.api.model import User, Snowflake, MessageGet

    from src.plugins.github.cache import get_state, delete_state

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1002", BotInfo(token="migration-test"))
    bot.self_info = User(
        id=Snowflake(1002), username="MigrationBot", discriminator="0", avatar=None
    )
    event = discord_event("/auth")
    calls = []

    async def wire(current, api, **data):
        calls.append((api, data))
        assert api == "create_message"
        return MessageGet.model_validate(
            {
                **event.model_dump(),
                "id": "90201",
                "content": data["content"],
                "author": bot.self_info.model_dump(),
            }
        )

    monkeypatch.setattr(adapter, "_call_api", wire)
    await handle_event(bot, event)
    assert len(calls) == 1
    api, data = calls[0]
    assert api == "create_message"
    assert str(data["channel_id"]) == "4200"
    assert data["content"].startswith(
        "请前往以下链接进行授权：\nhttps://github.com/login/oauth/authorize?"
    )
    state_id = parse_qs(urlparse(data["content"].splitlines()[-1]).query)["state"][0]
    try:
        user = await get_state(state_id)
        assert user is not None
        assert user.model_dump(mode="json") == {
            "type": "platform_user",
            "scope": "Discord",
            "platform": None,
            "bot_id": "1002",
            "platform_user_id": "42",
        }
    finally:
        await delete_state(state_id)


async def test_waiter_ignores_other_bot_scene_and_user_then_cancels(monkeypatch):
    import asyncio

    from nonebot.matcher import matchers
    from nonebot.message import handle_event
    from nonebot.adapters.telegram import Bot, Adapter
    from nonebot.adapters.telegram.config import BotConfig

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1001", config=BotConfig(token="1001:migration-test"))
    other = Bot(adapter, "1002", config=BotConfig(token="1002:migration-test"))
    prompt_seen = asyncio.Event()
    outputs = []

    async def wire(current, api, **data):
        if api == "get_user_profile_photos":
            return {"total_count": 0, "photos": []}
        assert api == "send_message"
        outputs.append(data["text"])
        if "搜索" in data["text"]:
            prompt_seen.set()
        return {
            "message_id": 90301,
            "date": 1700000000,
            "chat": {"id": data["chat_id"], "type": "private", "first_name": "Test"},
            "text": data["text"],
        }

    monkeypatch.setattr(adapter, "_call_api", wire)
    task = asyncio.create_task(
        handle_event(bot, telegram_event("/search", message=301))
    )
    try:
        await asyncio.wait_for(prompt_seen.wait(), timeout=5)
        await handle_event(other, telegram_event("wrong bot", message=302))
        await handle_event(bot, telegram_event("wrong scene", chat=43, message=303))
        await handle_event(bot, telegram_event("wrong user", user=43, message=304))
        assert not task.done()
        assert outputs == ["请发送想要搜索的仓库"]
        await handle_event(bot, telegram_event("取消", message=305))
        await asyncio.wait_for(task, timeout=5)
        assert outputs == ["请发送想要搜索的仓库", "已取消"]
        assert not matchers[0]
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("cancel", [True, False], ids=["cancel", "timeout"])
async def test_qq_waiter_continuation_uses_latest_message(monkeypatch, cancel):
    import asyncio
    from functools import partialmethod

    from nonebot import on_command
    from nonebot.typing import T_State
    from nonebot.message import handle_event
    from nonebot_plugin_uninfo import Uninfo
    from nonebot_plugin_waiter import Waiter
    from nonebot.adapters.qq import Bot, Adapter
    from nonebot.matcher import Matcher, matchers
    from nonebot_plugin_alconna import UniMessage
    from nonebot.adapters.qq.config import BotInfo
    from nonebot.adapters.qq.event import C2CMessageCreateEvent

    from src.plugins.github.dependencies.cancellation import wait_for_text

    monkeypatch.setattr(Waiter, "wait", partialmethod(Waiter.wait, timeout=1))

    command = on_command("waiter_probe", block=True)

    @command.handle()
    async def receive(session: Uninfo, matcher: Matcher, state: T_State):
        await UniMessage.text("请输入").send(fallback=False)
        state["text"] = await wait_for_text(session, matcher)

    @command.handle()
    async def respond(session: Uninfo, matcher: Matcher, state: T_State):
        await UniMessage.text(state["text"]).send(fallback=False)
        await wait_for_text(session, matcher)

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1003", BotInfo(id="1003", secret="migration-test"))
    output_seen = asyncio.Queue()
    calls = []

    async def wire(current, api, **data):
        assert api == "post_c2c_messages"
        assert data["openid"] == "42"
        calls.append((data["content"], data["msg_id"], data["msg_seq"]))
        output_seen.put_nowait(None)
        return {"id": str(90000 + len(calls))}

    monkeypatch.setattr(adapter, "_call_api", wire)
    events = [
        C2CMessageCreateEvent.model_validate(
            {
                "id": message_id,
                "content": text,
                "timestamp": "2026-10-26T00:00:00Z",
                "author": {"id": "42", "user_openid": "42"},
            }
        )
        for message_id, text in (
            ("701", "/waiter_probe"),
            ("702", "继续"),
            ("703", "取消"),
        )
    ]
    task = asyncio.create_task(handle_event(bot, events[0]))
    try:
        await asyncio.wait_for(output_seen.get(), timeout=5)
        await handle_event(bot, events[1])
        await asyncio.wait_for(output_seen.get(), timeout=5)
        if cancel:
            await handle_event(bot, events[2])
        await asyncio.wait_for(task, timeout=5)
        assert calls == [
            ("请输入", "701", 1),
            ("继续", "702", 1),
            ("已取消", "703", 1) if cancel else ("等待超时，已取消", "702", 2),
        ]
        assert not matchers[0]
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        command.destroy()


def test_onebot_temporary_private_target_is_not_source_group():
    from nonebot_plugin_alconna import get_target
    from nonebot.adapters.onebot.v11 import Bot, Adapter
    from nonebot.adapters.onebot.v11.event import PrivateMessageEvent

    event = PrivateMessageEvent.model_validate(
        {
            "time": 1700000000,
            "self_id": 1001,
            "post_type": "message",
            "sub_type": "group",
            "user_id": 42,
            "group_id": 100,
            "message_type": "private",
            "message_id": 401,
            "message": "hello",
            "original_message": "hello",
            "raw_message": "hello",
            "font": 0,
            "sender": {"user_id": 42, "nickname": "Test"},
        }
    )
    target = get_target(event, Bot(nonebot.get_adapter(Adapter), "1001"))
    assert target.private is True
    assert target.id == "42"
    assert target.parent_id == "100"


async def test_discord_private_route_sends_to_channel_not_recipient(monkeypatch):
    from nonebot.adapters.discord import Bot, Adapter
    from nonebot.adapters.discord.config import BotInfo
    from nonebot.adapters.discord.api.model import MessageGet
    from nonebot_plugin_alconna import UniMessage, get_target

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1002", BotInfo(token="migration-test"))
    event = discord_event("hello")
    calls = []

    async def wire(current, api, **data):
        calls.append((api, data))
        assert api == "create_message"
        return MessageGet.model_validate(
            {
                **event.model_dump(),
                "id": "90401",
                "content": data["content"],
            }
        )

    monkeypatch.setattr(adapter, "_call_api", wire)
    await UniMessage.text("webhook").send(get_target(event, bot), bot, fallback=False)
    assert len(calls) == 1
    assert str(calls[0][1]["channel_id"]) == "4200"


async def test_qq_guild_private_scene_survives_metadata_permission_failure(monkeypatch):
    from nonebot.drivers import Response
    from nonebot.adapters.qq import Bot, Adapter
    from nonebot_plugin_uninfo import get_session
    from nonebot.adapters.qq.config import BotInfo
    from nonebot.adapters.qq.exception import ActionFailed
    from nonebot.adapters.qq.event import DirectMessageCreateEvent

    from src.providers.platform import user_from_session, group_from_session

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1003", BotInfo(id="1003", secret="migration-test"))
    event = DirectMessageCreateEvent.model_validate(
        {
            "id": "501",
            "channel_id": "500",
            "guild_id": "50",
            "author": {"id": "42", "username": "Test"},
            "content": "/auth",
        }
    )

    async def wire(current, api, **data):
        raise ActionFailed(
            Response(403, content='{"code":11253,"message":"permission denied"}')
        )

    monkeypatch.setattr(adapter, "_call_api", wire)
    session = await get_session(bot, event)
    assert session is not None
    assert session.scene.is_private
    assert group_from_session(session) is None
    assert user_from_session(session).model_dump(mode="json") == {
        "type": "qqguild_user",
        "qqguild_user_id": "42",
    }


async def test_qq_native_reply_reference_survives_missing_reply_body():
    from nonebot.adapters.qq import Bot, Adapter
    from nonebot.adapters.qq.config import BotInfo
    from nonebot.adapters.qq.event import MessageCreateEvent
    from nonebot_plugin_uninfo import User, Scene, Session, SceneType

    from src.providers.platform import optional_reply_message

    event = MessageCreateEvent.model_validate(
        {
            "id": "601",
            "channel_id": "600",
            "guild_id": "60",
            "author": {"id": "42", "username": "Test"},
            "content": "/link",
            "message_reference": {"message_id": "60001"},
        }
    )
    bot = Bot(
        nonebot.get_adapter(Adapter),
        "1003",
        BotInfo(id="1003", secret="migration-test"),
    )
    session = Session(
        self_id="1003",
        adapter="QQ",
        scope="QQAPI",
        user=User(id="42"),
        scene=Scene(
            id="600",
            type=SceneType.CHANNEL_TEXT,
            parent=Scene(id="60", type=SceneType.GUILD),
        ),
    )
    assert event.reply is None
    reference = await optional_reply_message(bot, event, session)
    assert reference is not None
    assert reference.id == "60001"
    assert reference.scene_id == "600"
    assert reference.parent_id == "60"


async def test_group_permission_denies_unknown_role_and_accepts_native_admin(
    monkeypatch,
):
    from nonebot.adapters.onebot.v11 import Bot, Adapter
    from nonebot.adapters.onebot.v11.event import GroupMessageEvent

    from src.plugins.github.helpers import GROUP_SUPERPERM

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1001")

    async def wire(current, api, **data):
        if api == "get_group_info":
            return {"group_id": 100, "group_name": "Test"}
        assert api == "get_group_member_info"
        return {"user_id": 42, "nickname": "Test", "sex": "unknown"}

    monkeypatch.setattr(adapter, "_call_api", wire)
    base = {
        "time": 1700000000,
        "self_id": 1001,
        "post_type": "message",
        "sub_type": "normal",
        "user_id": 42,
        "group_id": 100,
        "message_type": "group",
        "message_id": 701,
        "message": "/bind",
        "original_message": "/bind",
        "raw_message": "/bind",
        "font": 0,
        "sender": {"user_id": 42, "nickname": "Test"},
    }
    unknown = GroupMessageEvent.model_validate(base)
    admin = GroupMessageEvent.model_validate(
        {
            **base,
            "sender": {**base["sender"], "role": "admin"},
        }
    )
    assert await GROUP_SUPERPERM(bot, unknown) is False
    assert await GROUP_SUPERPERM(bot, admin) is True
