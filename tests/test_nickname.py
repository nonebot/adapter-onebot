from types import SimpleNamespace

import pytest

from nonebot.adapters.onebot.v11 import bot as v11
from nonebot.adapters.onebot.v12 import bot as v12


@pytest.mark.parametrize("adapter", [v11, v12], ids=["v11", "v12"])
@pytest.mark.parametrize(
    ("nicknames", "text", "expected"),
    [
        ({"小星", "小星星"}, "小星星， 你好", "你好"),
        ({"小星", "小星星"}, "小星 你好", "你好"),
        ({"小星", "小星星"}, "小星星你好", "你好"),
        ({"小星", "小星星"}, "小星你好", "你好"),
        ({"小星", "小星星"}, "小星星", ""),
        ({"星", "星星", "星星星"}, "星星你好", "你好"),
        ({"小星", "小星星"}, "你好小星星", None),
        ({"a.b", "a.b+"}, "a.b+，你好", "你好"),
        ({"a.b", "a.b+"}, "axb+，你好", None),
        ({"ab", "ABC", "abc"}, "AbC, ping", "ping"),
        (set(), "hello", None),
        # An empty nickname matches without consuming any text in "hello".
        ({""}, "hello", "hello"),
        ({"", "小星"}, "hello", "hello"),
        ({"", "小星"}, "小星你好", "你好"),
    ],
)
def test_nickname(adapter, nicknames, text, expected):
    config = SimpleNamespace(nickname=nicknames)
    event = SimpleNamespace(message=adapter.Message(text), to_me=False)
    adapter._check_nickname(SimpleNamespace(config=config), event)
    assert event.to_me == (expected is not None)
    assert event.message[0].data["text"] == (text if expected is None else expected)
