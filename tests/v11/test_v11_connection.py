import json
import asyncio
from pathlib import Path
from typing import Optional

import pytest
from nonebug import App
from nonebot.drivers import Request, Response

import nonebot
from nonebot.adapters.onebot.v11 import Bot, Adapter
from nonebot.adapters.onebot.v12 import Adapter as V12Adapter
from nonebot.adapters.onebot.utils import normalize_ws_close_reason


@pytest.fixture(autouse=True)
def _clear_access_token_checkers():
    Adapter.access_token_checkers.clear()
    V12Adapter.access_token_checkers.clear()
    try:
        yield
    finally:
        Adapter.access_token_checkers.clear()
        V12Adapter.access_token_checkers.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoints", ["/onebot/v11/", "/onebot/v11/http", "/onebot/v11/http/"]
)
async def test_http(app: App, endpoints: str):
    with (Path(__file__).parent / "events.json").open("r") as f:
        test_events = json.load(f)

    adapter = nonebot.get_adapter(Adapter)

    async with app.test_server() as ctx:
        client = ctx.get_client()
        event = test_events[0]
        event.pop("_model")
        headers = {"X-Self-ID": "0", "Authorization": "Bearer test1"}
        resp = await client.post(endpoints, json=event, headers=headers)
        assert resp.status_code == 204
        bots = nonebot.get_bots()
        assert "0" in bots
        assert "0" in adapter.bots
        adapter.bot_disconnect(bots["0"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoints", ["/onebot/v11/", "/onebot/v11/ws", "/onebot/v11/ws/"]
)
async def test_ws(app: App, endpoints: str):
    adapter = nonebot.get_adapter(Adapter)

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {"X-Self-ID": "0", "Authorization": "Bearer test1"}
        async with client.websocket_connect(endpoints, headers=headers) as ws:
            assert "0" in nonebot.get_bots()
            assert "0" in adapter.bots
            await ws.close()

        await asyncio.sleep(1)
        assert "0" not in nonebot.get_bots()
        assert "0" not in adapter.bots


@pytest.mark.asyncio
async def test_ws_auth_default_rejected(app: App):
    async with app.test_server() as ctx:
        client = ctx.get_client()
        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws", headers={"X-Self-ID": "1000"}
            ):
                pass

        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={
                    "X-Self-ID": "1000",
                    "Authorization": "Bearer wrong-token",
                },
            ):
                pass


@pytest.mark.asyncio
async def test_ws_access_token_hook_sync(app: App, monkeypatch: pytest.MonkeyPatch):
    adapter = nonebot.get_adapter(Adapter)
    tokens = {"1001": "token-1001", "1002": "token-1002"}

    @Adapter.on_check_access_token
    def check_token(request: Request, token: Optional[str]) -> bool:
        self_id = request.headers.get("x-self-id")
        return bool(self_id and tokens.get(self_id) == token)

    async with app.test_server() as ctx:
        client = ctx.get_client()

        for self_id, token in tokens.items():
            headers = {"X-Self-ID": self_id, "Authorization": f"Bearer {token}"}
            async with client.websocket_connect(
                "/onebot/v11/ws", headers=headers
            ) as ws:
                assert self_id in nonebot.get_bots()
                assert self_id in adapter.bots
                await ws.close()

            await asyncio.sleep(0.2)
            assert self_id not in nonebot.get_bots()
            assert self_id not in adapter.bots

        # 错配 token 应被拒绝
        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={
                    "X-Self-ID": "1001",
                    "Authorization": "Bearer token-1002",
                },
            ):
                pass

        # 静态配置中的旧 token 应被钩子拒绝
        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={"X-Self-ID": "1001", "Authorization": "Bearer test1"},
            ):
                pass

        # 未配置全局静态 token 时，自定义钩子依然生效
        monkeypatch.setattr(adapter.onebot_config, "onebot_access_token", None)
        async with client.websocket_connect(
            "/onebot/v11/ws",
            headers={"X-Self-ID": "1001", "Authorization": "Bearer token-1001"},
        ) as ws:
            assert "1001" in adapter.bots
            await ws.close()
        await asyncio.sleep(0.2)
        assert "1001" not in adapter.bots

        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={"X-Self-ID": "1001", "Authorization": "Bearer wrong"},
            ):
                pass


