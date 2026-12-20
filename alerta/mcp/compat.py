try:
    from mcp.server.mcpserver import MCPServer as FastMCP
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:
    from mcp.server.fastmcp import FastMCP  # type: ignore
    from mcp.server.fastmcp.exceptions import ToolError  # type: ignore

__all__ = ['FastMCP', 'ToolError']
