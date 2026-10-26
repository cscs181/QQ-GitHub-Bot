#!/usr/bin/env python3
"""
@Author         : yanyongyu
@Date           : 2020-09-10 17:12:05
@LastEditors    : yanyongyu
@LastEditTime   : 2024-05-16 16:45:56
@Description    : Entry File of the Bot
@GitHub         : https://github.com/yanyongyu
"""

__author__ = "yanyongyu"

from importlib import import_module

import nonebot
from sqlalchemy import URL
from pydantic import Field, BaseModel
from nonebot.adapters.github import Adapter as GitHubAdapter


class Config(BaseModel):
    chat_adapters: list[str] = Field(
        default_factory=lambda: [
            "nonebot.adapters.qq",
            "nonebot.adapters.onebot.v11",
        ]
    )


# Uninfo 0.11.2 caches sessions without the bot ID; disable cross-event caching.
nonebot.init(uninfo_cache=False)
app = nonebot.get_asgi()

driver = nonebot.get_driver()
driver.register_adapter(GitHubAdapter)
for module in nonebot.get_plugin_config(Config).chat_adapters:
    driver.register_adapter(import_module(module).Adapter)

config = driver.config
config.sqlalchemy_database_url = URL.create(  # type: ignore
    "postgresql+asyncpg",
    username=config.postgres_user,
    password=config.postgres_password,
    host=config.postgres_host,
    port=config.postgres_port,
    database=config.postgres_db,
).render_as_string(hide_password=False)

nonebot.load_plugins("src/providers")
nonebot.load_all_plugins(set(config.plugins), {"src/plugins"}.union(config.plugin_dirs))

if __name__ == "__main__":
    nonebot.run()