@pytest.mark.asyncio
async def test_http_unaffected_by_access_token_hook(app: App):
    with (Path(__file__).parent / "events.json").open("r", encoding="utf-8") as f:
        test_events = json.load(f)

    adapter = nonebot.get_adapter(Adapter)

    @Adapter.on_check_access_token
    def always_deny(request: Request, token: Optional[str]) -> bool:
        return False

    async with app.test_server() as ctx:
        client = ctx.get_client()
        event = dict(test_events[0])
        event.pop("_model", None)
        headers = {"X-Self-ID": "1003"}
        resp = await client.post("/onebot/v11/http", json=event, headers=headers)
        assert resp.status_code == 204
        assert "1003" in adapter.bots
        adapter.bot_disconnect(adapter.bots["1003"])


@pytest.mark.asyncio
async def test_ws_access_token_hook_async_and_toctou(app: App):
    adapter = nonebot.get_adapter(Adapter)
    received: list[tuple[Optional[str], Optional[str]]] = []

    @Adapter.on_check_access_token
    async def async_check(request: Request, token: Optional[str]) -> bool:
        await asyncio.sleep(0)
        self_id = request.headers.get("x-self-id")
        received.append((self_id, token))
        return self_id == "1004" and token == "async-token"

    async with app.test_server() as ctx:
        client = ctx.get_client()

        async with client.websocket_connect(
            "/onebot/v11/ws",
            headers={"X-Self-ID": "1004", "Authorization": "Bearer async-token"},
        ) as ws:
            assert "1004" in adapter.bots
            await ws.close()
        await asyncio.sleep(0.2)
        assert "1004" not in adapter.bots

        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={"X-Self-ID": "1004"},
            ):
                pass

    assert received == [("1004", "async-token"), ("1004", None)]

    # 模拟异步鉴权挂起期间并发连入同一 X-Self-ID（TOCTOU 防护）
    Adapter.access_token_checkers.clear()
    injected_bot: Optional[Bot] = None

    @Adapter.on_check_access_token
    async def racing_check(request: Request, token: Optional[str]) -> bool:
        nonlocal injected_bot
        await asyncio.sleep(0)
        self_id = request.headers.get("x-self-id")
        assert self_id is not None
        if self_id not in adapter.bots:
            bot = Bot(adapter, self_id)
            injected_bot = bot
            adapter.bot_connect(bot)
        return True

    class _FakeWebSocket:
        def __init__(self, request: Request) -> None:
            self.request = request
            self.accepted = False
            self.closed: list[tuple[int, str]] = []

        async def accept(self) -> None:
            self.accepted = True

        async def close(self, code: int = 1000, reason: str = "") -> None:
            self.closed.append((code, reason))

    fake_ws = _FakeWebSocket(
        Request(
            "GET",
            "http://example.com/onebot/v11/ws",
            headers={"X-Self-ID": "1005", "Authorization": "Bearer race-token"},
        )
    )
    try:
        await adapter._handle_ws(fake_ws)  # type: ignore[arg-type]
        assert not fake_ws.accepted
        assert fake_ws.closed == [(1008, "Duplicate X-Self-ID")]
    finally:
        if injected_bot is not None and injected_bot.self_id in adapter.bots:
            adapter.bot_disconnect(injected_bot)


@pytest.mark.asyncio
async def test_ws_access_token_hook_custom_response_and_close_reason(app: App):
    assert normalize_ws_close_reason(None) == ""
    assert normalize_ws_close_reason(b"Bytes rejected") == "Bytes rejected"
    invalid_utf8 = normalize_ws_close_reason(b"\xff\xfeabc")
    assert invalid_utf8.endswith("abc")
    long_ascii = normalize_ws_close_reason("a" * 200)
    assert len(long_ascii.encode("utf-8")) == 123
    long_zh = normalize_ws_close_reason("拒绝原因" * 40)
    assert len(long_zh.encode("utf-8")) <= 123
    assert long_zh.encode("utf-8").decode("utf-8") == long_zh

    adapter = nonebot.get_adapter(Adapter)

    custom_responses = [
        Response(401, content="Custom rejected"),
        Response(403, content=b"Bytes rejected"),
        Response(401),
        Response(403, content="拒绝原因" * 40),
    ]

    for resp_to_return in custom_responses:
        Adapter.access_token_checkers.clear()

        def make_checker(resp: Response):
            def checker(request: Request, token: Optional[str]) -> Response:
                return resp

            return checker

        Adapter.on_check_access_token(make_checker(resp_to_return))

        direct_resp = await adapter._check_access_token(
            Request(
                "GET",
                "http://example.com/onebot/v11/ws",
                headers={"X-Self-ID": "1006", "Authorization": "Bearer any"},
            )
        )
        assert direct_resp is resp_to_return

        async with app.test_server() as ctx:
            client = ctx.get_client()
            with pytest.raises(AssertionError):
                async with client.websocket_connect(
                    "/onebot/v11/ws",
                    headers={"X-Self-ID": "1006", "Authorization": "Bearer any"},
                ):
                    pass


