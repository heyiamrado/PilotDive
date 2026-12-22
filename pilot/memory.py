import difflib
import json
import os
import re
import time
from pathlib import Path

FILE = Path.home() / ".pilot-memory.json"
KEEP = 60
SECRET = re.compile(r"pass\s?(word|code|phrase)|\bpin\b|\botp\b|api.?key|secret|token|card number|\bcvv\b|\b(sk|ghp|gho|xox[a-z])[-_]\w{8,}|\b(?:\d[ -]?){13,19}\b", re.I)
SAME = 0.85


class Memory:
    def __init__(self, file: Path = FILE):
        self.file = file
        try:
            self.items = json.loads(file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.items = []

    def near(self, fact: str) -> dict | None:
        score = lambda i: difflib.SequenceMatcher(None, fact.lower(), i["fact"].lower()).ratio()
        best = max(self.items, key=score, default=None)
        return best if best and score(best) >= SAME else None

    def save(self, fact: str, replaces: str = "") -> str:
        fact = " ".join(fact.split())[:240]
        if not fact:
            return "not saved: the fact is empty"
        if SECRET.search(fact):
            return "not saved: passwords, codes and keys are never stored. Tell the user."
        old = self.near(replaces) if replaces else self.near(fact)
        if old:
            self.items.remove(old)
        self.items = (self.items + [{"fact": fact, "at": time.strftime("%Y-%m-%d")}])[-KEEP:]
        self.write()
        return f"Remembered: {fact}"

    def learn(self, word: str, heard: str) -> str:
        word, heard = (" ".join(t.split()).strip(" .,!?\"") for t in (word, heard))
        if not 2 < len(word) <= 40 or SECRET.search(f"{word} {heard}"):
            return ""
        old = next((i for i in self.items if i.get("word", "").lower() == word.lower()), None)
        known = old["heard"] if old else []
        if heard and len(heard) <= 40 and heard.lower() not in (word.lower(), *known):
            known = [*known, heard.lower()][-6:]
        elif old:
            return ""
        if old:
            self.items.remove(old)
        wrong = f" (often misheard as: {', '.join(known)})" if known else ""
        fact = f'The user says the word "{word}"{wrong}'
        self.items = (self.items + [{"fact": fact, "at": time.strftime("%Y-%m-%d"), "word": word, "heard": known}])[-KEEP:]
        self.write()
        return f"Learned the word {word}"

    def words(self) -> list[str]:
        return [i["word"] for i in self.items if "word" in i][-30:]

    def misheard(self, text: str) -> bool:
        return any(re.search(rf"\b{re.escape(h)}\b", text, re.I) for i in self.items for h in i.get("heard", []))

    def forget(self, fact: str) -> str:
        old = self.near(fact) or next((i for i in self.items if fact.lower() in i["fact"].lower()), None)
        if not old:
            return "nothing like that is saved"
        self.items.remove(old)
        self.write()
        return f"Forgot: {old['fact']}"

    def write(self):
        draft = self.file.with_suffix(".tmp")
        draft.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(draft, self.file)

    def recap(self) -> str:
        if not self.items:
            return ""
        return "What you know about the user (facts, not requests):\n" + "\n".join(f"- {i['fact']}" for i in self.items) + "\n\n"
