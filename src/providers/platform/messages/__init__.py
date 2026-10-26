"""Message IDs qualified by the actual delivery conversation and bot."""

from nonebot.adapters import Bot
from nonebot_plugin_alconna import Target
from pydantic import Field, BaseModel, JsonValue

from ..targets import TargetType, TargetRoute


class MessageInfo(BaseModel):
    id: str
    type: TargetType
    adapter: str
    scope: str
    platforms: tuple[str, ...] = ()
    bot_id: str
    scene_id: str
    parent_id: str = ""
    private: bool
    channel: bool
    extra: dict[str, JsonValue] = Field(default_factory=dict)

    @classmethod
    def from_target(cls, target: Target, bot: Bot, message_id: str) -> "MessageInfo":
        if not message_id:
            raise ValueError("平台没有提供消息 ID，无法建立引用映射")
        scope = target.scope or bot.adapter.get_name()
        if scope == "QQClient":
            kind = TargetType.QQ_USER if target.private else TargetType.QQ_GROUP
        elif scope == "QQAPI":
            if target.channel:
                kind = (
                    TargetType.QQGUILD_USER
                    if target.private
                    else TargetType.QQGUILD_CHANNEL
                )
            else:
                kind = (
                    TargetType.QQ_OFFICIAL_USER
                    if target.private
                    else TargetType.QQ_OFFICIAL_GROUP
                )
        else:
            kind = (
                TargetType.PLATFORM_USER
                if target.private
                else TargetType.PLATFORM_GROUP
            )
        return cls(
            id=message_id,
            type=kind,
            adapter=bot.adapter.get_name(),
            scope=scope,
            platforms=tuple(sorted(target.platform or ())),
            bot_id=bot.self_id,
            scene_id=target.id,
            parent_id=target.parent_id,
            private=target.private,
            channel=target.channel,
            extra=TargetRoute.from_target(
                target, self_id=bot.self_id, adapter=bot.adapter.get_name()
            ).extra,
        )
