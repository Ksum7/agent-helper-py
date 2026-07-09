from datetime import UTC, datetime

from langchain_core.tools import tool


@tool
def get_current_time() -> str:
    """Return the current date and time in ISO format."""
    return datetime.now(UTC).isoformat()
