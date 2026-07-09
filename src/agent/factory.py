from langchain.agents import create_agent
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI

from src.config import settings
from src.llm.callbacks import get_langfuse_handlers


def create_chat_agent(tools: list[BaseTool], system_prompt: str):
    """Create a LangGraph ReAct agent bound to the vLLM-compatible model."""
    model = ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key="sk-not-needed",
        base_url=settings.LLM_URL,
        temperature=0.3,
        max_tokens=3000,
        streaming=True,
        callbacks=get_langfuse_handlers(),
    )

    return create_agent(model, tools, system_prompt=system_prompt)
