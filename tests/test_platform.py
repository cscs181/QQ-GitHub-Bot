import pytest


@pytest.mark.parametrize(
    ("scope", "private", "parent", "expected_user", "expected_group"),
    [
        ("QQClient", True, False, {"type": "qq_user", "qq_user_id": 42}, None),
        (
            "QQClient",
            False,
            False,
            {"type": "qq_user", "qq_user_id": 42},
            {"type": "qq_group", "qq_group_id": 100},
        ),
        (
            "QQAPI",
            True,
            False,
            {"type": "qq_official_user", "qq_user_open_id": "42"},
            None,
        ),
        (
            "QQAPI",
            False,
            False,
            {"type": "qq_official_user", "qq_user_open_id": "42"},
            {"type": "qq_official_group", "qq_group_open_id": "100"},
        ),
        (
            "QQAPI",
            False,
            True,
            {"type": "qqguild_user", "qqguild_user_id": "42"},
            {"type": "qqguild_channel", "qq_guild_id": "10", "qq_channel_id": "100"},
        ),
        ("QQAPI", True, True, {"type": "qqguild_user", "qqguild_user_id": "42"}, None),
    ],
)
def test_legacy_identity_json_stays_query_compatible(
    scope, private, parent, expected_user, expected_group
):
    from nonebot_plugin_uninfo import User, Scene, Session, SceneType

    from src.providers.platform import user_from_session, group_from_session

    session = Session(
        self_id="1001",
        adapter="OneBot V11" if scope == "QQClient" else "QQ",
        scope=scope,
        user=User(id="42"),
        scene=Scene(
            id="42" if private else "100",
            type=(
                SceneType.PRIVATE
                if private
                else (SceneType.CHANNEL_TEXT if parent else SceneType.GROUP)
            ),
            parent=Scene(id="10", type=SceneType.GUILD) if parent else None,
        ),
    )
    assert user_from_session(session).model_dump(mode="json") == expected_user
    group = group_from_session(session)
    assert (group.model_dump(mode="json") if group else None) == expected_group


def test_generic_user_identity_is_scoped_to_platform_and_bot():
    from nonebot_plugin_uninfo import User, Scene, Session, SceneType

    from src.providers.platform import user_from_session

    session = Session(
        self_id="1001",
        adapter="Telegram",
        scope="Telegram",
        user=User(id="42"),
        scene=Scene(id="42", type=SceneType.PRIVATE),
    )
    assert user_from_session(session).model_dump(mode="json") == {
        "type": "platform_user",
        "scope": "Telegram",
        "platform": None,
        "bot_id": "1001",
        "platform_user_id": "42",
    }
    first = user_from_session(session)
    session.self_id = "1002"
    assert user_from_session(session) != first
    session.self_id = "1001"
    session.adapter = "Discord"
    session.scope = "Discord"
    assert user_from_session(session) != first


def test_persisted_route_keeps_forum_thread_and_pinned_account():
    from nonebot_plugin_alconna import Target

    from src.providers.platform import TargetRoute

    route = TargetRoute.from_target(
        Target(
            "-100123",
            adapter="Telegram",
            scope="Telegram",
            self_id="1001",
            extra={"message_thread_id": 77},
        ),
        self_id="1001",
        adapter="Telegram",
    )
    restored = TargetRoute.model_validate_json(route.model_dump_json()).to_target()
    assert restored.id == "-100123"
    assert restored.self_id == "1001"
    assert restored.adapter == "Telegram"
    assert restored.extra["message_thread_id"] == 77
    assert restored.source == ""


async def test_legacy_subscription_never_chooses_first_of_multiple_bots(monkeypatch):
    import nonebot
    from nonebot.adapters.onebot.v11 import Bot, Adapter

    from src.providers import platform
    from src.providers.platform.targets import QQGroupInfo

    adapter = nonebot.get_adapter(Adapter)
    first, second = Bot(adapter, "1001"), Bot(adapter, "1002")
    info = QQGroupInfo(type=platform.TargetType.QQ_GROUP, qq_group_id=100)
    target = platform.get_delivery_target(info)
    monkeypatch.setattr(platform, "get_bots", lambda: {"1001": first, "1002": second})
    with pytest.raises(ValueError, match="离线或不唯一"):
        platform.get_target_bot(target)
    monkeypatch.setattr(platform, "get_bots", lambda: {"1001": first})
    assert platform.get_target_bot(target) is first


async def test_pinned_offline_subscription_does_not_switch_accounts(monkeypatch):
    import nonebot
    from nonebot.adapters.onebot.v11 import Bot, Adapter

    from src.providers import platform
    from src.providers.platform.targets import QQGroupInfo

    other = Bot(nonebot.get_adapter(Adapter), "1002")
    info = QQGroupInfo(type=platform.TargetType.QQ_GROUP, qq_group_id=100)
    info.route = platform.TargetRoute(
        id="100", self_id="1001", adapter="OneBot V11", scope="QQClient"
    )
    monkeypatch.setattr(platform, "get_bots", lambda: {"1002": other})
    with pytest.raises(ValueError, match="离线或不唯一"):
        platform.get_target_bot(platform.get_delivery_target(info))
