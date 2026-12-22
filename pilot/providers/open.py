import json

import openai

from ..tools import PROMPT, TOOLS, Call, Result, Turn
from .used import Used


def picture(data: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}


class Open:
    def __init__(self, model: str, url: str, key: str | None = None):
        self.client = openai.OpenAI(base_url=url, api_key=key or "none")
        self.model = model
        self.used = Used()
        self.tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in TOOLS]
        self.clear()

    def start(self, task: str):
        self.messages.append({"role": "user", "content": task})

    def boost(self) -> bool:
        return False

    def relax(self) -> bool:
        return False

    def about(self) -> str:
        return f"AI: {self.model}"

    def warm(self):
        pass

    def clear(self):
        self.messages = [{"role": "system", "content": PROMPT}]
        self.used.close()

    def think(self, guide: str, text: str, schema: dict) -> str:
        self.used.add(self.model)
        return self.small(guide, text, schema)

    def small(self, guide: str, text: str, schema: dict, image: str | None = None) -> str:
        content = [picture(image), {"type": "text", "text": text}] if image else text
        r = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": guide}, {"role": "user", "content": content}],
            response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}},
        )
        return r.choices[0].message.content or ""

    def reflect(self):
        talk = [*self.messages]
        return lambda question: self.client.chat.completions.create(model=self.model, messages=[*talk, {"role": "user", "content": question}], tools=self.tools).choices[0].message.content or ""

    def step(self) -> Turn:
        self.used.add(self.model)
        r = self.client.chat.completions.create(model=self.model, messages=self.messages, tools=self.tools)
        said = r.choices[0].message
        self.messages.append(said.model_dump(exclude_none=True, include={"role", "content", "tool_calls"}))
        return Turn(said.content or "", [Call(c.id, c.function.name, json.loads(c.function.arguments or "{}")) for c in said.tool_calls or []])

    def reply(self, results: list[Result], note: str = ""):
        self.messages += [{"role": "tool", "tool_call_id": r.id, "content": r.text} for r in results]
        content = [picture(r.image) for r in results if r.image]
        if note:
            content.append({"type": "text", "text": note})
        if content:
            self.messages.append({"role": "user", "content": content})
