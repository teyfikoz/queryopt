"""Packaging checks for optional extras."""
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib needs Python 3.11+")
def test_mcp_extra_pinned_below_2():
    """mcp_server uses mcp.server.fastmcp, which mcp 2.x removed."""
    import tomllib

    data = tomllib.loads((Path(__file__).resolve().parent.parent / "pyproject.toml").read_text())
    (req,) = data["project"]["optional-dependencies"]["mcp"]
    assert "<2" in req, req
