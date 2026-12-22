import argparse
import os
import ctypes
import faulthandler
import time
import queue
import sys
import threading

from . import agent, providers
from .memory import Memory
from .routines import Routines
from .skills import Skills
from .desktop import Desktop
from .guard import Guard
from .history import LOG, History


def typing(inbox: queue.Queue):
    for line in sys.stdin:
        if line.strip():
            inbox.put(line.strip())


def equip(guard: Guard) -> Desktop:
    desktop = Desktop(guard)
    desktop.memory, desktop.routines, desktop.skills = Memory(), Routines(), Skills()
    return desktop


def console(provider, steps: int, auto: bool):
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    guard = Guard()
    guard.auto = auto
    guard.start()
    desktop = equip(guard)
    inbox = queue.Queue()
    history = History()
    threading.Thread(target=typing, args=(inbox,), daemon=True).start()
    print("Type a task. Type more while it works to correct it. Esc twice stops. Type exit to quit.")
    while (task := inbox.get()).lower() not in ("exit", "quit"):
        print(agent.run(task, provider, desktop, history, steps, inbox))


def main():
    p = argparse.ArgumentParser(prog="pilot", description="Control your Windows desktop by voice or text, with the AI model you choose.")
    p.add_argument("task", nargs="?", help="run one task and exit; leave out for the floating bar")
    p.add_argument("--provider", choices=["claude", "openai", "open"], default=os.environ.get("PILOT_PROVIDER", "claude"), help="open: any server with an OpenAI-compatible API")
    p.add_argument("--base-url", help="address of the OpenAI-compatible API, e.g. http://localhost:11434/v1")
    p.add_argument("--model")
    p.add_argument("--effort", choices=["low", "medium", "high"])
    p.add_argument("--steps", type=int, default=40)
    p.add_argument("--auto", action="store_true", default=os.environ.get("PILOT_AUTO") == "1", help="don't ask before sending, paying or deleting")
    p.add_argument("--console", action="store_true", help="type tasks in the terminal instead of the floating bar")
    p.add_argument("--prepare", action="store_true", help="download the speech models and exit")
    p.add_argument("--whisper", help="speech model: small, medium, large-v3-turbo, large-v3; picked for your hardware by default")
    p.add_argument("--language", default=os.environ.get("PILOT_LANGUAGE", "en"), help="speech language: en, km or auto")
    args = p.parse_args()
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    else:
        sys.stdout = sys.stderr = open(LOG, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(sys.stderr, all_threads=False)
        print(f"--- started {time.ctime()}")
    if args.prepare:
        from .prepare import run

        return run()
    connect = lambda: providers.make(args.provider, args.model, args.effort, args.base_url)

    if args.task:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        guard = Guard()
        guard.auto = args.auto
        guard.start()
        print(agent.run(args.task, connect(), equip(guard), History(), args.steps))
    elif args.console:
        console(connect(), args.steps, args.auto)
    else:
        from .overlay import launch

        launch(connect, args.steps, {"size": args.whisper, "language": args.language}, args.auto)


if __name__ == "__main__":
    main()
