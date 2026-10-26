"""Persisted identities and their separate delivery route."""

from enum import StrEnum

from nonebot_plugin_alconna import Target
from pydantic import Field, BaseModel, JsonValue


class TargetType(StrEnum):
    QQ_USER = "qq_user"
    QQ_OFFICIAL_USER = "qq_official_user"
    QQGUILD_USER = "qqguild_user"
    QQ_GROUP = "qq_group"
    QQ_OFFICIAL_GROUP = "qq_official_group"
    QQGUILD_CHANNEL = "qqguild_channel"
    PLATFORM_USER = "platform_user"
    PLATFORM_GROUP = "platform_group"


class TargetRoute(BaseModel):
    """Stable Alconna delivery fields, never part of an entity's identity.

    Reply source/sequence are deliberately not persisted: webhook delivery is
    proactive, not a reply to the event which created the subscription.
    """

    id: str
    parent_id: str = ""
    channel: bool = False
    private: bool = False
    self_id: str
    adapter: str
    scope: str | None = None
    platforms: tuple[str, ...] = ()
    extra: dict[str, JsonValue] = Field(default_factory=dict)

    @classmethod
    def from_target(
        cls, target: Target, *, self_id: str, adapter: str
    ) -> "TargetRoute":
        return cls(
            id=target.id,
            parent_id=target.parent_id,
            channel=target.channel,
            private=target.private,
            self_id=self_id,
            adapter=adapter,
            scope=target.scope,
            platforms=tuple(sorted(target.platform or ())),
            extra={
                key: value
                for key, value in target.extra.items()
                if key
                not in {
                    "adapter",
                    "scope",
                    "platforms",
                    "qq.reply_seq",
                    "qq.interaction",
                }
            },
        )

    def to_target(self) -> Target:
        return Target(
            self.id,
            self.parent_id,
            channel=self.channel,
            private=self.private,
            self_id=self.self_id,
            adapter=self.adapter,
            scope=self.scope,
            platform=set(self.platforms) or None,
            extra=self.extra.copy(),
        )


class BaseTargetInfo(BaseModel):
    type: TargetType
    # Existing model equality and OAuth state serialization stay identity-only.
    route: TargetRoute | None = Field(default=None, exclude=True)
