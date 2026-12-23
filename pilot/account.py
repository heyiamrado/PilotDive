import ipaddress
import json
import os
import time
import winreg
from dataclasses import dataclass
from urllib.parse import urlparse

import pywintypes
import win32con
import win32cred
import win32gui

from . import settings
from .providers import CLAUDE

NAMES = {"claude": "Claude", "openai": "OpenAI", "open": "Custom"}
KEYS = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "open": "PILOT_API_KEY"}
MODELS = {"claude": ("PILOT_MODEL", "haiku"), "openai": ("OPENAI_MODEL", "gpt-5"), "open": ("PILOT_OPEN_MODEL", "")}
PLACE = "Environment"
TRIES = 5
NO_TOOLS = "This model can't use tools, so it can't control the PC. Choose another model."
PING = {"type": "function", "function": {"name": "ping", "description": "Answer the connection test.", "parameters": {"type": "object", "properties": {}}}}


@dataclass
class Choice:
    provider: str
    model: str = ""
    url: str = ""
    key: str = ""


def store(provider: str) -> str:
    return f"PilotDive/{provider}"


def stored(provider: str) -> dict:
    try:
        found = json.loads(win32cred.CredRead(store(provider), win32cred.CRED_TYPE_GENERIC)["CredentialBlob"].decode("utf-16-le"))
        return found if isinstance(found, dict) else {}
    except (pywintypes.error, ValueError):
        return {}


def forget(provider: str):
    try:
        win32cred.CredDelete(store(provider), win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error:
        pass


def active() -> str:
    saved = settings.load().get("ai")
    name = saved.get("provider") if isinstance(saved, dict) else saved
    name = name or os.environ.get("PILOT_PROVIDER")
    return name if name in NAMES else "claude"


def choice(provider: str | None = None) -> Choice:
    provider = provider or active()
    known, (name, usual) = stored(provider), MODELS[provider]
    model = known.get("model") or os.environ.get(name) or usual
    if provider == "claude" and model not in CLAUDE:
        model = usual
    if provider != "open":
        return Choice(provider, model, "", known.get("key") or os.environ.get(KEYS[provider], ""))
    if known:
        return Choice(provider, model, known.get("url", ""), known.get("key", ""))
    return Choice(provider, model, os.environ.get("PILOT_BASE_URL", ""), os.environ.get(KEYS[provider], ""))


def ready() -> bool:
    now = choice()
    return bool(now.url and now.model) if now.provider == "open" else bool(now.key)


def exposed(provider: str) -> bool:
    return bool(plain(provider)) and choice(provider).key == plain(provider)


def plain(provider: str) -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PLACE) as at:
            return str(winreg.QueryValueEx(at, KEYS[provider])[0])
    except OSError:
        return ""


def protect(provider: str) -> bool:
    now, name = choice(provider), KEYS[provider]
    if not now.key:
        return False
    try:
        write(now)
    except OSError:
        return False
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PLACE, 0, winreg.KEY_SET_VALUE) as at:
        winreg.DeleteValue(at, name)
    os.environ.pop(name, None)
    win32gui.SendMessageTimeout(win32con.HWND_BROADCAST, win32con.WM_SETTINGCHANGE, 0, PLACE, win32con.SMTO_ABORTIFHUNG, 1000)
    return True


def write(new: Choice):
    data = json.dumps({"key": new.key, "model": new.model, "url": new.url})
    for _ in range(TRIES):
        win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": store(new.provider), "UserName": "PilotDive", "CredentialBlob": data, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE})
        if stored(new.provider) == json.loads(data):
            return
        time.sleep(0.05)
    raise OSError("Windows did not keep the key")


def save(new: Choice):
    outside = new.provider != "open" and new.key == os.environ.get(KEYS[new.provider]) and not stored(new.provider).get("key")
    write(Choice(new.provider, new.model, new.url, "" if outside else new.key))
    settings.save(ai=new.provider)


def hide(text: str) -> str:
    for key in {choice(p).key for p in NAMES}:
        if len(key) > 7:
            text = text.replace(key, "[key hidden]")
    return text


def near(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or host.endswith(".local")


def problem(new: Choice) -> str:
    if new.provider != "open":
        return "" if new.key and new.model else "Paste your API key first." if not new.key else "Type the model name."
    at = urlparse(new.url)
    if at.scheme not in ("http", "https") or not at.hostname:
        return "Type the full address, like http://localhost:11434/v1"
    if not new.model:
        return "Type the model name."
    if at.scheme == "http" and new.key and not near(at.hostname):
        return "Use an https address, or your key could be read on the way."
    return ""


def test(new: Choice) -> str:
    wrong = problem(new)
    if wrong:
        return wrong
    if new.provider == "claude":
        import anthropic as api

        client = api.Anthropic(api_key=new.key, timeout=20, max_retries=0)
    else:
        import openai as api

        client = api.OpenAI(api_key=new.key or "none", base_url=new.url or None, timeout=90 if new.url else 20, max_retries=0)
    try:
        if new.provider == "claude":
            client.models.retrieve(CLAUDE[new.model])
        elif new.provider == "openai":
            client.models.retrieve(new.model)
        else:
            said = client.chat.completions.create(model=new.model, tools=[PING], messages=[{"role": "user", "content": "Call the tool ping now."}])
            return "" if said.choices and said.choices[0].message.tool_calls else NO_TOOLS
    except api.AuthenticationError:
        return "This key was not accepted. Check it and paste it again."
    except api.PermissionDeniedError:
        return "This key is not allowed to use that model."
    except api.RateLimitError:
        return "The key works, but the account has no credit or reached its limit."
    except api.NotFoundError:
        return missing(new, client)
    except api.BadRequestError as e:
        return NO_TOOLS if "tool" in str(e).lower() else f"The service refused the test. Check the model name: {new.model}"
    except api.APIConnectionError:
        return f"Can't reach {urlparse(new.url).netloc}. Is it running?" if new.url else "Can't reach the service. Check your internet connection."
    except api.APIStatusError as e:
        return f"The service has a problem (error {e.status_code}). Try again later."
    finally:
        client.close()
    return ""


def missing(new: Choice, client) -> str:
    try:
        names = [m.id for m in client.models.list().data][:4]
    except Exception:
        names = []
    if names:
        return f"There is no model called {new.model}. For example: {', '.join(names)}"
    return "Nothing found at this address. It often ends with /v1" if new.url else f"There is no model called {new.model}."
