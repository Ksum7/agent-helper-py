import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from src.config import settings


class _ExecuteCodeInput(BaseModel):
    code: str = Field(
        description=(
            "Python code to execute in the sandbox. "
            "Can include print statements and a trailing expression."
        ),
        max_length=10000,
    )


@tool(args_schema=_ExecuteCodeInput)
async def execute_code(code: str) -> str:
    """Executes Python code in a secure isolated sandbox environment.

    Available: standard Python builtins, math, string/collection expressions, print().
    Not available: os, sys, subprocess, socket, filesystem access, network access.

    The code will timeout after 5 seconds. Returns printed output and the value of a
    trailing expression, if any.
    """
    if not settings.SANDBOX_URL:
        return "Error: SANDBOX_URL not configured"

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                f"{settings.SANDBOX_URL}/execute",
                json={"code": code},
            )
            response.raise_for_status()
            data = response.json()

        error = data.get("error")
        if error:
            return f"Execution error: {error}"

        output = data.get("output", "")
        result = data.get("result")
        parts: list[str] = []
        if result is not None:
            parts.append(f"Result: {result}")
        if output:
            parts.append(f"Output:\n{output}")
        return "\n".join(parts) or "Execution completed with no output"

    except Exception as exc:
        return f"Failed to execute code: {exc}"
