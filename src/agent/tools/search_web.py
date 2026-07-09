import httpx
from langchain_core.tools import tool

from src.config import settings


@tool
async def search_web(query: str) -> str:
    """Search the web for current information about news, events, prices, availability,
    or any time-sensitive data. Use this for anything that requires up-to-date information
    beyond your training data."""
    if not settings.SEARCH_API_KEY:
        return "Search API key not configured"

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": settings.SEARCH_API_KEY},
            params={"q": query, "num": 5, "tbs": "qdr:m"},
        )
        response.raise_for_status()
        data = response.json()

    return "\n\n".join(
        f"{r['title']}\n{r.get('snippet', '')}\n{r.get('link', '')}"
        for r in data.get("organic", [])
    )
