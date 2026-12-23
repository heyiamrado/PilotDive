import json
import re
from dataclasses import dataclass, field

from .guard import NO, SURE, YES, agreed
from .tools import UNCLEAR

GUIDE = """You prepare work for an assistant that controls the user's Windows PC. The user speaks English with a Cambodian accent, and speech recognition mishears words, names and places. Work out what they really want. You don't do the work.

- Fix misheard words from their sound, the earlier requests, the known facts and the open windows: "Krauser" is "Chrome user", "come forth" after a talk about Kampot is "Kampot", "Tua Kok" is "Toul Kork". Start words like "What's that?", "All right, mister" or "Claude," are usually the assistant's own name misheard: drop them.
- The user often says "your" for "my": "your Chrome profile" is the user's own profile, unless they name another one.
- `[unclear audio]` marks words that were probably misheard, also in answers. Say them aloud and compare the sound with the Chrome profiles, open windows, known apps and sites, and earlier requests. An answer often repeats the request in other words: put both together, each one fills the gaps of the other.
- A new product, app or person you don't know is not a mistake. Keep the name, keep the meaning it had in earlier requests, and say it has to be looked up.
- A correction ("I mean", "actually", "no", "not that") changes the earlier request: combine both into the full goal and keep every part that was not changed.
- `goal` is the request said again, clearly and completely, as the user would say it if every word was heard right: same order, conditions ("if there is an error, then…"), names, numbers, account or browser profile, and what not to do. Don't add steps, checks, tools or ways to do it. Those belong in `way`.
- If earlier work for the same goal is already done, continue from there.

`way`: the best way to reach the goal, for work with several steps, a choice of routes, or something that can go wrong. First compare the possible routes in your head and take the one most likely to work, then the fastest. Write 2 to 5 short steps in order, each at most 14 plain words and without a number, since the user reads them: where to start, what must be checked before anything that can't be taken back (the rules of a site or group, the right account, enough space, an existing file), and how to see that it worked. If the usual route often fails, name the second one. Never add work the user didn't ask for or a step to get their approval, since Pilot asks by itself where that is needed, and don't state guesses about the screen as facts. Leave it empty for one or two simple actions, a question about what is on the screen, or a correction of small details. If the user changes your plan, keep the rest of it.

`question`: fill it only when a wrong guess would matter and the context doesn't answer it: who gets a message, what it should say, what to buy, delete or post, or words that make no sense even with the context. The mark is often wrong: if the words already make a complete, sensible request ("Open Calculator."), take them as they are and don't ask about missing words. Unclear words with no convincing match are a question, never a guess. Ask one short yes-or-no question about your single best guess, so that "yes" is a full answer: "Do you want your closed Chrome tab back?", never "a tab or something else?". Only when you need a name or a text, ask for just that. After an unclear answer, ask in simpler words. A plain yes to a question with two choices means the first one. Otherwise leave it empty and take the most likely meaning.
`words`: names the user has just made clear, so they are heard right next time. Fill it only when the user corrected a misheard name ("I mean Kampot"), said yes to your guess of it, spelled it, or asked to learn it. `word` is the right spelling, `heard` the wrong words in the user's own request that were written for it, or empty. `heard` is never a real other name or place: "Kampong Thom" is not a mishearing of "Kampot". Names of people, places, apps, songs and projects only. Never put a guess of your own there. Usually empty.
`request`: false when it isn't meant for the assistant at all: talk with someone else, a video, thanks, or noise."""

SCHEMA = {
    "type": "object",
    "properties": {
        "request": {"type": "boolean"},
        "goal": {"type": "string"},
        "way": {"type": "array", "items": {"type": "string"}},
        "question": {"type": "string"},
        "words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"word": {"type": "string"}, "heard": {"type": "string"}},
                "required": ["word", "heard"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["request", "goal", "way", "question", "words"],
    "additionalProperties": False,
}
SHORT = 9
DECLINED = "Okay, I didn't start."
IGNORED = "Okay. Call me when you need something."
TEACH = re.compile(r"\b(i mean|i meant|i said|learn|spell(ed|ing)?|it'?s called|pronounce)\b", re.I)


@dataclass
class Plan:
    request: bool = True
    goal: str = ""
    way: list[str] = field(default_factory=list)
    declined: bool = False
    question: str = ""
    words: list[dict] = field(default_factory=list)

    def refusal(self) -> str:
        if not self.request:
            return IGNORED
        if self.declined:
            return DECLINED
        return f"I didn't understand, so I did nothing. {self.question}" if self.question else ""

    def steps(self) -> str:
        return "\n".join(f"{i}. {step}" for i, step in enumerate(self.way, 1))

    def left(self, waiting: list[str]) -> list[int] | None:
        found = {int(m[1]) for w in waiting if (m := re.match(r"\s*(\d{1,2})\b", w))} & set(range(1, len(self.way) + 1))
        return sorted(found) if found or not waiting else None

    def text(self, planned: bool = True) -> str:
        if not self.goal:
            return ""
        way = f"\nThe plan, change it if the screen shows something better:\n{self.steps()}\nIn `left`, list the plan steps that remain, each starting with its number, e.g. \"3. Check it\"." if self.way and planned else ""
        still = f"\nStill not clear after asking: {self.question} Do only the parts that are clear. Don't guess the rest: call `done` and say in one sentence what you did not understand." if self.question else ""
        return f"\n\nWhat the user means (misheard words corrected, follow this): {self.goal}{way}{still}"


class Board:
    def approve(self, goal: str, steps: list[str], agreed: bool = False) -> str:
        return "yes"

    def update_left(self, left: list[int]):
        pass

    def close_plan(self, end: str):
        pass


def answer(reply: str) -> bool | None:
    said = set(re.findall(r"[a-z']+", reply.lower())) - {"start", "begin", "plan", "the", "pilot", "just"}
    if not said and re.search(r"\b(start|begin)\b", reply, re.I):
        return True
    return agreed(reply) if said and said <= YES | NO | SURE else None


def needed(task: str) -> bool:
    return UNCLEAR in task or len(task.split()) > SHORT or bool(TEACH.search(task))


def exchange(question: str, reply: str) -> str:
    return f"\n\nYou asked: {question}\nThe user answered: {reply}\nUse the answer. A no or an unclear answer is not permission."


def make(task: str, context: str, provider, ask) -> Plan:
    talk = f"{context}\n{task}"
    plan = Plan()
    for _ in range(2):
        raw = provider.think(GUIDE, talk, SCHEMA)
        if not raw:
            return Plan()
        learned = plan.words
        plan = Plan(**json.loads(raw))
        plan.words = learned + plan.words
        if not plan.request or not plan.question:
            return plan
        reply = ask(plan.question)
        talk += exchange(plan.question, reply)
    return plan