@pytest.mark.asyncio
async def test_ws_access_token_hook_fail_closed(app: App):
    adapter = nonebot.get_adapter(Adapter)

    @Adapter.on_check_access_token
    def raise_error(request: Request, token: Optional[str]) -> bool:
        raise RuntimeError("boom")

    err_resp = await adapter._check_access_token(
        Request(
            "GET",
            "http://example.com/onebot/v11/ws",
            headers={"X-Self-ID": "1007", "Authorization": "Bearer any"},
        )
    )
    assert err_resp is not None
    assert err_resp.status_code == 403
    assert err_resp.content == "Authorization failed"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v11/ws",
                headers={"X-Self-ID": "1007", "Authorization": "Bearer any"},
            ):
                pass

    for invalid_return in (None, "ok", 1):
        Adapter.access_token_checkers.clear()

        def make_bad_checker(val):
            def checker(request: Request, token: Optional[str]):
                return val

            return checker

        Adapter.on_check_access_token(make_bad_checker(invalid_return))  # type: ignore

        resp = await adapter._check_access_token(
            Request(
                "GET",
                "http://example.com/onebot/v11/ws",
                headers={"X-Self-ID": "1007", "Authorization": "Bearer any"},
            )
        )
        assert resp is not None
        assert resp.status_code == 403
        assert resp.content == "Authorization Header is invalid"

        resp_missing = await adapter._check_access_token(
            Request(
                "GET",
                "http://example.com/onebot/v11/ws",
                headers={"X-Self-ID": "1007"},
            )
        )
        assert resp_missing is not None
        assert resp_missing.status_code == 403
        assert resp_missing.content == "Missing Authorization Header"


@pytest.mark.asyncio
async def test_access_token_hook_order_short_circuit_dedup_and_isolation(app: App):
    adapter = nonebot.get_adapter(Adapter)
    calls: list[str] = []

    def first(request: Request, token: Optional[str]) -> bool:
        calls.append("first")
        return token == "good"

    async def second(request: Request, token: Optional[str]) -> bool:
        await asyncio.sleep(0)
        calls.append("second")
        return True

    # 装饰器应返回原函数且重复注册幂等去重
    assert Adapter.on_check_access_token(first) is first
    assert Adapter.on_check_access_token(first) is first
    assert Adapter.on_check_access_token(second) is second
    assert Adapter.access_token_checkers == [first, second]
    assert V12Adapter.access_token_checkers == []

    # 首个返回 False 时短路，第二个不执行
    resp = await adapter._check_access_token(
        Request(
            "GET",
            "http://example.com/onebot/v11/ws",
            headers={"Authorization": "Bearer bad"},
        )
    )
    assert resp is not None
    assert resp.status_code == 403
    assert calls == ["first"]

    # 两者均通过时按顺序执行
    calls.clear()
    resp_ok = await adapter._check_access_token(
        Request(
            "GET",
            "http://example.com/onebot/v11/ws",
            headers={"Authorization": "Bearer good"},
        )
    )
    assert resp_ok is None
    assert calls == ["first", "second"]

    # 首个返回自定义 Response 时短路
    Adapter.access_token_checkers.clear()
    calls.clear()

    def first_resp(request: Request, token: Optional[str]) -> Response:
        calls.append("first_resp")
        return Response(401, content="stop")

    Adapter.on_check_access_token(first_resp)
    Adapter.on_check_access_token(second)
    resp_custom = await adapter._check_access_token(
        Request("GET", "http://example.com/onebot/v11/ws")
    )
    assert resp_custom is not None
    assert resp_custom.status_code == 401
    assert resp_custom.content == "stop"
    assert calls == ["first_resp"]

    # 子类写时复制，不污染父类
    class SubAdapter(Adapter):
        pass

    def sub_checker(request: Request, token: Optional[str]) -> bool:
        return True

    SubAdapter.on_check_access_token(sub_checker)
    assert sub_checker in SubAdapter.access_token_checkers
    assert sub_checker not in Adapter.access_token_checkers
