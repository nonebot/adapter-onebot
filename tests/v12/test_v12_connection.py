import json
import asyncio
from pathlib import Path
from typing import Optional

import pytest
from nonebug import App
from nonebot.drivers import Request, Response

import nonebot
from nonebot.adapters.onebot.v11 import Adapter as V11Adapter
from nonebot.adapters.onebot.v12 import Adapter as V12Adapter


@pytest.fixture(autouse=True)
def _clear_access_token_checkers():
    V11Adapter.access_token_checkers.clear()
    V12Adapter.access_token_checkers.clear()
    try:
        yield
    finally:
        V11Adapter.access_token_checkers.clear()
        V12Adapter.access_token_checkers.clear()


with open(Path(__file__).parent / "events.json", encoding="utf8") as f:
    test_events = json.load(f)
    CONNECTION_META_EVENT = test_events[0]
    QQ_ONLINE_EVENT = test_events[1]
    QQ_OFFLINE_EVENT = test_events[2]
    PRIVATE_MESSAGE_EVENT = test_events[3]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoints", ["/onebot/v12/", "/onebot/v12/http", "/onebot/v12/http/"]
)
async def test_http(app: App, endpoints: str):
    adapter = nonebot.get_adapter(V12Adapter)

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "X-OneBot-Version": "12",
            "X-Impl": "test",
            "Authorization": "Bearer test2",
        }
        resp = await client.post(endpoints, json=PRIVATE_MESSAGE_EVENT, headers=headers)
        assert resp.status_code == 204
        bots = nonebot.get_bots()
        assert "0" in bots
        assert "0" in adapter.bots
        assert "2345678" not in bots

        resp = await client.post(endpoints, json=QQ_OFFLINE_EVENT, headers=headers)
        assert resp.status_code == 204
        bots = nonebot.get_bots()
        assert "0" not in bots
        assert "2345678" in bots
        assert "2345678" in adapter.bots

        adapter.bot_disconnect(bots["2345678"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoints", ["/onebot/v12/", "/onebot/v12/ws", "/onebot/v12/ws/"]
)
async def test_ws(app: App, endpoints: str):
    adapter = nonebot.get_adapter(V12Adapter)

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
            "Authorization": "Bearer test2",
        }
        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(CONNECTION_META_EVENT)

            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(1)
            bots = nonebot.get_bots()
            assert "0" in bots
            assert "2345678" not in bots

            await ws.send_json(QQ_OFFLINE_EVENT)
            await asyncio.sleep(1)
            bots = nonebot.get_bots()
            assert "0" not in bots
            assert "2345678" in bots
            await ws.close()

        await asyncio.sleep(1)
        assert "2345678" not in nonebot.get_bots()
        assert "2345678" not in adapter.bots


@pytest.mark.asyncio
async def test_ws_missing_connect_meta_event(app: App):
    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
            "Authorization": "Bearer test2",
        }
        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            with pytest.raises(Exception, match="close") as e:
                await ws.receive_json()
            assert e.value.args[0] == {
                "type": "websocket.close",
                "code": 1008,
                "reason": "Missing connect meta event",
            }


@pytest.mark.asyncio
async def test_ws_duplicate_bot(app: App):
    """测试连接两个相同 id 但协议不同的 bot"""

    adapter = nonebot.get_adapter(V11Adapter)

    # 先连接一个 v11 bot
    endpoints = "/onebot/v11/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {"X-Self-ID": "0"}
        with (Path(__file__).parent.parent / "v11" / "events.json").open(
            "r", encoding="utf8"
        ) as f:
            event = json.load(f)[0]
        resp = await client.post(endpoints, json=event, headers=headers)
        assert resp.status_code == 204
        assert "0" in nonebot.get_bots()

    # 再连接一个 v12 bot
    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
            "Authorization": "Bearer test2",
        }

        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(CONNECTION_META_EVENT)
            await ws.send_json(PRIVATE_MESSAGE_EVENT)

            with pytest.raises(Exception, match="close") as e:
                await ws.receive_json()
            assert e.value.args[0] == {
                "type": "websocket.close",
                "code": 1000,
                "reason": "",
            }

        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(CONNECTION_META_EVENT)
            await ws.send_json(QQ_ONLINE_EVENT)

            with pytest.raises(Exception, match="close") as e:
                await asyncio.wait_for(ws.receive_json(), 5)
            assert e.value.args[0] == {
                "type": "websocket.close",
                "code": 1000,
                "reason": "",
            }

    adapter.bot_disconnect(nonebot.get_bot("0"))


