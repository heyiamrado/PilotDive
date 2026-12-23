import re

from .tools import UNCLEAR

LOST = -0.8
WEAK = -0.4
VERBS = set("open close start launch switch go show minimize maximize restore scroll refresh reload".split())
LINKS = set("please can could you we i want need would like help me my your our us for a an the to and then also too now just all up down back again of in on it this that hey okay ok let let's lets".split())
THINGS = set("tab tabs window windows task tasks app apps browser browsers folder folders page desktop screen settings downloads new".split())
APPS = set("chrome google edge firefox brave vs code visual studio paint notepad calculator telegram messenger facebook youtube gmail github linkedin chatgpt claude word excel powerpoint spotify discord whatsapp terminal ubuntu explorer outlook teams zoom".split())


def words(text: str) -> list[str]:
    return re.findall(r"[\w']+", text.lower())


def simple(text: str, names: list[str] = ()) -> bool:
    said = set(words(text))
    objects = THINGS - {"new"} | APPS | set(words(" ".join(names)))
    return bool(said & VERBS and said & objects) and said <= VERBS | LINKS | THINGS | objects


def marked(text: str, score: float, names: list[str] = ()) -> str:
    return text if score > WEAK or score > LOST and simple(text, names) else f"{text} {UNCLEAR}"
