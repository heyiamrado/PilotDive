import queue
import re
import time

from . import apps, plan, screen, shell
from .desktop import Desktop
from .history import History
from .tools import UNCLEAR, Result


def handle(call, desktop: Desktop, meaning=lambda question, reply: "") -> Result:
    try:
        return use(call, desktop, meaning)
    except Exception as e:
        print(f"{call.name} failed: {e!r}")
        return Result(call.id, f"{call.name} failed: {e}. Try again or use another way.", error=True)


def use(call, desktop: Desktop, meaning) -> Result:
    if call.name == "act":
        actions = call.args.get("actions") or []
        seen = next((i for i, a in enumerate(actions) if a.get("type") == "look"), None)
        if seen is None:
            return Result(call.id, desktop.act(call.args))
        text = desktop.act(call.args | {"actions": actions[:seen]})
        skipped = "\nEverything after `look` was not done: use the new screenshot first." if actions[seen + 1 :] else ""
        return Result(call.id, text + skipped, desktop.look().data)
    if call.name == "ask":
        question = call.args.get("question", "")
        reply = desktop.question(question)
        desktop.said += " " + reply
        desktop.guard.heed(reply)
        meant = meaning(question, reply) if UNCLEAR in reply else ""
        warning = "\nThis is not a yes. Don't do what you offered. Send, post or delete nothing unless the user clearly said what." if desktop.guard.doubt else ""
        return Result(call.id, f"The user answered: {reply}{meant}{warning}\n{desktop.observe()}")
    if call.name == "command":
        return Result(call.id, desktop.command(call.args))
    if call.name == "look" and call.args.get("path"):
        shot, about = screen.file(call.args["path"])
        return Result(call.id, about, shot.data)
    if call.name == "look":
        shot = desktop.look()
        return Result(call.id, desktop.observe(), shot.data)
    if call.name == "remember":
        memory, fact = desktop.memory, call.args["fact"]
        note = memory.forget(fact) if call.args.get("forget") else memory.save(fact, call.args.get("replaces", ""))
        desktop.notify(note)
        return Result(call.id, note)
    if call.name == "routine":
        return Result(call.id, routine(call.args, desktop))
    if call.name == "done":
        return Result(call.id, "ok")
    return Result(call.id, f"unknown tool {call.name}", error=True)


def routine(args: dict, desktop: Desktop) -> str:
    routines, name = desktop.routines, args["name"]
    if args["action"] == "save":
        return routines.save(name, args.get("steps") or [])
    if args["action"] == "delete":
        return routines.delete(name)
    found = routines.match(name)
    if not found:
        return f"no routine called {name}"
    opened, todo = routines.open(found, desktop)
    return f"opened: {', '.join(opened) or 'nothing'}. Still to do: {'; '.join(todo) or 'nothing'}"


def editing(call) -> bool:
    return call.name == "command" and (call.args.get("language") == "python" or re.search(r"ffmpeg|\bpython\b", call.args.get("command", "")) is not None)


def hard(step: int, calls, results) -> bool:
    failed = any(r.error or (r.text.startswith("exit code") and not r.text.startswith("exit code 0")) for r in results)
    return failed or step % 10 == 5 or any(c.name == "look" or editing(c) for c in calls) or any(r.image for r in results)


EASY = 2
UNSURE = re.compile(r"still (building|loading|starting|running|installing|downloading|compiling)|(not|n't|haven.t|couldn.t) (yet )?(confirm|verif|check|see)|(please )?check (the|its|your) (terminal|output|screen|status|page)|should (be|now|have)|probably|may (still|not|be)|might", re.I)


def unproven(done: dict, jobs: list) -> str:
    busy = [] if done.get("keep_running") else [j.title for j in jobs if j.running]
    if busy:
        return f"These jobs are still running: {', '.join(busy)}. Wait for them with `command` and `job`, then check the result. If one is a server that works, call `done` with `keep_running`."
    if UNSURE.search(done.get("summary", "")):
        return "Your summary is not certain. Look at the real result now: wait until it is ready, read the output, log, page or port. If there is an error, say what it is."
    return ""


def drain(inbox: queue.Queue | None) -> str:
    said = []
    while inbox and not inbox.empty():
        said.append(inbox.get_nowait())
    return " ".join(said)


def run(task: str, provider, desktop: Desktop, history: History, max_steps: int = 40, inbox: queue.Queue | None = None, log=print) -> str:
    recap = apps.profiles() + desktop.memory.recap() + desktop.routines.recap() + history.recap()
    history.begin(task)
    shell.spare.prepare()
    try:
        desktop.guard.reset()
        thought = understand(task, recap, provider, desktop, history, log)
        meaning = lambda question, reply: think(thought.goal or task, recap, provider, desktop, history, log, plan.exchange(question, reply)).text()
        result = thought.refusal() or steps(task, recap, provider, desktop, max_steps, inbox, log, thought, meaning)
    except Exception as e:
        result = f"Error: {e}"
    provider.clear()
    history.end(result)
    return result


