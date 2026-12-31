import pytest


def parse(matcher, text):
    from nonebot_plugin_alconna import UniMessage

    result = matcher.command().parse(UniMessage.text(text))
    assert result.matched, result.error_info
    return result


def parse_reply_text(matcher, text):
    from src.plugins.github.plugins.github_reply import get_reply_text

    return get_reply_text(parse(matcher, text))


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("merge", "merge"),
        ("squash", "squash"),
        ("rebase", "rebase"),
        ("合并", "merge"),
        ("压缩合并", "squash"),
        ("变基合并", "rebase"),
    ],
)
async def test_merge_alias_preserves_operation(command, expected):
    from src.plugins.github.plugins.github_reply import merge, get_reply_text

    state = {}
    result = parse(merge.merge, f"/{command} octocat/Hello-World#12 title")
    await merge.parse_arg(
        state=state, user=None, tag=None, result=result, text=get_reply_text(result)
    )
    assert merge.MERGE_METHODS[state["cmd"]] == expected
    assert (state["owner"], state["repo"], state["issue"], state["content"]) == (
        "octocat",
        "Hello-World",
        "12",
        "title",
    )


@pytest.mark.parametrize(
    "body",
    [
        'someone/other#99 "quoted words"\nsecond  line',
        "first\nsecond",
        "first  second",
        '"hello world"\nnext',
        "'hello world'  next",
        '""',
        '"" next',
        "'' next",
    ],
)
async def test_reply_comment_keeps_entire_multiline_body(body):
    from src.plugins.github.cache.message_tag import IssueTag
    from src.plugins.github.plugins.github_reply import comment

    text = parse_reply_text(comment.comment, f"/回复 {body}")
    state = {}
    await comment.parse_arg(
        state=state,
        user=None,
        tag=IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False),
        text=text,
    )
    assert (state["owner"], state["repo"], state["issue"]) == (
        "octocat",
        "Hello-World",
        12,
    )
    assert state["content"] == body
    assert state["from_tag"] is True


async def test_telegram_comment_keeps_mention_text():
    from nonebot_plugin_alconna import UniMessage
    from nonebot.adapters.telegram.message import Entity

    from src.plugins.github.plugins.github_reply import comment, get_reply_text

    message = (
        Entity.text("/comment octocat/Hello-World#12 Thanks ")
        + Entity.mention("@octocat")
        + Entity.text(" for this")
    )
    result = comment.comment.command().parse(UniMessage.of(message, adapter="Telegram"))
    state = {}
    await comment.parse_arg(
        state=state, user=None, tag=None, text=get_reply_text(result)
    )
    assert state["content"] == "Thanks @octocat for this"


async def test_content_explicit_target_overrides_reply():
    from src.plugins.github.plugins.github_reply import content
    from src.plugins.github.cache.message_tag import PullRequestTag

    state = {}
    await content.parse_arg(
        state=state,
        tag=PullRequestTag(owner="old", repo="repo", number=1, is_receive=False),
        text=parse_reply_text(content.content, "/content octocat/Hello-World#12"),
    )
    assert (state["owner"], state["repo"], state["issue"]) == (
        "octocat",
        "Hello-World",
        "12",
    )
    assert "from_tag" not in state


async def test_label_preserves_quoted_tag_with_spaces():
    from src.plugins.github.plugins.github_reply import label

    state = {}
    await label.parse_arg(
        state=state,
        user=None,
        tag=None,
        text=parse_reply_text(
            label.label, '/添加标签 octocat/Hello-World#12 bug "help wanted"'
        ),
    )
    assert state["labels"] == ["bug", "help wanted"]
    assert (state["owner"], state["repo"], state["issue"]) == (
        "octocat",
        "Hello-World",
        "12",
    )


async def test_unlabel_reply_keeps_full_label_name():
    from src.plugins.github.cache.message_tag import IssueTag
    from src.plugins.github.plugins.github_reply import unlabel

    state = {}
    await unlabel.parse_arg(
        state=state,
        user=None,
        tag=IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False),
        text=parse_reply_text(unlabel.unlabel, "/unlabel help wanted"),
    )
    assert state["label"] == "help wanted"