@pytest.mark.asyncio
async def test_http_auth_missing(app: App):
    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "X-OneBot-Version": "12",
            "X-Impl": "test",
        }
        resp = await client.post(endpoints, json=PRIVATE_MESSAGE_EVENT, headers=headers)
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_http_auth_header(app: App):
    adapter = nonebot.get_adapter(V12Adapter)

    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "X-OneBot-Version": "12",
            "X-Impl": "test",
            "Authorization": "Bearer test2",
        }
        resp = await client.post(endpoints, json=PRIVATE_MESSAGE_EVENT, headers=headers)
        assert resp.status_code == 204
        bots = nonebot.get_bots()
        assert "0" in bots
        assert "2345678" not in bots

        adapter.bot_disconnect(nonebot.get_bot("0"))


@pytest.mark.asyncio
async def test_http_auth_query(app: App):
    adapter = nonebot.get_adapter(V12Adapter)

    endpoints = "/onebot/v12/?access_token=test2"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "X-OneBot-Version": "12",
            "X-Impl": "test",
        }
        resp = await client.post(endpoints, json=PRIVATE_MESSAGE_EVENT, headers=headers)
        assert resp.status_code == 204
        bots = nonebot.get_bots()
        assert "0" in bots
        assert "2345678" not in bots

        adapter.bot_disconnect(nonebot.get_bot("0"))


@pytest.mark.asyncio
async def test_ws_auth_missing(app: App):
    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
        }
        with pytest.raises(AssertionError):
            async with client.websocket_connect(endpoints, headers=headers):
                pass


@pytest.mark.asyncio
async def test_ws_auth_header(app: App):
    endpoints = "/onebot/v12/"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
            "Authorization": "Bearer test2",
        }
        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(CONNECTION_META_EVENT)

            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(1)
            bots = nonebot.get_bots()
            assert "0" in bots
            assert "2345678" not in bots
            await ws.close()

        await asyncio.sleep(1)
        assert "0" not in nonebot.get_bots()


@pytest.mark.asyncio
async def test_ws_auth_query(app: App):
    endpoints = "/onebot/v12/?access_token=test2"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        headers = {
            "Sec-WebSocket-Protocol": "12.test",
        }
        async with client.websocket_connect(endpoints, headers=headers) as ws:
            await ws.send_json(CONNECTION_META_EVENT)

            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(1)
            bots = nonebot.get_bots()
            assert "0" in bots
            assert "2345678" not in bots
            await ws.close()

        await asyncio.sleep(1)
        assert "0" not in nonebot.get_bots()


