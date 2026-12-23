# PilotDive guide

Everything PilotDive can do. For setup, see the [README](../README.md). In the app and in commands it is simply called Pilot.

## Use

Run `pilot` with no task to open the floating glass bar at the bottom of the screen:

- Click the mic, or press Ctrl+Shift+Space, and talk. It stops listening when you stop talking, then runs.
- To correct it while it works, press Ctrl+Shift+Space and talk. Pilot waits while you talk.
- The square button stops a run; the X closes the bar.

Speech is turned into text on your PC with Whisper (`--language en`; use `--language km` or `auto` for other languages).

Other ways to run:

```powershell
pilot "open notepad and write a shopping list: rice, eggs, fish sauce"
pilot --console
pilot --provider openai "open settings and turn on dark mode"
```

Options: `--model haiku|sonnet|opus` for Claude (default from `PILOT_MODEL`, else haiku), any model name for the other providers, `--effort low|medium|high` (Claude defaults to `low`), `--steps` (default 40).

## Safety

- Press Esc twice, or the stop button, to stop at once.
- Move the mouse and Pilot pauses. It goes on about 2 seconds after you let go.
- Long or unclear requests get one extra thinking step first (`pilot/plan.py`). It corrects misheard words, keeps every part of the request, and asks if a wrong guess would matter. If two answers are still unclear, it does nothing and says what it didn't understand.
- After a no or an unclear answer, Pilot asks before it sends a message, also in auto mode. A public Post or Publish button always waits for your yes, so you can check the post on the screen first.
- If noise or other people wake Pilot by mistake, it goes quiet again without calling the AI when it can, and becomes stricter about your learned voice.
- Before anything that sends, pays, deletes or submits, a Yes/No box asks you first.
- Typing goes through the clipboard (so Khmer and other scripts work), which replaces what you had copied.

## Layout

| File | Job |
|---|---|
| `pilot/tools.py` | Shared prompt, tool schemas and data types |
| `pilot/ui.py` | Reads the window's elements |
| `pilot/screen.py` | Screenshots, scaled down |
| `pilot/desktop.py` | Runs clicks, typing, keys, scrolls |
| `pilot/guard.py` | Stop hotkey, pause on mouse movement, confirmations |
| `pilot/agent.py` | The loop, with per-step timing and mid-task corrections |
| `pilot/voice.py` | Microphone, end-of-speech detection, Whisper |
| `pilot/overlay.py` | The floating glass bar |
| `pilot/menu.py` | The settings menu |
| `pilot/account.py` | The chosen AI, its key and the connection test |
| `pilot/connect.py` | The AI model window |
| `pilot/updates.py` | The daily check for a new version, and downloading it |
| `pilot/plancard.py` | The plan card: shows the steps, asks before starting, and ticks them off |
| `pilot/pace.py` | Watches long tasks: after 8 steps, and every 5 after that, it checks for being stuck, tries another way once, then stops and says why |
| `pilot/swap.py` | Replaces the files after Pilot closes, and goes back if the new version doesn't load |
| `pilot/stage.py` | Hides the bar from captures, or shows it in recordings |
| `tools/demo.py` | Draws the demo video |
| `pilot/providers/` | One adapter each for Claude, OpenAI and OpenAI-compatible APIs |

To add another model provider, write a class like the one in `pilot/providers/open.py` and register it in `make`.

## Commands, installs and downloads

Pilot can run PowerShell commands (`command` tool) for speed: opening apps and settings, installing with winget, downloading from official links and checking installer signatures before running them. Commands that delete, format, uninstall, change security settings or run scripts from the internet always ask first, even in AUTO mode.

## Settings and history

For bigger requests a **plan card** appears beside the bar. Press **Start** or say yes, say no to cancel, or say what to change. **Auto-start** on the card (or **Plans** in the menu) starts plans without asking; sending, posting and deleting still follow Auto-approve. The steps are ticked off from what the AI already reports with each action, so the card needs no extra AI calls. A blue tick means Pilot reports the step as done, green means the result check agreed.

