"""MCP server for QueryOpt — SQL query analysis tool."""
from mcp.server.fastmcp import FastMCP
from . import QueryOptimizer

mcp = FastMCP("queryopt")
_optimizer = QueryOptimizer()


@mcp.tool()
def analyze_sql(query: str) -> dict:
    """Analyze a SQL query for slow query risk, N+1, missing indexes, and optimization tips."""
    return _optimizer.analyze(query)


@mcp.tool()
def is_risky_query(query: str) -> bool:
    """Quick check: does this SQL query have medium or high slow-query risk?"""
    return _optimizer.is_risky(query)


if __name__ == "__main__":
    mcp.run(transport="stdio")
