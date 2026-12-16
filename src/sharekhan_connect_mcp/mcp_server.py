"""MCP stdio server for the Sharekhan API (official MCP Python SDK).

Read-only tools are always on. Tools that place, modify or cancel orders are
registered only when SHAREKHAN_ENABLE_TRADING=1 is set in the environment.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from typing import Annotated, Any, Dict, Literal, Optional

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .client import SharekhanClient
from .config import Settings
from .session import SharekhanSessionManager

TRADING_FLAG = "SHAREKHAN_ENABLE_TRADING"
TRADING_TOOLS = ("place_order", "modify_order", "cancel_order")

# Input types. Every tool argument goes through one of these.
Exchange = Annotated[
    str, Field(pattern=r"^[A-Z]{2,5}$", description="Exchange code, e.g. NSE or BSE")
]
ScripCode = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9._-]{1,32}$",
        description="Security (scrip) code as used by Sharekhan",
    ),
]
OrderId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$", description="Sharekhan order ID")
]
Quantity = Annotated[int, Field(ge=1, le=1_000_000, description="Number of shares")]
Price = Annotated[float, Field(gt=0, le=10_000_000, description="Limit price in INR")]
RequestToken = Annotated[
    str,
    Field(
        min_length=8,
        max_length=4096,
        pattern=r"^[A-Za-z0-9._~+/=-]+$",
        description="request_token returned to the redirect URI after login",
    ),
]

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
LOCAL_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

TRADING_NOTE = (
    " REAL MONEY: this sends a live order instruction to your Sharekhan account. "
    f"Disabled by default; only available when {TRADING_FLAG}=1 is set."
)


def trading_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """Return True only when the trading flag is exactly '1' or 'true'."""
    value = (env if env is not None else os.environ).get(TRADING_FLAG, "")
    return value.strip().lower() in ("1", "true")


def _ok(data: Any) -> Dict[str, Any]:
    return {"status": "success", "data": data}


def build_server(
    settings: Settings,
    client: Optional[SharekhanClient] = None,
    env: Optional[Dict[str, str]] = None,
) -> MCPServer:
    """Build the MCP server. `client` and `env` are injectable for tests."""
    client = client or SharekhanClient(
        api_key=settings.sharekhan_api_key,
        secret_key=settings.sharekhan_secret_key,
        vendor_key=settings.sharekhan_vendor_key,
    )
    session = SharekhanSessionManager(
        client,
        customer_id=settings.sharekhan_customer_id,
        version_id=str(settings.sharekhan_version_id or "null"),
        state=settings.sharekhan_state,
    )
    customer_id = settings.sharekhan_customer_id
    allow_trading = trading_enabled(env)

    mcp = MCPServer(
        name="sharekhan-connect-mcp",
        title="Sharekhan Connect",
        version=__version__,
        instructions=(
            "Read-only access to a Sharekhan brokerage account: holdings, positions, "
            "orders, trades and market data. Call get_login_url, let the user log in, "
            "then call authenticate with the request_token. "
            + (
                "Trading tools are ENABLED: always confirm every order with the user."
                if allow_trading
                else f"Trading tools are disabled (set {TRADING_FLAG}=1 to enable)."
            )
        ),
    )

    def require_auth() -> None:
        if not session.is_token_valid():
            raise ValueError(
                "Not authenticated. Call get_login_url, log in, then authenticate."
            )

    # ---- Session tools -------------------------------------------------
    @mcp.tool(
        title="Get Sharekhan login URL",
        description="Return the Sharekhan login URL. Builds a URL locally; no API call.",
        annotations=LOCAL_READ_ONLY,
    )
    def get_login_url() -> Dict[str, Any]:
        return _ok({"login_url": session.get_login_url()})

    @mcp.tool(
        title="Authenticate with request token",
        description=(
            "Exchange the request_token from the login redirect for an access token. "
            "The token is held in memory only."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    def authenticate(request_token: RequestToken) -> Dict[str, Any]:
        if not session.authenticate(request_token, customer_id):
            raise ValueError("Authentication failed")
        return {"status": "success", "message": "Authenticated"}

    @mcp.tool(
        title="Authentication status",
        description="Report whether the server holds a valid access token.",
        annotations=LOCAL_READ_ONLY,
    )
    def auth_status() -> Dict[str, Any]:
        return _ok(
            {
                "authenticated": session.is_token_valid(),
                "trading_enabled": allow_trading,
            }
        )

    @mcp.tool(
        title="Log out",
        description="Forget the in-memory access token. No API call.",
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def logout() -> Dict[str, Any]:
        session.logout()
        return {"status": "success", "message": "Logged out"}

    # ---- Read-only account and market tools ----------------------------
    @mcp.tool(
        title="Get holdings",
        description="List holdings for the configured customer. Read-only.",
        annotations=READ_ONLY,
    )
    def get_holdings() -> Dict[str, Any]:
        require_auth()
        return _ok(client.holdings(customer_id))

    @mcp.tool(
        title="Get positions",
        description="List open positions for the configured customer. Read-only.",
        annotations=READ_ONLY,
    )
    def get_positions() -> Dict[str, Any]:
        require_auth()
        return _ok(client.positions(customer_id))

    @mcp.tool(
        title="Get order book",
        description="List orders for the configured customer. Read-only.",
        annotations=READ_ONLY,
    )
    def get_orders() -> Dict[str, Any]:
        require_auth()
        return _ok(client.orders(customer_id))

    @mcp.tool(
        title="Get trades",
        description="List executed trades for the configured customer. Read-only.",
        annotations=READ_ONLY,
    )
    def get_trades() -> Dict[str, Any]:
        require_auth()
        return _ok(client.trades(customer_id))

    @mcp.tool(
        title="Get market quote",
        description="Get the current quote for one security. Read-only.",
        annotations=READ_ONLY,
    )
    def get_quote(exchange: Exchange, scrip_code: ScripCode) -> Dict[str, Any]:
        require_auth()
        return _ok(client.quote(exchange, scrip_code))

    @mcp.tool(
        title="Get historical data",
        description="Get historical candles for one security. Read-only.",
        annotations=READ_ONLY,
    )
    def get_historical_data(
        exchange: Exchange,
        scrip_code: ScripCode,
        interval: Literal[
            "1minute", "5minute", "15minute", "30minute", "60minute", "day"
        ],
        from_date: date,
        to_date: date,
    ) -> Dict[str, Any]:
        if from_date > to_date:
            raise ValueError("from_date must be on or before to_date")
        if to_date > date.today():
            raise ValueError("to_date cannot be in the future")
        require_auth()
        return _ok(
            client.historical_data(exchange, scrip_code, interval, from_date, to_date)  # type: ignore[arg-type]
        )

    # ---- Trading tools (registered only behind the flag) ----------------
    if not allow_trading:
        return mcp

    @mcp.tool(
        title="Place order (REAL MONEY)",
        description="Place a new BUY or SELL order." + TRADING_NOTE,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    def place_order(
        exchange: Exchange,
        scrip_code: ScripCode,
        transaction_type: Literal["BUY", "SELL"],
        quantity: Quantity,
        order_type: Literal["MARKET", "LIMIT"],
        product: Literal["CNC", "MIS", "NRML"],
        price: Optional[Price] = None,
        validity: Literal["DAY", "IOC"] = "DAY",
    ) -> Dict[str, Any]:
        if order_type == "LIMIT" and price is None:
            raise ValueError("price is required for LIMIT orders")
        if order_type == "MARKET" and price is not None:
            raise ValueError("price must be omitted for MARKET orders")
        require_auth()
        params: Dict[str, Any] = {
            "exchange": exchange,
            "scrip_code": scrip_code,
            "quantity": quantity,
            "transaction_type": transaction_type,
            "order_type": order_type,
            "product": product,
            "validity": validity,
            "customer_id": customer_id,
        }
        if price is not None:
            params["price"] = price
        return _ok(client.place_order(params))

    @mcp.tool(
        title="Modify order (REAL MONEY)",
        description="Change price, quantity or type of an open order." + TRADING_NOTE,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    def modify_order(
        order_id: OrderId,
        price: Optional[Price] = None,
        quantity: Optional[Quantity] = None,
        order_type: Optional[Literal["MARKET", "LIMIT"]] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            k: v
            for k, v in (
                ("price", price),
                ("quantity", quantity),
                ("order_type", order_type),
            )
            if v is not None
        }
        if not params:
            raise ValueError("Give at least one of price, quantity or order_type")
        require_auth()
        return _ok(client.modify_order(order_id, params))

    @mcp.tool(
        title="Cancel order (REAL MONEY)",
        description="Cancel an open order." + TRADING_NOTE,
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    def cancel_order(order_id: OrderId) -> Dict[str, Any]:
        require_auth()
        return _ok(client.cancel_order(order_id))

    return mcp


def main() -> None:
    """Run the MCP server over stdio. Credentials come from env vars only."""
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "WARNING").upper())
    try:
        settings = Settings(_env_file=None)  # type: ignore[call-arg]
    except Exception as exc:  # pydantic.ValidationError
        missing = ", ".join(
            str(e.get("loc", ("?",))[0]).upper()
            for e in getattr(exc, "errors", lambda: [])()
        )
        print(
            f"sharekhan-connect-mcp: invalid or missing env vars: {missing or exc}. "
            "Required: SHAREKHAN_API_KEY, SHAREKHAN_SECRET_KEY, SHAREKHAN_CUSTOMER_ID.",
            file=sys.stderr,
        )
        sys.exit(2)
    build_server(settings).run("stdio")
