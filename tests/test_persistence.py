import os
import importlib

import pytest
from sqlalchemy import text
from sqlalchemy.pool import NullPool
from alembic.operations import Operations
from alembic.migration import MigrationContext
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.fixture
async def database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated PostgreSQL database")
    engine = create_async_engine(url, poolclass=NullPool)
    old = importlib.import_module(
        "migrations.versions.14ab5b50ede5_migrate_to_new_form"
    )
    new = importlib.import_module(
        "migrations.versions.67a940ec2f31_add_subscription_route"
    )

    def migrate(connection, revision, direction="upgrade"):
        with Operations.context(MigrationContext.configure(connection)):
            getattr(revision, direction)()

    async with engine.begin() as connection:
        await connection.run_sync(migrate, old)
        await connection.exec_driver_sql(
            'INSERT INTO "user" ("user", access_token) VALUES '
            '(\'{"type":"qq_user","qq_user_id":42}\', \'test-token\')'
        )
        await connection.exec_driver_sql(
            'INSERT INTO "group" ("group", bind_repo) VALUES '
            '(\'{"type":"qq_group","qq_group_id":100}\', \'octocat/Hello-World\')'
        )
        await connection.exec_driver_sql(
            "INSERT INTO subscription (subscriber, owner, repo, event, action) VALUES "
            '(\'{"type":"qq_group","qq_group_id":100}\', '
            "'octocat', 'Hello-World', 'issues', ARRAY['opened'])"
        )
        await connection.run_sync(migrate, new)
    try:
        yield engine, new, migrate
    finally:
        async with engine.begin() as connection:
            await connection.execute(text('DROP TABLE subscription, "group", "user"'))
        await engine.dispose()


async def test_existing_authorization_binding_and_subscription_survive_upgrade(
    database,
):
    from src.plugins.github.models import User, Group, Subscription
    from src.providers.platform.targets import QQUserInfo, TargetType, QQGroupInfo

    user_info = QQUserInfo(type=TargetType.QQ_USER, qq_user_id=42)
    group_info = QQGroupInfo(type=TargetType.QQ_GROUP, qq_group_id=100)
    user = await User.from_info(user_info)
    group = await Group.from_info(group_info)
    subscriptions = await Subscription.from_info(group_info)
    assert user is not None
    assert user.access_token == "test-token"
    assert group is not None
    assert group.bind_repo == "octocat/Hello-World"
    assert len(subscriptions) == 1
    assert subscriptions[0].subscriber == {"type": "qq_group", "qq_group_id": 100}
    assert subscriptions[0].route is None
    assert subscriptions[0].action == ["opened"]


async def test_resubscribe_records_route_without_duplicate_or_replacing_identity(
    database,
):
    from src.providers.platform import TargetRoute
    from src.plugins.github.models import SubData, Subscription
    from src.providers.platform.targets import TargetType, QQGroupInfo

    info = QQGroupInfo(type=TargetType.QQ_GROUP, qq_group_id=100)
    info.route = TargetRoute(
        id="100", self_id="1001", adapter="OneBot V11", scope="QQClient"
    )
    await Subscription.subscribe_by_info(
        info,
        SubData(owner="octocat", repo="Hello-World", event="issues", action=["closed"]),
    )
    subscriptions = await Subscription.from_info(info)
    assert len(subscriptions) == 1
    row = subscriptions[0]
    assert row.subscriber == {"type": "qq_group", "qq_group_id": 100}
    assert row.action is not None
    assert set(row.action) == {"opened", "closed"}
    restored = row.to_subscriber_info()
    assert restored.route is not None
    assert restored.route.self_id == "1001"
    assert restored.route.adapter == "OneBot V11"
    assert restored.model_dump(mode="json") == {"type": "qq_group", "qq_group_id": 100}

    await Subscription.subscribe_by_info(
        QQGroupInfo(type=TargetType.QQ_GROUP, qq_group_id=100),
        SubData(
            owner="octocat", repo="Hello-World", event="issues", action=["reopened"]
        ),
    )
    row = (await Subscription.from_info(info))[0]
    route = row.to_subscriber_info().route
    assert route is not None
    assert route.self_id == "1001"
    await Subscription.unsubscribe_by_info(
        info,
        SubData(owner="octocat", repo="Hello-World", event="issues", action=["closed"]),
    )
    remaining = (await Subscription.from_info(info))[0].action
    assert remaining is not None
    assert set(remaining) == {"opened", "reopened"}


