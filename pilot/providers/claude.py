import anthropic
import httpx2

from ..spend import Spend
from ..tools import PROMPT, TOOLS, Call, Result, Turn
from .used import Used, nice


TRIM = {
    "edits": [
        {
            "type": "clear_tool_uses_20250919",
            "trigger": {"type": "input_tokens", "value": 40000},
            "keep": {"type": "tool_uses", "value": 3},
            "clear_at_least": {"type": "input_tokens", "value": 20000},
        }
    ]
}


LIMITS = httpx2.Limits(max_connections=10, max_keepalive_connections=4, keepalive_expiry=240)
STRONGER = "claude-sonnet-5-5"
THINKER = "claude-sonnet-5-6"
SYSTEM = [{"type": "text", "text": PROMPT, "cache_control": {"type": "ephemeral", "ttl": "1h"}}]


def quick(model: str) -> dict:
    if "haiku" in model:
        return {"thinking": {"type": "disabled"}}
    if "sonnet-5-5" in model:
        return {"thinking": {"type": "between_tools"}}
    return {}


class Claude:
    def __init__(self, model: str = "claude-haiku-5-5", effort: str = "low"):
        self.client = anthropic.Anthropic(http_client=anthropic.DefaultHttpxClient(limits=LIMITS))
        self.usual = model
        self.effort = effort
        self.spend = Spend()
        self.used = Used()
        self.use(model)
        self.tools = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in TOOLS]
        self.messages = []

    def start(self, task: str):
        text = {"type": "text", "text": task}
        if self.messages and self.messages[-1]["role"] == "user":
            self.messages[-1]["content"].append(text)
        else:
            self.messages.append({"role": "user", "content": [text]})

    def use(self, model: str):
        self.model = model
        self.thinking = quick(model)

    def boost(self) -> bool:
        if "haiku" not in self.model:
            return False
        self.use(STRONGER)
        return True

    def about(self) -> str:
        hard = f", {nice(STRONGER)} for hard tasks" if "haiku" in self.usual else ""
        return f"AI: {nice(self.usual)}{hard}"

    def warm(self):
        try:
            self.client.models.list(limit=1)
        except anthropic.APIError as e:
            print(f"no connection yet: {e!r}")

    def relax(self) -> bool:
        if self.model == self.usual:
            return False
        self.use(self.usual)
        return True

    def clear(self):
        self.messages = []
        self.used.close()
        self.use(self.usual)
        print(f"cost of this task: ${self.spend.task:.4f}")
        self.spend.task = 0.0

    def think(self, guide: str, text: str, schema: dict) -> str:
        self.used.add(THINKER)
        r = self.client.messages.create(
            model=THINKER,
            max_tokens=4000,
            system=guide,
            messages=[{"role": "user", "content": text}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        self.spend.add(r.model, r.usage)
        return next((b.text for b in r.content if b.type == "text"), "") if r.stop_reason == "end_turn" else ""

    def step(self) -> Turn:
        self.used.add(self.model)
        r = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM,
            tools=self.tools,
            messages=self.messages,
            cache_control={"type": "ephemeral"},
            output_config={"effort": self.effort},
            betas=["server-side-fallback-2026-07-01", "context-management-2025-06-27"],
            fallbacks="default",
            context_management=TRIM,
            **self.thinking,
        )
        self.spend.add(r.model, r.usage)
        self.used.add(r.model)
        if r.stop_reason == "refusal":
            return Turn("the model declined this request")
        self.messages.append({"role": "assistant", "content": r.content})
        text = " ".join(b.text for b in r.content if b.type == "text")
        calls = [Call(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"]
        return Turn(text, calls)

    def reply(self, results: list[Result], note: str = ""):
        content = [self.block(r) for r in results]
        if note:
            content.append({"type": "text", "text": note})
        self.messages.append({"role": "user", "content": content})

    def block(self, r: Result) -> dict:
        content = [{"type": "text", "text": r.text}]
        if r.image:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": r.image}})
        return {"type": "tool_result", "tool_use_id": r.id, "content": content, "is_error": r.error}
