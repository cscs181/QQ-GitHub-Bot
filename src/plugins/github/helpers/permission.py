"""Platform permissions use the role identifiers provided by Uninfo."""

from nonebot import require
from nonebot.permission import SUPERUSER

require("nonebot_plugin_uninfo")

from nonebot_plugin_uninfo import ADMIN, PRIVATE, ROLE_IN

PRIVATE_PERM = PRIVATE
"""Private sessions only; unknown sessions are denied."""

GROUP_SUPERPERM = SUPERUSER | ADMIN() | ROLE_IN("CHANNEL_ADMINISTRATOR")
"""Superusers, group/guild owners/admins and channel administrators."""
