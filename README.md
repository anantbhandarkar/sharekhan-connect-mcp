# Sharekhan Connect MCP

<!-- mcp-name: io.github.anantbhandarkar/sharekhan-connect-mcp -->

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![CI](https://github.com/anantbhandarkar/sharekhan-connect-mcp/workflows/CI/badge.svg)](https://github.com/anantbhandarkar/sharekhan-connect-mcp/actions)

> **Unofficial project. Not affiliated with, endorsed by or supported by Sharekhan.**
> Use is at your own risk, with no warranty (see LICENSE). With trading enabled, this
> software can send real orders. Trading involves risk of financial loss.

An MCP server (stdio) that connects an AI assistant to the Sharekhan broker API. It is
built on the official MCP Python SDK (`mcp` 2.x) and targets MCP spec revision 2026-07-28.

**Read-only by default.** The assistant can read holdings, positions, orders, trades and
market data. It cannot place, modify or cancel orders unless you set
`SHAREKHAN_ENABLE_TRADING=1`.

MCP Registry name: `io.github.anantbhandarkar/sharekhan-connect-mcp`

## Install

```bash
uvx sharekhan-connect-mcp          # run without installing
pip install sharekhan-connect-mcp  # or install into an environment
```

Python 3.10 or newer is required.

## Configure your MCP client

Claude Desktop, Claude Code or any MCP client that runs stdio servers:

```json
{
  "mcpServers": {
    "sharekhan": {
      "command": "uvx",
      "args": ["sharekhan-connect-mcp"],
      "env": {
        "SHAREKHAN_API_KEY": "<your api key>",
        "SHAREKHAN_SECRET_KEY": "<your secret key>",
        "SHAREKHAN_CUSTOMER_ID": "<your numeric customer id>"
      }
    }
  }
}
```

## Environment variables

The stdio server reads configuration from environment variables only. It does not read
a `.env` file.

| Variable | Required | Secret | Meaning |
|---|---|---|---|
| `SHAREKHAN_API_KEY` | yes | yes | Sharekhan API key |
| `SHAREKHAN_SECRET_KEY` | yes | yes | Sharekhan secret key |
| `SHAREKHAN_CUSTOMER_ID` | yes | no | Numeric customer (login) ID. Every account tool uses this ID; the assistant cannot pass another one. |
| `SHAREKHAN_VENDOR_KEY` | no | yes | Vendor key, only for vendor login |
| `SHAREKHAN_VERSION_ID` | no | no | `1005` (default), `1006` or `null` |
| `SHAREKHAN_STATE` | no | no | OAuth state value |
| `SHAREKHAN_ENABLE_TRADING` | no | no | `1` registers the order tools. Any other value, or unset, keeps them off. |
| `LOG_LEVEL` | no | no | Log level on stderr (default `WARNING`) |

## Tools

| Tool | Read-only | Destructive | Idempotent | Open world |
|---|---|---|---|---|
| `get_login_url` | yes | no | yes | no |
| `authenticate` | no | no | no | yes |
| `auth_status` | yes | no | yes | no |
| `logout` | no | no | yes | no |
| `get_holdings` | yes | no | yes | yes |
| `get_positions` | yes | no | yes | yes |
| `get_orders` | yes | no | yes | yes |
| `get_trades` | yes | no | yes | yes |
| `get_quote` | yes | no | yes | yes |
| `get_historical_data` | yes | no | yes | yes |
| `place_order` (flag only) | no | **yes** | no | yes |
| `modify_order` (flag only) | no | **yes** | no | yes |
| `cancel_order` (flag only) | no | **yes** | yes | yes |

Login flow: call `get_login_url`, log in in your browser, copy the `request_token` from
the redirect, then call `authenticate`. The access token stays in memory only.

## Trading flag

Set `SHAREKHAN_ENABLE_TRADING=1` in the client `env` block only if you accept that the
assistant can send live orders. When the flag is off, the three order tools are not
registered: they do not appear in `tools/list` and a call to them fails. When the flag is
on, each order tool says "REAL MONEY" in its title and description and carries
`destructiveHint: true`, so a well-behaved client asks you before each call.

## Safety

- Read-only by default. Order tools exist only behind `SHAREKHAN_ENABLE_TRADING=1`.
- Credentials come from environment variables only. Nothing is written to disk.
- Every tool argument is validated: exchange and scrip codes by pattern, quantity
  1 to 1,000,000, price greater than 0, enums for side, order type, product, validity
  and interval, `LIMIT` needs a price, `MARKET` must not have one, date ranges must be
  ordered and not in the future.
- The customer ID comes from configuration, never from the assistant.
- Only `MARKET` and `LIMIT` order types are supported. Stop-loss orders are not.
- Always review each order the assistant proposes before you approve it.

## Legacy HTTP mode

`sharekhan-mcp --http` starts the older local REST API (FastAPI). It binds to
`127.0.0.1` by default, reads a `.env` file, and also refuses order tools unless
`SHAREKHAN_ENABLE_TRADING=1`. It has no authentication of its own: do not expose it to a
network. The Docker image runs this mode. MCP clients should use the stdio server above.

## Development

```bash
uv venv && uv pip install -e ".[test]"
.venv/bin/python -m pytest
```

The tests use a fake Sharekhan client. They make no network calls.

## License

MIT. See [LICENSE](LICENSE).
