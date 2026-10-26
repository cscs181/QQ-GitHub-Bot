import os
from pathlib import Path

import pytest
import nonebot
from sqlalchemy.pool import NullPool
from nonebug import NONEBOT_INIT_KWARGS, NONEBOT_START_LIFESPAN

ROOT = Path(__file__).resolve().parents[1]


def pytest_configure(config: pytest.Config):
    config.stash[NONEBOT_INIT_KWARGS] = {
        "_env_file": (".env.migration-test-do-not-load",),
        "driver": "~fastapi+~httpx+~websockets",
        "log_level": "WARNING",
        "command_start": {"/"},
        "uninfo_cache": False,
        "sqlalchemy_database_url": os.environ.get(
            "TEST_DATABASE_URL",
            "postgresql+asyncpg://migration:migration@127.0.0.1/migration",
        ),
        "sqlalchemy_engine_options": {"poolclass": NullPool},
        "redis_host": "127.0.0.1",
        "redis_port": int(os.environ.get("TEST_REDIS_PORT", "6379")),
        "redis_password": None,
        "filehost_url_base": "https://migration.invalid/",
        "github_apps": [
            {
                "app_id": "123",
                "client_id": "migration-client",
                "client_secret": "migration-secret",
                "private_key": "migration-test-key",
            }
        ],
        "localstore_cache_dir": ROOT / ".cache" / "tests" / "cache",
        "localstore_config_dir": ROOT / ".cache" / "tests" / "config",
        "localstore_data_dir": ROOT / ".cache" / "tests" / "data",
    }
    config.stash[NONEBOT_START_LIFESPAN] = False


@pytest.fixture(name="after_nonebot_init", scope="session", autouse=True)
def _load_bot_plugins(_nonebot_init):
    from nonebot.adapters.qq import Adapter as QQ
    from nonebot.adapters.github import Adapter as GitHub
    from nonebot.adapters.discord import Adapter as Discord
    from nonebot.adapters.onebot.v11 import Adapter as OneBot
    from nonebot.adapters.telegram import Adapter as Telegram

    for adapter in (QQ, GitHub, OneBot, Telegram, Discord):
        nonebot.get_driver().register_adapter(adapter)
    assert nonebot.load_plugin("src.providers.platform") is not None
    assert nonebot.load_plugin("src.plugins.github") is not None
    assert nonebot.load_plugin("src.plugins.multi_status") is not None
    assert nonebot.load_plugin("src.plugins.about") is not None

    from src.plugins import github

    assert len(github._sub_plugins) == 9
    assert len(github._webhook_plugins) == 6


@pytest.fixture
def message_cache():
    if not os.environ.get("TEST_REDIS_PORT"):
        pytest.skip("Set TEST_REDIS_PORT to an isolated Redis instance")
    from src.providers.redis import redis_client

    return redis_client
