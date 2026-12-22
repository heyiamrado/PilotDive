import os

CLAUDE = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5"}


def make(name: str, model: str | None = None, effort: str | None = None, url: str | None = None):
    if name == "claude":
        from .claude import Claude

        model = model or os.environ.get("PILOT_MODEL", "haiku")
        if model not in CLAUDE:
            print(f"{model} is not allowed because of its price, using haiku")
        return Claude(CLAUDE.get(model, CLAUDE["haiku"]), effort or "low")
    if name == "openai":
        from .gpt import GPT

        return GPT(model or os.environ.get("OPENAI_MODEL", "gpt-5"), effort)
    if name == "open":
        from .open import Open

        url, model = url or os.environ.get("PILOT_BASE_URL"), model or os.environ.get("PILOT_OPEN_MODEL")
        if not url or not model:
            raise ValueError("set --base-url and --model, or PILOT_BASE_URL and PILOT_OPEN_MODEL")
        return Open(model, url, os.environ.get("PILOT_API_KEY"))
    raise ValueError(f"unknown provider {name}")
