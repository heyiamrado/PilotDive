<p align="center">
  <img src="assets/banner.png" alt="PilotDive: say it, your PC does it" width="100%">
</p>

<p align="center">
  <b>An open-source alternative to <a href="https://openai.com/index/meet-skydive/">ChatGPT Skydive</a> for Windows.</b><br>
  Talk or type, and it clicks, types, opens apps and runs commands for you, with the AI model you choose.
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-8B7BFF">
  <img alt="Platform: Windows" src="https://img.shields.io/badge/platform-Windows-6EA8FF">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-6EE7FF">
  <img alt="Status: early" src="https://img.shields.io/badge/status-early-FF7AC6">
</p>

<p align="center">
  <a href="assets/demo.mp4"><img src="assets/demo.webp" alt="PilotDive writes a packing list in Notepad, then switches Windows to dark mode" width="800"></a><br>
  <sub>Animated demo: the bar is PilotDive's own, the desktop is drawn. Click it for the full-size video.</sub>
</p>

## Why PilotDive

- **Your choice of AI.** Use Claude, OpenAI, or any server with an OpenAI-compatible API, including models on your own PC.
- **Fast and cheap.** It reads buttons and text through Windows UI Automation and sends a short list to the AI. It takes a screenshot only when it has to.
- **Hands-free.** Say "Pilot" or "Mister", or press one shortcut to start and stop. Speech is turned into text on your PC.
- **Asks first.** It checks with you before it sends, pays, deletes or posts. Esc twice stops it at once.
- **Learns your words.** It remembers names, facts and routines like "start work". You can see and delete them in the settings.
- **Learns skills.** When it solves a hard task, it saves a short note on what worked and uses it next time. You can read and delete every note, and one that stops working is dropped.
- **Checks its work.** After drawings and long or hard tasks, a second look at the real result decides if it is done. If something is still missing, it says so.
- **Daily limit.** With Claude, it asks before spending more than the amount you set ($5 a day at first).
- **A bar that stays out of the way.** Clear glass, a mic-only mini mode, live captions, progress, and a tag that shows which model is working.

## Quick start

