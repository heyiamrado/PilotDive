import json

import openai

from ..tools import PROMPT, TOOLS, Call, Result, Turn
from .used import Used, nice


class GPT:
    def __init__(self, model: str, effort: str | None = None):
        self.client = openai.OpenAI()
        self.model = model
        self.used = Used()
        self.extra = {"reasoning": {"effort": effort}} if effort else {}
        self.tools = [
            {"type": "function", "name": t["name"], "description": t["description"], "parameters": t["schema"]}
            for t in TOOLS
        ]
        self.items = []

    def start(self, task: str):
        self.items.append({"role": "user", "content": task})

    def boost(self) -> bool:
        return False

    def about(self) -> str:
        return f"AI: {nice(self.model)}"

    def warm(self):
        pass

    def relax(self) -> bool:
        return False

    def clear(self):
        self.items = []
        self.used.close()

    def think(self, guide: str, text: str, schema: dict) -> str:
        return ""

    def small(self, guide: str, text: str, schema: dict, image: str | None = None) -> str:
        return ""

    def reflect(self):
        return lambda question: ""

    def step(self) -> Turn:
        self.used.add(self.model)
        r = self.client.responses.create(
            model=self.model,
            instructions=PROMPT,
            input=self.items,
            tools=self.tools,
            **self.extra,
        )
        self.items += r.output
        calls = [Call(o.call_id, o.name, json.loads(o.arguments or "{}")) for o in r.output if o.type == "function_call"]
        return Turn(r.output_text, calls)

    def reply(self, results: list[Result], note: str = ""):
        for r in results:
            self.items.append({"type": "function_call_output", "call_id": r.id, "output": r.text})
        images = [r.image for r in results if r.image]
        if images:
            content = [{"type": "input_image", "image_url": f"data:image/jpeg;base64,{i}"} for i in images]
            self.items.append({"role": "user", "content": content})
        if note:
            self.items.append({"role": "user", "content": note})