def understand(task: str, recap: str, provider, desktop: Desktop, history: History, log) -> plan.Plan:
    return think(task, recap, provider, desktop, history, log) if plan.needed(task) or desktop.memory.misheard(task) else plan.Plan()


def think(task: str, recap: str, provider, desktop: Desktop, history: History, log, asked: str = "") -> plan.Plan:
    desktop.notify("Thinking it through…")

    def ask(question: str) -> str:
        reply = desktop.question(question)
        desktop.guard.heed(reply)
        return reply

    try:
        thought = plan.make(task + asked, f"{recap}{apps.summary()}\n\nNew request:", provider, ask)
    except Exception as e:
        print(f"planning failed: {e!r}")
        return plan.Plan()
    for w in thought.words:
        said = " ".join([task, asked, *(i["task"] for i in history.items[-4:])]).lower()
        note = desktop.memory.learn(w["word"], w["heard"] if w["heard"].lower() in said else "")
        if note:
            log(note)
    if thought.goal:
        history.meant(thought.goal)
        log(f"  {thought.goal}")
    return thought


def steps(task: str, recap: str, provider, desktop: Desktop, max_steps: int, inbox: queue.Queue | None, log, thought: plan.Plan = plan.Plan(), meaning=lambda question, reply: "") -> str:
    desktop.said = task
    desktop.spoke = lambda: bool(inbox) and not inbox.empty()
    provider.start(f"{recap}{task}{thought.text()}\n\n{desktop.observe()}")
    started = time.perf_counter()
    nudged = pushed = False
    doubts, easy, first = 0, 0, len(desktop.jobs)
    for step in range(1, max_steps + 1):
        t = time.perf_counter()
        turn = provider.step()
        think = time.perf_counter() - t
        if turn.text:
            log(f"  {turn.text}")
        if not turn.calls:
            if nudged or "?" in turn.text:
                return turn.text
            nudged = True
            provider.start("Continue the task with `act`, or call `done` if it is finished or you need to ask the user something.")
            continue
        t = time.perf_counter()
        results = [handle(c, desktop, meaning) for c in turn.calls]
        acted = time.perf_counter() - t
        log(f"step {step}: model {think:.1f}s, desktop {acted:.1f}s, total {time.perf_counter() - started:.1f}s")
        saved = next((r.text for c, r in zip(turn.calls, results) if c.name == "routine" and r.text.startswith("Saved")), None)
        if saved:
            provider.reply(results)
            return saved
        finish = next((c for c in turn.calls if c.name == "done"), None)
        quick = next((c.args["finish"] for c in turn.calls if c.name in ("act", "command") and c.args.get("finish")), None)
        ok = all(r.text.startswith("exit code 0") for c, r in zip(turn.calls, results) if c.name == "command")
        waiting = [s for c in turn.calls for s in c.args.get("left") or []]
        if quick and step == 1 and not any(map(editing, turn.calls)) and not waiting and ok and not desktop.failed and not any(r.error for r in results):
            provider.reply(results, "Finished.")
            return quick if len(quick) > 5 else "Done."
        if finish and waiting and not pushed and not desktop.guard.stopped:
            pushed = True
            provider.boost()
            provider.reply(results, f"Not finished yet. Still to do: {'; '.join(waiting)}. Do it now, another way if needed. Call `done` only if it is truly impossible.")
            continue
        doubt = unproven(finish.args, desktop.jobs[first:]) if finish and doubts < 2 and not desktop.guard.stopped else ""
        if doubt:
            doubts += 1
            log(f"step {step}: checking the result before finishing")
            provider.reply(results, f"Not finished yet. {doubt} Call `done` again only with what you really saw.")
            continue
        if finish or desktop.guard.stopped:
            provider.reply(results)
            return finish.args.get("summary", "") if finish else f"stopped: {desktop.guard.reason}"
        easy = 0 if hard(step, turn.calls, results) else easy + 1
        if not easy and provider.boost():
            log(f"step {step}: hard task, using the stronger model")
        if easy >= EASY and provider.relax():
            log(f"step {step}: easy again, using the usual model")
        note = drain(inbox)
        if note:
            desktop.said += " " + note
            log(f"  correction: {note}")
        provider.reply(results, f"The user says: {note}" if note else "")
    return "step limit reached"
