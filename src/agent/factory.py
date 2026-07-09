from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from src.config import settings


def create_chat_agent(tools: list[BaseTool], system_prompt: str):
    """Create a LangGraph ReAct agent bound to the vLLM-compatible model."""
    model = ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key="sk-not-needed",
        base_url=settings.LLM_URL,
        temperature=0.3,
        max_tokens=3000,
        streaming=True,
    )

    return create_react_agent(model, tools, prompt=system_prompt)