@pytest.mark.asyncio
async def test_http_access_token_hook_sync_and_async(
    app: App, monkeypatch: pytest.MonkeyPatch
):
    adapter = nonebot.get_adapter(V12Adapter)
    tokens = {"impl-a": "token-a", "impl-b": "token-b"}

    @V12Adapter.on_check_access_token
    def sync_check(request: Request, token: Optional[str]) -> bool:
        impl = request.headers.get("X-Impl")
        return bool(impl and tokens.get(impl) == token)

    async with app.test_server() as ctx:
        client = ctx.get_client()

        # Header 差异化鉴权放行
        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={
                "X-OneBot-Version": "12",
                "X-Impl": "impl-a",
                "Authorization": "Bearer token-a",
            },
        )
        assert resp.status_code == 204
        assert "0" in adapter.bots
        adapter.bot_disconnect(adapter.bots["0"])

        # Query 参数差异化鉴权放行
        resp = await client.post(
            "/onebot/v12/http?access_token=token-b",
            json=PRIVATE_MESSAGE_EVENT,
            headers={"X-OneBot-Version": "12", "X-Impl": "impl-b"},
        )
        assert resp.status_code == 204
        assert "0" in adapter.bots
        adapter.bot_disconnect(adapter.bots["0"])

        # 静态旧值应被拒绝
        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={
                "X-OneBot-Version": "12",
                "X-Impl": "impl-a",
                "Authorization": "Bearer test2",
            },
        )
        assert resp.status_code == 403

        # 全局静态 token 为 None 时，自定义钩子仍生效
        monkeypatch.setattr(adapter.onebot_config, "onebot_access_token", None)
        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={
                "X-OneBot-Version": "12",
                "X-Impl": "impl-a",
                "Authorization": "Bearer token-a",
            },
        )
        assert resp.status_code == 204
        adapter.bot_disconnect(adapter.bots["0"])

        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={"X-OneBot-Version": "12", "X-Impl": "impl-a"},
        )
        assert resp.status_code == 403

    # 异步钩子测试
    V12Adapter.access_token_checkers.clear()

    @V12Adapter.on_check_access_token
    async def async_check(request: Request, token: Optional[str]) -> bool:
        await asyncio.sleep(0)
        return token == "async-v12"

    async with app.test_server() as ctx:
        client = ctx.get_client()

        resp = await client.post(
            "/onebot/v12/http?access_token=async-v12",
            json=PRIVATE_MESSAGE_EVENT,
            headers={"X-OneBot-Version": "12", "X-Impl": "test"},
        )
        assert resp.status_code == 204
        adapter.bot_disconnect(adapter.bots["0"])

        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={
                "X-OneBot-Version": "12",
                "X-Impl": "test",
                "Authorization": "Bearer wrong",
            },
        )
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_http_access_token_hook_custom_response_and_fail_closed(app: App):
    @V12Adapter.on_check_access_token
    def custom_resp(request: Request, token: Optional[str]) -> Response:
        return Response(401, content="Custom denied")

    async with app.test_server() as ctx:
        client = ctx.get_client()
        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={
                "X-OneBot-Version": "12",
                "X-Impl": "test",
                "Authorization": "Bearer any",
            },
        )
        assert resp.status_code == 401
        assert resp.text == "Custom denied"

    V12Adapter.access_token_checkers.clear()

    @V12Adapter.on_check_access_token
    def raise_error(request: Request, token: Optional[str]) -> bool:
        raise RuntimeError("v12 boom")

    async with app.test_server() as ctx:
        client = ctx.get_client()
        resp = await client.post(
            "/onebot/v12/http",
            json=PRIVATE_MESSAGE_EVENT,
            headers={"X-OneBot-Version": "12", "X-Impl": "test"},
        )
        assert resp.status_code == 403
        assert resp.text == "Authorization failed"

    for invalid_return in (None, "ok", 1):
        V12Adapter.access_token_checkers.clear()

        def make_bad_checker(val):
            def checker(request: Request, token: Optional[str]):
                return val

            return checker

        V12Adapter.on_check_access_token(make_bad_checker(invalid_return))  # type: ignore

        async with app.test_server() as ctx:
            client = ctx.get_client()
            resp = await client.post(
                "/onebot/v12/http",
                json=PRIVATE_MESSAGE_EVENT,
                headers={
                    "X-OneBot-Version": "12",
                    "X-Impl": "test",
                    "Authorization": "Bearer any",
                },
            )
            assert resp.status_code == 403
            assert resp.text == "Authorization Header is invalid"


@pytest.mark.asyncio
async def test_ws_access_token_hook_sync_and_async(app: App):
    protocol_tokens = {"12.impl-a": "ws-token-a", "12.impl-b": "ws-token-b"}

    @V12Adapter.on_check_access_token
    def sync_ws_check(request: Request, token: Optional[str]) -> bool:
        proto = request.headers.get("sec-websocket-protocol")
        return bool(proto and protocol_tokens.get(proto) == token)

    async with app.test_server() as ctx:
        client = ctx.get_client()

        # Header 方式通过
        async with client.websocket_connect(
            "/onebot/v12/ws",
            headers={
                "Sec-WebSocket-Protocol": "12.impl-a",
                "Authorization": "Bearer ws-token-a",
            },
        ) as ws:
            await ws.send_json(CONNECTION_META_EVENT)
            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(0.3)
            assert "0" in nonebot.get_bots()
            await ws.close()
        await asyncio.sleep(0.3)
        assert "0" not in nonebot.get_bots()

        # Query 方式通过
        async with client.websocket_connect(
            "/onebot/v12/ws?access_token=ws-token-b",
            headers={"Sec-WebSocket-Protocol": "12.impl-b"},
        ) as ws:
            await ws.send_json(CONNECTION_META_EVENT)
            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(0.3)
            assert "0" in nonebot.get_bots()
            await ws.close()
        await asyncio.sleep(0.3)
        assert "0" not in nonebot.get_bots()

        # 错配拒绝
        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v12/ws",
                headers={
                    "Sec-WebSocket-Protocol": "12.impl-a",
                    "Authorization": "Bearer ws-token-b",
                },
            ):
                pass

    # 异步钩子 WS 校验
    V12Adapter.access_token_checkers.clear()

    @V12Adapter.on_check_access_token
    async def async_ws_check(request: Request, token: Optional[str]) -> bool:
        await asyncio.sleep(0)
        return token == "ws-async-ok"

    async with app.test_server() as ctx:
        client = ctx.get_client()
        async with client.websocket_connect(
            "/onebot/v12/ws?access_token=ws-async-ok",
            headers={"Sec-WebSocket-Protocol": "12.test"},
        ) as ws:
            await ws.send_json(CONNECTION_META_EVENT)
            await ws.send_json(PRIVATE_MESSAGE_EVENT)
            await asyncio.sleep(0.3)
            assert "0" in nonebot.get_bots()
            await ws.close()
        await asyncio.sleep(0.3)
        assert "0" not in nonebot.get_bots()

        with pytest.raises(AssertionError):
            async with client.websocket_connect(
                "/onebot/v12/ws",
                headers={"Sec-WebSocket-Protocol": "12.test"},
            ):
                pass