async def test_forum_subscription_restores_topic_after_database_reload(database):
    from nonebot_plugin_alconna import Target
    from nonebot_plugin_uninfo import SceneType

    from src.plugins.github.models import SubData, Subscription
    from src.providers.platform import TargetRoute, get_delivery_target
    from src.providers.platform.targets import TargetType, PlatformGroupInfo

    info = PlatformGroupInfo(
        type=TargetType.PLATFORM_GROUP,
        scope="Telegram",
        platform=None,
        bot_id="1001",
        scene_type=SceneType.CHANNEL_TEXT,
        scene_id="77",
        parent_id="-100123",
    )
    info.route = TargetRoute.from_target(
        Target(
            "-100123",
            scope="Telegram",
            adapter="Telegram",
            self_id="1001",
            extra={"message_thread_id": 77},
        ),
        self_id="1001",
        adapter="Telegram",
    )
    await Subscription.subscribe_by_info(
        info, SubData(owner="octocat", repo="Hello-World", event="issues", action=None)
    )
    loaded = await Subscription.list_subscribers(
        "octocat", "Hello-World", "issues", "opened"
    )
    forum = next(row for row in loaded if row.subscriber["type"] == "platform_group")
    target = get_delivery_target(forum.to_subscriber_info())
    assert target.id == "-100123"
    assert target.extra["message_thread_id"] == 77
    assert target.self_id == "1001"


async def test_route_migration_downgrade_preserves_subscription_data(database):
    engine, revision, migrate = database
    async with engine.begin() as connection:
        await connection.run_sync(migrate, revision, "downgrade")
        row = (
            await connection.execute(
                text("SELECT subscriber, owner, repo, event, action FROM subscription")
            )
        ).one()
        assert row.subscriber == {"type": "qq_group", "qq_group_id": 100}
        assert (row.owner, row.repo, row.event, row.action) == (
            "octocat",
            "Hello-World",
            "issues",
            ["opened"],
        )
        await connection.run_sync(migrate, revision)
        assert (
            await connection.execute(text("SELECT route FROM subscription"))
        ).scalar_one() is None


@pytest.mark.parametrize("command", ["/search code", "/搜索代码"])
async def test_code_search_alias_requires_authorization_before_waiting(
    database, monkeypatch, command
):
    import nonebot
    from nonebot.message import handle_event
    from nonebot.adapters.telegram import Bot, Adapter
    from nonebot.adapters.telegram.config import BotConfig
    from nonebot.adapters.telegram.event import MessageEvent

    adapter = nonebot.get_adapter(Adapter)
    bot = Bot(adapter, "1001", config=BotConfig(token="1001:migration-test"))
    outputs = []

    async def wire(current, api, **data):
        if api == "get_user_profile_photos":
            return {"total_count": 0, "photos": []}
        assert api == "send_message"
        outputs.append(data["text"])
        return {
            "message_id": 90801,
            "date": 1700000000,
            "chat": {"id": 42, "type": "private", "first_name": "Test"},
            "text": data["text"],
        }

    monkeypatch.setattr(adapter, "_call_api", wire)
    event = MessageEvent.parse_event(
        {
            "message_id": 801,
            "date": 1700000000,
            "chat": {"id": 42, "type": "private", "first_name": "Test"},
            "from": {"id": 42, "is_bot": False, "first_name": "Test"},
            "text": command,
        }
    )
    await handle_event(bot, event)
    assert outputs == ["你还没有绑定 GitHub 帐号，请私聊使用 /install 进行安装"]