1. Download [**PilotDive-Setup.exe**](https://github.com/heyiamrado/PilotDive/releases/latest/download/PilotDive-Setup.exe) and open it.
2. Wait for the downloads, then start PilotDive.
3. Choose your AI and paste your key, then say "Pilot".

You need Windows 10 or 11 (64-bit), a microphone and about 8 GB of free space. You don't need Python or administrator rights. An NVIDIA graphics card makes speech recognition faster and more accurate, but it is optional.

The setup is not signed yet, so Windows may show "Windows protected your PC". Compare the file with the SHA-256 on the [release page](https://github.com/heyiamrado/PilotDive/releases/latest) before you choose **More info**, then **Run anyway**. To remove PilotDive, use Windows Settings > Apps.

<details>
<summary><b>Install from the source code</b></summary>

You need [Python 3.12](https://www.python.org/downloads/).

```powershell
git clone https://github.com/heyiamrado/PilotDive.git
cd PilotDive
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[gpu]"
pilot --prepare
pilot
```

Without an NVIDIA graphics card, use `pip install -e .` instead. To build the setup file, install Inno Setup with `winget install JRSoftware.InnoSetup.7`, then run `installer\build.ps1`.

</details>

## Choose your AI

PilotDive asks on the first start. Later, click the gear on the bar, then **AI model**. It tests the connection before it saves anything.

| Choice | What you need | Status |
|---|---|---|
| **Claude** (default) | An [API key](https://platform.claude.com/settings/keys) | Used every day |
| **OpenAI** | An [API key](https://platform.openai.com/api-keys) and a model name | New, not tested with a real account yet |
| **Custom** | The address of any OpenAI-compatible API, a model name, and a key if it needs one | New, results depend on the model |

With Claude you can pick **Haiku + Sonnet** (default: easy steps use Haiku, hard steps switch to Sonnet, then back), **Sonnet**, or **Opus**. For the same amount of text, Sonnet costs about 20 times as much as Haiku and Opus about 40 times.

Keys you paste, the address and the model are kept in Windows Credential Manager on your PC, not in a file. PilotDive removes your key from command results before the AI sees them, does not pass key variables to commands, and asks before a command that reads saved passwords or keys. Programs running under your Windows account can still read that store, so set a spending limit on your provider's website too.

**Custom** covers servers such as Ollama, LM Studio, vLLM, llama.cpp, OpenRouter, Groq, Together and DeepSeek. For Ollama on your own PC, the address is `http://localhost:11434/v1`. The model **must support tool calling**, and should read images for tasks with pictures. Small models make more mistakes, so keep AUTO mode off until you trust yours.

<details>
<summary><b>Use environment variables instead</b></summary>

A choice saved in the settings comes first. A key set this way is plain text in your Windows settings: **Protect this key** in the AI model window moves it to Credential Manager.

| Provider | Variables |
|---|---|
| `PILOT_PROVIDER=claude` | `ANTHROPIC_API_KEY`, `PILOT_MODEL` (haiku, sonnet or opus) |
| `PILOT_PROVIDER=openai` | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| `PILOT_PROVIDER=open` | `PILOT_BASE_URL`, `PILOT_OPEN_MODEL`, `PILOT_API_KEY` |

</details>

## Try saying

- "Open YouTube and search for lo-fi music"
- "Create a folder called trip on my Desktop with two text files, plan and costs"
- "Go to my GitHub repo and check the open issues"
- "Crop the beach photo to a square"
- "When I say start work, open VS Code, Chrome and my GitHub issues"

Prefer typing? Run `pilot --console`, or one task: `pilot "open settings and turn on dark mode"`.

## Safety and privacy

PilotDive controls your real mouse, keyboard and files, and AI models make mistakes. Watch it on important tasks.

- **Stop it:** press Esc twice, or the stop button. Moving the mouse pauses it.
- **What leaves your PC:** your request, the names of buttons and text in the open window, command results, and screenshots when needed. They go to the AI provider you chose. With a model on your own PC, they stay there.
- **What stays on your PC:** your voice. No recordings are saved.
- **Local files:** settings, history, facts, skills and routines are in `.pilot*` files in your user folder. History and logs can contain what you said, so don't share them.
- **AUTO mode** skips most questions. Public posts and dangerous commands still ask.
- **Updates:** once a day PilotDive asks GitHub for the newest version number and tells you if there is a new one. It installs only when you choose **Update to PilotDive …** in the menu: then it downloads just its own code (about 9 MB), checks it against GitHub's fingerprint, and goes back to your old version if the new one doesn't start. **Check for updates** in the menu asks right away. To turn the daily check off, add `"updates": false` to `.pilot.json` in your user folder.

Found a security problem? Please use [a private report](https://github.com/heyiamrado/PilotDive/security/advisories/new), not a public issue.

## How it works

```mermaid
flowchart LR
    A[Voice or text] --> B[Speech to text<br>on your PC]
    B --> C[Pilot]
    D[Open window<br>buttons and text] --> C
    C <--> E[AI model<br>you choose]
    C --> F{Risky?}
    F -- yes --> G[Ask you]
    F -- no --> H[Click, type,<br>run command]
    G --> H
    H --> D
```

The [guide](docs/GUIDE.md) covers every feature, the settings and the files.

## Known limits

- Windows only.
- English speech works best. Other languages need `--language`, and are less tested.
- Drawing and games are slower, because the AI has to look at screenshots.
- Some apps hide their buttons from Windows, so it falls back to screenshots.

## Contributing

Ideas, bug reports and pull requests are welcome. Good places to start: test a model with `--provider open` and share how it did, test the OpenAI provider, or improve another language.

Run the tests on Windows with `python -m unittest discover tests`. Please remove private details from logs and screenshots before you post them.

## License

[MIT](LICENSE). The Poppins font is under the [SIL Open Font License](pilot/fonts/OFL.txt). Speech models and libraries are downloaded separately and have their own licenses.

PilotDive is an independent project. It is not made by or connected to OpenAI or Anthropic. ChatGPT and Skydive are names of OpenAI, and Claude is a name of Anthropic.