@pytest.mark.parametrize(
    ("text", "expected"), [("/release", "v1.0"), ("/release v2.0", "v2.0")]
)
async def test_release_inherits_or_overrides_replied_tag(text, expected):
    from src.plugins.github.cache.message_tag import ReleaseTag
    from src.plugins.github.plugins.github_reply import release

    state = {}
    await release.parse_arg(
        state=state,
        tag=ReleaseTag(
            owner="octocat", repo="Hello-World", tag="v1.0", is_receive=False
        ),
        text=parse_reply_text(release.release, text),
    )
    assert state["target_tag"] == expected
    assert (state["owner"], state["repo"]) == ("octocat", "Hello-World")


async def test_help_option_inside_comment_is_literal_body():
    from src.plugins.github.cache.message_tag import IssueTag
    from src.plugins.github.plugins.github_reply import comment

    state = {}
    await comment.parse_arg(
        state=state,
        user=None,
        tag=IssueTag(owner="octocat", repo="Hello-World", number=12, is_receive=False),
        text=parse_reply_text(comment.comment, "/comment --help"),
    )
    assert state["content"] == "--help"


@pytest.mark.parametrize(
    ("text", "kind", "query"),
    [
        ("/search language:python two  words", "repo", "language:python two  words"),
        (
            "/search code repo:octocat/Hello-World --help",
            "code",
            "repo:octocat/Hello-World --help",
        ),
        ("/search repo nonebot", "repo", "nonebot"),
        ("/search user octocat", "user", "octocat"),
        ("/搜索代码 hello world", "code", "hello world"),
        ("/搜索仓库 hello world", "repo", "hello world"),
        ("/搜索用户 octocat", "user", "octocat"),
        ("/搜索 --help", "repo", "--help"),
        ("/search first\nsecond", "repo", "first\nsecond"),
        ("/搜索代码 first  second", "code", "first  second"),
        (r'/搜索 "path\\\\name"', "repo", r'"path\\\\name"'),
        ("/搜索用户 code", "user", "code"),
        ("/搜索仓库 user", "repo", "user"),
        ("/搜索代码 repo", "code", "repo"),
        ("/搜索 code", "repo", "code"),
        ("/搜索 不支持", "repo", "不支持"),
        ("/搜索 取消", "repo", "取消"),
        ("/search repo 取消", "repo", "取消"),
    ],
)
async def test_search_dispatch_preserves_subcommand_and_query(text, kind, query):
    from nonebot_plugin_uninfo import User, Scene, Session, SceneType

    from src.plugins.github.plugins.github_search import (
        search,
        parse_query,
        chinese_search,
    )

    matcher = chinese_search if text.startswith("/搜索") else search
    result = parse(matcher, text)
    state = {}
    session = Session(
        self_id="1001",
        adapter="Telegram",
        scope="Telegram",
        user=User(id="42"),
        scene=Scene(id="42", type=SceneType.PRIVATE),
    )
    await parse_query(matcher=matcher(), session=session, result=result, state=state)
    assert state["search_kind"] == kind
    assert state["search_query"] == query


@pytest.mark.parametrize(
    ("text", "subcommand"),
    [
        ("/auth", None),
        ("/auth check", "check"),
        ("/授权 检查", "check"),
        ("/auth revoke", "revoke"),
        ("/授权 撤销", "revoke"),
    ],
)
def test_auth_main_and_subcommands(text, subcommand):
    from src.plugins.github.plugins.github_auth import auth

    result = parse(auth, text)
    assert set(result.subcommands) == ({subcommand} if subcommand else set())


async def test_chinese_label_alias_preserves_shell_backslashes():
    from src.plugins.github.plugins.github_reply import label

    state = {}
    await label.parse_arg(
        state=state,
        user=None,
        tag=None,
        text=parse_reply_text(
            label.label, r'/添加标签 octocat/Hello-World#12 "path\\\\name" bug'
        ),
    )
    assert state["labels"] == [r"path\\name", "bug"]
