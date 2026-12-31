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
        route = TargetRoute.from_target(
            target, self_id=bot.self_id, adapter=bot.adapter.get_name()
        )
        scope = route.scope or route.adapter
        if scope == "QQClient":
            kind = TargetType.QQ_USER if route.private else TargetType.QQ_GROUP
        elif scope == "QQAPI":
            if route.channel:
                kind = (
                    TargetType.QQGUILD_USER
                    if route.private
                    else TargetType.QQGUILD_CHANNEL
                )
            else:
                kind = (
                    TargetType.QQ_OFFICIAL_USER
                    if route.private
                    else TargetType.QQ_OFFICIAL_GROUP
                )
        else:
            kind = (
                TargetType.PLATFORM_USER if route.private else TargetType.PLATFORM_GROUP
            )
        return cls(
            id=message_id,
            type=kind,
            adapter=route.adapter,
            scope=scope,
            platforms=route.platforms,
            bot_id=route.self_id,
            scene_id=route.id,
            parent_id=route.parent_id,
            private=route.private,
            channel=route.channel,
            extra=route.extra,
        )
