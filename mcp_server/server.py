"""Shop MCP server (stdio). Read-only: it cannot change orders, prices or money."""
import sys
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mcp_server import logic  # noqa: E402

mcp = FastMCP("shop", log_level="WARNING")


@mcp.tool()
def get_order(
    order_id: Annotated[str, Field(pattern=r"^\d{3,8}$", description="Order number, digits only")],
) -> dict:
    """Order status in the demo shop database (a stand-in for a CRM).
    Returns JSON: found=false if there is no such order, otherwise status and delivery_slot.
    Never returns personal data."""
    return logic.get_order(order_id)


@mcp.tool()
def check_return(
    days: Annotated[int | None, Field(ge=0, le=365, description="Days passed; null if unknown")],
    opened: Annotated[bool, Field(description="Whether the package was opened")],
    defect: Annotated[bool | None, Field(description="Whether there is a defect; null if the customer did not say")],
) -> dict:
    """Checks against the policy whether the item can be returned. The result is final."""
    return logic.check_return(days, opened, defect)


if __name__ == "__main__":
    mcp.run()
