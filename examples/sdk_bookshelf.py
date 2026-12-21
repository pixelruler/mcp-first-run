"""Optional integration fixture: requires the official mcp==1.29.0 Python SDK."""
from importlib.metadata import version

if version("mcp") != "1.29.0":
    raise SystemExit("Use the reviewed mcp==1.29.0 SDK for this fixture")

from mcp.server.fastmcp import FastMCP

server = FastMCP("sdk-bookshelf")


@server.tool()
def find_book(title: str) -> str:
    """Find a title in a tiny sample shelf."""
    return title


if __name__ == "__main__":
    server.run(transport="stdio")