@pytest.mark.asyncio
async def test_ws_access_token_hook_custom_response_and_close_reason(app: App):
    custom_responses = [
        Response(401),
        Response(403, content=b"Denied"),
        Response(403, content="拒绝原因" * 40),
    ]

    for resp_to_return in custom_responses:
        V12Adapter.access_token_checkers.clear()

        def make_checker(resp: Response):
            def checker(request: Request, token: Optional[str]) -> Response:
                return resp

            return checker

        V12Adapter.on_check_access_token(make_checker(resp_to_return))

        async with app.test_server() as ctx:
            client = ctx.get_client()
            with pytest.raises(AssertionError):
                async with client.websocket_connect(
                    "/onebot/v12/ws",
                    headers={
                        "Sec-WebSocket-Protocol": "12.test",
                        "Authorization": "Bearer any",
                    },
                ):
                    pass


@pytest.mark.asyncio
async def test_v12_access_token_hook_order_short_circuit_dedup_and_isolation(app: App):
    adapter = nonebot.get_adapter(V12Adapter)
    calls: list[str] = []

    def first(request: Request, token: Optional[str]) -> bool:
        calls.append("first")
        return token == "good"

    async def second(request: Request, token: Optional[str]) -> bool:
        await asyncio.sleep(0)
        calls.append("second")
        return True

    assert V12Adapter.on_check_access_token(first) is first
    assert V12Adapter.on_check_access_token(first) is first
    assert V12Adapter.on_check_access_token(second) is second
    assert V12Adapter.access_token_checkers == [first, second]
    assert V11Adapter.access_token_checkers == []

    # 首个返回 False 时短路
    resp = await adapter._check_access_token(
        Request("POST", "http://example.com/onebot/v12/http?access_token=bad")
    )
    assert resp is not None
    assert resp.status_code == 403
    assert calls == ["first"]

    # 均返回 True 时按顺序放行
    calls.clear()
    resp_ok = await adapter._check_access_token(
        Request("POST", "http://example.com/onebot/v12/http?access_token=good")
    )
    assert resp_ok is None
    assert calls == ["first", "second"]

    # 首个返回自定义 Response 时短路
    V12Adapter.access_token_checkers.clear()
    calls.clear()

    def first_resp(request: Request, token: Optional[str]) -> Response:
        calls.append("first_resp")
        return Response(401, content="v12 stop")

    V12Adapter.on_check_access_token(first_resp)
    V12Adapter.on_check_access_token(second)
    resp_custom = await adapter._check_access_token(
        Request("POST", "http://example.com/onebot/v12/http")
    )
    assert resp_custom is not None
    assert resp_custom.status_code == 401
    assert resp_custom.content == "v12 stop"
    assert calls == ["first_resp"]

    # 子类隔离
    class SubV12Adapter(V12Adapter):
        pass

    def sub_checker(request: Request, token: Optional[str]) -> bool:
        return True

    SubV12Adapter.on_check_access_token(sub_checker)
    assert sub_checker in SubV12Adapter.access_token_checkers
    assert sub_checker not in V12Adapter.access_token_checkers
