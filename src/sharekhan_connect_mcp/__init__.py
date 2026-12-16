"""
Sharekhan Connect MCP Package
A Model Context Protocol (MCP) server for Sharekhan trading APIs
"""

__version__ = "1.1.0"

from .client import SharekhanClient
from .server import SharekhanMCPServer
from .session import SharekhanSessionManager
from .tools import SharekhanMCPTools
from .websocket import SharekhanWebSocketClient

__author__ = "Sharekhan MCP Team"
__license__ = "MIT"

__all__ = [
    "SharekhanClient",
    "SharekhanMCPServer",
    "SharekhanMCPTools",
    "SharekhanSessionManager",
    "SharekhanWebSocketClient",
]
