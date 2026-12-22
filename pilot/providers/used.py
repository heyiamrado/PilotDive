import re


def nice(model: str) -> str:
    known = re.search(r"(haiku|sonnet|opus|fable)-(\d+)(?:-(\d+))?(?!\d)", model)
    if known:
        return known[1].title() + " " + ".".join(n for n in known.groups()[1:] if n)
    return model.replace("gpt", "GPT")


class Used:
    def __init__(self):
        self.names = []
        self.over = True

    def add(self, model: str):
        name = nice(model)
        if self.over:
            self.names, self.over = [], False
        if self.names[-1:] != [name]:
            self.names = [*self.names, name]

    def close(self):
        self.over = True

    @property
    def now(self) -> str:
        return self.names[-1] if self.names else ""

    def path(self) -> str:
        return " → ".join(self.names)
