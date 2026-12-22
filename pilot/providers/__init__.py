CLAUDE = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-6"}


def make(name: str, model: str | None = None, effort: str | None = None, url: str | None = None, key: str | None = None):
    if name == "claude":
        from .claude import Claude

        model = model or "haiku"
        if model not in CLAUDE:
            print(f"{model} is not one of {', '.join(CLAUDE)}, using haiku")
        return Claude(CLAUDE.get(model, CLAUDE["haiku"]), effort or "low", key)
    if name == "openai":
        from .gpt import GPT

        return GPT(model or "gpt-5", effort, key)
    if name == "open":
        from .open import Open

        if not url or not model:
            raise ValueError("set an address and a model first")
        return Open(model, url, key)
    raise ValueError(f"unknown provider {name}")
