"""Corrections for the locked Alconna 0.62.1 / Uninfo 0.11.2 adapters."""

from types import MethodType

from nonebot import get_adapters
from nonebot_plugin_alconna import Target
from nonebot.adapters import Bot, Event, Message
from nonebot_plugin_alconna.uniseg.adapters import alter_get_exporter

if "OneBot V11" in get_adapters():
    from nonebot.adapters.onebot.v11 import PrivateMessageEvent

    onebot_exporter = alter_get_exporter("OneBot V11")
    assert onebot_exporter is not None
    original_onebot_target = onebot_exporter.get_target

    def private_target(self, event: Event, bot: Bot | None = None) -> Target:
        # A temporary private session has a source group, not a group recipient.
        if isinstance(event, PrivateMessageEvent):
            group_id = getattr(event, "group_id", None)
            return Target(
                str(event.user_id),
                str(group_id) if group_id is not None else "",
                private=True,
                adapter="OneBot V11",
                scope="QQClient",
                self_id=bot.self_id if bot else None,
            )
        return original_onebot_target(event, bot)

    onebot_exporter.get_target = MethodType(private_target, onebot_exporter)


if "Discord" in get_adapters():
    from nonebot.adapters.discord import Bot as DiscordBot
    from nonebot.adapters.discord import Message as DiscordMessage

    discord_exporter = alter_get_exporter("Discord")
    assert discord_exporter is not None
    original_discord_send = discord_exporter.send_to

    async def send_private_channel(
        self, target: Target | Event, bot: Bot, message: Message, **kwargs
    ):
        # get_target returns a DM channel ID; create_DM expects a user ID.
        if isinstance(target, Target) and target.private and target.channel:
            assert isinstance(message, DiscordMessage)
            assert isinstance(bot, DiscordBot)
            return await bot.send_to(
                channel_id=int(target.id), message=message, **kwargs
            )
        return await original_discord_send(target, bot, message, **kwargs)

    discord_exporter.send_to = MethodType(send_private_channel, discord_exporter)


if "QQ" in get_adapters():
    from nonebot.adapters.qq import Bot as QQBot
    from nonebot.adapters.qq import DirectMessageCreateEvent
    from nonebot_plugin_uninfo.adapters.qq.main import fetcher

    original_qq_supply = fetcher.wildcard

    @fetcher.supply
    async def private_scene(bot: QQBot, event: DirectMessageCreateEvent):
        assert original_qq_supply is not None
        data = await original_qq_supply(bot, event)
        # Private is an event fact, even when guild/channel metadata is forbidden.
        data["channel_type"] = -1
        return data