The gear on the bar opens the settings: **Voice** (microphone, your voice, talk shortcut), **Memory** (routines, learned skills, what Pilot knows), **History**, and today's cost with the daily limit, and **AI model** (Claude, OpenAI or a custom service, with its key). The bar is hidden from screenshots and screen recordings, so the AI doesn't see it. **Show in recordings** makes it visible until Pilot closes; the glass then shows your wallpaper, and the window with your API key stays hidden. When a new version is on GitHub, Pilot says so once and the menu shows **Update to PilotDive …**, which downloads `PilotDive-Update.zip`, swaps the files and restarts. If the libraries changed, it opens the download page for the full setup instead (`updates.py`, `swap.py`; `"updates": false` turns the daily check off). Settings are in `~/.pilot.json`; add names Pilot should spell correctly to its `words` list. Requests and results are kept in `~/.pilot-history.json` (last 100), so Pilot remembers them after a restart. Clearing the history deletes that file and empties `pilot.log`.

Speech uses `large-v3` on an NVIDIA GPU, helped by the `words` list and the names on screen, and falls back to `small` on the CPU. `--whisper` picks another model.

One microphone stream stays open for the wake word and requests. If the chosen microphone disconnects, Pilot says so, uses the default one and switches back when it returns.

## Editing photos, videos and documents

Ask in plain words, e.g. "crop the beach photo to a square" or "cut the clip to three seconds and remove the sound".
Pilot edits with Python (Pillow, openpyxl, python-docx, pypdf) and a bundled ffmpeg, looks at the result, and saves a copy next to the original.
Inside apps it can drag, hover and hold keys. Harder tasks switch from Haiku to Sonnet until the request is done.

## The bar

Clear glass drawn by `pilot/glass.py`: it shows the screen behind it, bends light at the edges, and switches between dark and white text to stay readable.

Mini mode shows only the mic. Click it to talk, drag it anywhere, right-click for settings, and hover for the button that opens the full bar.
When a call sounds only close to your voice sample, Pilot checks the words before it wakes.

While it works, a small tag shows which AI model is in use (blue dot: Haiku, purple dot: a stronger one). Settings lists the models the last task used.

Captions show your words live, then the steps and the reply, above the mic or beside it near a screen edge.

## Routines

Say "When I say start work, open VS Code, Chrome and my GitHub issues". Later just say "start work".
Commands run at once without the AI; steps that need reading or clicking go to the AI. Change one with "add Telegram to start work".
The settings menu lists them with Run now and Delete. They are stored in `~/.pilot-routines.json`.

## Teach Pilot your voice

Pilot wakes up to "Pilot" and "Mister". Settings > Voice > My voice > Teach "Pilot" or Teach "Mister": say the word 14 times and read three sentences. Only the learned numbers are kept, in `~/.pilot-voice*.npz`; recordings are not saved.

## Progress

Downloads in the Downloads folder and running commands show a progress bar in the caption.

## Memory and checking

Say "Learn the word Toul Kork", or correct a misheard name ("I mean Kampot"), and Pilot hears it better next time. Learned words are also under What I know.

Say "Remember that…" or "Forget that…". Facts are in `~/.pilot-memory.json` and under Settings > Memory > What I know. Passwords, codes and keys are refused.
Pilot can't finish while its job is still running or its answer is unsure; it is sent back to check the real result.

## Cost

The settings menu shows what Pilot spent today and this month, counted from the API's own token numbers. Instructions are cached for an hour, so repeated tasks cost less.

## Stop recording

One shortcut does both: press it to start talking, press it again to finish and run what you said (clicking the mic does the same). While you talk the buttons dissolve into the glowing border, and they come back after. Esc twice throws the recording away. "Turn mic off" ignores all sound until you click the mic. Voices much quieter than yours are ignored.

## Skills, checks and the daily limit

- **Skills** are saved in `.pilot-skills.json` in your user folder. After a hard task that was checked, Pilot asks the AI what it noticed and keeps a short how-to note. Only notes that match a new request are sent with it. Notes with passwords, dangerous commands or anything about skipping questions are refused. A note is dropped after it fails twice in a row.
- **Checks** run after drawings, hard tasks and tasks of four steps or more. The usual model compares your request with the last result, and with a picture if the task used one. If something is missing, Pilot tries again up to two times, then says what is not done.
- **The daily limit** is in the settings, under today's cost. When it is reached, Pilot asks before each new amount of the same size, also in AUTO mode. It works with Claude only, because Pilot doesn't know the prices of other services.
