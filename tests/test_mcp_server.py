"""Tests for the MCP stdio server. No network: the Sharekhan client is a fake."""

import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List

import pytest

pytest.importorskip("mcp")

from mcp import Client  # noqa: E402

from sharekhan_connect_mcp.config import Settings  # noqa: E402
from sharekhan_connect_mcp.mcp_server import (  # noqa: E402
    TRADING_FLAG,
    TRADING_TOOLS,
    build_server,
    trading_enabled,
)

FAKE_ENV = {
    "SHAREKHAN_API_KEY": "fake-api-key-for-tests",
    "SHAREKHAN_SECRET_KEY": "fake-secret-for-tests",
    "SHAREKHAN_CUSTOMER_ID": "1000001",
}


class FakeClient:
    """Records calls instead of talking to Sharekhan."""

    def __init__(self) -> None:
        self.api_key = "fake"
        self.vendor_key = None
        self.access_token = None
        self.session_token = None
        self.calls: List[tuple] = []

    def login_url(self, **kw: Any) -> str:
        return "https://example.invalid/login"

    def holdings(self, cid: str) -> List[Dict[str, Any]]:
        self.calls.append(("holdings", cid))
        return [{"scrip": "TEST", "qty": 1}]

    def place_order(self, params: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append(("place_order", params))
        return {"order_id": "FAKE1"}

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        self.calls.append(("cancel_order", order_id))
        return {"order_id": order_id}


def settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        sharekhan_api_key=FAKE_ENV["SHAREKHAN_API_KEY"],
        sharekhan_secret_key=FAKE_ENV["SHAREKHAN_SECRET_KEY"],
        sharekhan_customer_id=FAKE_ENV["SHAREKHAN_CUSTOMER_ID"],
    )


def make(env: Dict[str, str]):
    client = FakeClient()
    server = build_server(settings(), client=client, env=env)  # type: ignore[arg-type]
    return server, client


async def list_tools(server) -> Dict[str, Any]:
    async with Client(server) as c:
        return {t.name: t for t in (await c.list_tools()).tools}


async def call(server, name: str, args: Dict[str, Any]):
    async with Client(server) as c:
        return await c.call_tool(name, args)


def test_trading_flag_parsing() -> None:
    assert not trading_enabled({})
    assert not trading_enabled({TRADING_FLAG: "0"})
    assert not trading_enabled({TRADING_FLAG: "yes"})
    assert trading_enabled({TRADING_FLAG: "1"})
    assert trading_enabled({TRADING_FLAG: "true"})


def test_trading_tools_hidden_when_flag_off() -> None:
    server, _ = make({})
    tools = asyncio.run(list_tools(server))
    for name in TRADING_TOOLS:
        assert name not in tools, f"{name} must be hidden without {TRADING_FLAG}=1"
    assert "get_holdings" in tools


def test_trading_tool_call_refused_when_flag_off() -> None:
    server, client = make({})
    result = asyncio.run(
        call(
            server,
            "place_order",
            {
                "exchange": "NSE",
                "scrip_code": "TEST",
                "transaction_type": "BUY",
                "quantity": 1,
                "order_type": "MARKET",
                "product": "CNC",
            },
        )
    )
    assert result.is_error
    text = " ".join(getattr(c, "text", "") for c in result.content).lower()
    assert "unknown tool" in text or "not found" in text, text
    assert not any(c[0] == "place_order" for c in client.calls)


def test_trading_tools_listed_and_marked_when_flag_on() -> None:
    server, _ = make({TRADING_FLAG: "1"})
    tools = asyncio.run(list_tools(server))
    for name in TRADING_TOOLS:
        t = tools[name]
        assert t.annotations.destructive_hint is True
        assert t.annotations.read_only_hint is False
        assert TRADING_FLAG in t.description and "REAL MONEY" in t.description


def test_every_tool_has_title_and_all_hints() -> None:
    server, _ = make({TRADING_FLAG: "1"})
    tools = asyncio.run(list_tools(server))
    assert len(tools) == 13
    for name, t in tools.items():
        a = t.annotations
        assert t.title, name
        for hint in (
            "read_only_hint",
            "destructive_hint",
            "idempotent_hint",
            "open_world_hint",
        ):
            assert getattr(a, hint) is not None, f"{name}.{hint}"
        if name.startswith("get_") or name == "auth_status":
            assert a.read_only_hint is True and a.destructive_hint is False, name


def test_read_tools_require_auth() -> None:
    server, client = make({})
    result = asyncio.run(call(server, "get_holdings", {}))
    assert result.is_error
    assert client.calls == []


@pytest.mark.parametrize(
    "args",
    [
        {"quantity": 0},
        {"quantity": -5},
        {"exchange": "nse; drop"},
        {"scrip_code": "../../etc"},
        {"transaction_type": "SHORT"},
        {"order_type": "LIMIT"},  # LIMIT without price
        {"order_type": "MARKET", "price": 10.0},
        {"price": -1.0, "order_type": "LIMIT"},
    ],
)
def test_place_order_input_validation(args: Dict[str, Any]) -> None:
    server, client = make({TRADING_FLAG: "1"})
    base = {
        "exchange": "NSE",
        "scrip_code": "TEST",
        "transaction_type": "BUY",
        "quantity": 1,
        "order_type": "MARKET",
        "product": "CNC",
    }
    base.update(args)
    result = asyncio.run(call(server, "place_order", base))
    assert result.is_error
    assert client.calls == []


def test_historical_date_validation() -> None:
    server, _ = make({})
    today = datetime.now().date()
    bad = {
        "exchange": "NSE",
        "scrip_code": "TEST",
        "interval": "day",
        "from_date": str(today),
        "to_date": str(today - timedelta(days=3)),
    }
    assert asyncio.run(call(server, "get_historical_data", bad)).is_error
    bad2 = dict(bad, interval="2years", to_date=str(today))
    assert asyncio.run(call(server, "get_historical_data", bad2)).is_error


def test_customer_id_is_not_a_tool_argument() -> None:
    server, _ = make({TRADING_FLAG: "1"})
    tools = asyncio.run(list_tools(server))
    for name, t in tools.items():
        assert "customer_id" not in json.dumps(t.input_schema), name


def test_stdio_smoke_initialize_and_list(tmp_path) -> None:
    """Real subprocess, raw JSON-RPC: initialize + tools/list with fake env values."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("SHAREKHAN_")}
    env.update(FAKE_ENV)
    msgs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "from sharekhan_connect_mcp.mcp_server import main; main()",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=env,
        cwd=tmp_path,  # no .env file here
    )
    replies: Dict[int, Any] = {}
    try:
        assert proc.stdin and proc.stdout
        for m in msgs:
            proc.stdin.write(json.dumps(m) + "\n")
            proc.stdin.flush()
            if "id" in m:
                reply = json.loads(proc.stdout.readline())
                replies[reply["id"]] = reply
    finally:
        proc.kill()
        proc.wait(timeout=10)
    assert replies[1]["result"]["serverInfo"]["name"] == "sharekhan-connect-mcp"
    names = {t["name"] for t in replies[2]["result"]["tools"]}
    assert "get_holdings" in names
    assert not names & set(TRADING_TOOLS)
