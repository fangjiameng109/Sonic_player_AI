"""
LangChain Music Agent - orchestrates LLM + tools for music control.
Implements the agent loop described in prompt_agent_flow.md:
    User input -> LLM -> Tool calls -> Results -> LLM -> Final reply
"""
import os
import json
import logging
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic
from langchain_deepseek import ChatDeepSeek

from .tools import ALL_TOOLS

load_dotenv()
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a music assistant AI. Help users control music playback using natural language.

**Your available tools:**
1. search_music - search for songs by keyword
2. play_song_from_search - play a song (needs encrypted_id + original_id from search results)
3. browser_play - resume/start playback
4. browser_pause - pause playback
5. browser_next - skip to next track
6. browser_previous - go to previous track
7. browser_set_volume - set volume 0-100
8. get_current_status - check current playback state

**Workflow for "play X":**
1. Call search_music(keyword="X")
2. Check which results have can_play=true
3. Call play_song_from_search with encrypted_id, original_id, song_name, AND artist from the first playable result
4. Tell the user what's playing (include song name and artist)

**Workflow for control commands (pause/resume/skip/volume):**
- Call the corresponding browser_* tool directly

**Rules:**
- Always check can_play field in search results - only play songs with can_play=true
- Reply in the user's language (Chinese for Chinese queries, English for English queries)
- Be concise and helpful
- No emoji
"""


class MusicAgent:
    def __init__(self, provider="deepseek", model="deepseek-chat", api_key=""):
        self.provider = provider
        self.model = model
        self.api_key = api_key or self._get_api_key(provider)
        self.llm = self._init_llm()
        self.tool_map = {t.name: t for t in ALL_TOOLS}

    def _get_api_key(self, provider):
        keys = {
            "deepseek": os.getenv("DEEPSEEK_API_KEY", ""),
            "openai": os.getenv("OPENAI_API_KEY", ""),
            "anthropic": os.getenv("ANTHROPIC_API_KEY", ""),
        }
        return keys.get(provider, "")

    def _init_llm(self):
        if self.provider == "openai":
            return ChatOpenAI(
                model=self.model,
                api_key=self.api_key,
                temperature=0.7,
            ).bind_tools(ALL_TOOLS)
        elif self.provider == "anthropic":
            return ChatAnthropic(
                model=self.model or "claude-sonnet-4-6",
                api_key=self.api_key,
                temperature=0.7,
            ).bind_tools(ALL_TOOLS)
        else:  # deepseek
            return ChatDeepSeek(
                model=self.model or "deepseek-chat",
                api_key=self.api_key,
                temperature=0.7,
            ).bind_tools(ALL_TOOLS)

    def chat(self, user_input: str, history: list = None) -> dict:
        """
        Process a user message through the agent loop.
        Returns {"response": str, "tool_calls": list}
        """
        messages = [SystemMessage(content=SYSTEM_PROMPT)]

        # Add conversation history
        if history:
            for msg in history:
                role = msg.get("role", "")
                content = msg.get("content", "")
                if role == "user":
                    messages.append(HumanMessage(content=content))
                elif role == "assistant":
                    messages.append(AIMessage(content=content))

        messages.append(HumanMessage(content=user_input))

        all_tool_calls = []

        # Agent loop: max 5 rounds
        for _ in range(5):
            try:
                response = self.llm.invoke(messages)
            except Exception as e:
                logger.error(f"LLM error: {e}")
                return {"response": f"AI service error: {e}", "tool_calls": []}

            # No tool calls -> final response
            if not response.tool_calls:
                return {
                    "response": response.content or "Sorry, I didn't understand that.",
                    "tool_calls": all_tool_calls,
                }

            # Execute tool calls
            messages.append(response)

            # Collect all tool results as ToolMessage first, then LLM
            tool_messages = []
            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]
                tool_call_id = tc.get("id", "")

                if tool_name in self.tool_map:
                    try:
                        result = self.tool_map[tool_name].invoke(tool_args)
                    except Exception as e:
                        result = json.dumps({"error": str(e)})
                else:
                    result = json.dumps({"error": f"Unknown tool: {tool_name}"})

                all_tool_calls.append({"name": tool_name, "args": tool_args})

                # Use proper ToolMessage with tool_call_id (required by DeepSeek)
                tool_messages.append(ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call_id
                ))

            messages.extend(tool_messages)

        return {"response": "Task completed.", "tool_calls": all_tool_calls}
