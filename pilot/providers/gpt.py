import json

import openai

from ..tools import PROMPT, TOOLS, Call, Result, Turn
from .used import Used, nice


def picture(data: str) -> dict:
    return {"type": "input_image", "image_url": f"data:image/jpeg;base64,{data}"}


class GPT:
    def __init__(self, model: str, effort: str | None = None, key: str | None = None):
        self.client = openai.OpenAI(api_key=key or None)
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
        return self.small(guide, text, schema)

    def small(self, guide: str, text: str, schema: dict, image: str | None = None) -> str:
        content = [*([picture(image)] if image else []), {"type": "input_text", "text": text}]
        r = self.client.responses.create(
            model=self.model,
            instructions=guide,
            input=[{"role": "user", "content": content}],
            text={"format": {"type": "json_schema", "name": "answer", "schema": schema, "strict": True}},
            **self.extra,
        )
        return r.output_text

    def reflect(self):
        talk = [*self.items]
        return lambda question: self.client.responses.create(model=self.model, instructions=PROMPT, input=[*talk, {"role": "user", "content": question}], tools=self.tools, **self.extra).output_text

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
            content = [picture(i) for i in images]
            self.items.append({"role": "user", "content": content})
        if note:
            self.items.append({"role": "user", "content": note})
