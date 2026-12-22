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
  <img src="assets/demo.gif" alt="The glass bar listening, working and finishing a task" width="600">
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
2. Choose your AI and paste your key.
3. Wait for the downloads, then say "Pilot".

You need Windows 10 or 11 (64-bit), a microphone and about 6 GB of free space. You don't need Python or administrator rights. An NVIDIA graphics card makes speech recognition faster and more accurate, but it is optional.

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

Set your key as an environment variable, then open a new terminal. Never write keys into the project files.

| Provider | Set up | Start | Status |
|---|---|---|---|
| **Claude** (default) | `ANTHROPIC_API_KEY` | `pilot` | Used every day |
| **OpenAI-compatible API** | see below | `pilot --provider open` | New: the connection is tested, results depend on the model |
| **OpenAI** | `OPENAI_API_KEY`, `OPENAI_MODEL` | `pilot --provider openai` | Experimental, not tested yet |

With Claude, easy steps use Haiku and hard steps switch to Sonnet, then back.

### Any OpenAI-compatible API

This covers servers such as Ollama, LM Studio, vLLM, llama.cpp, OpenRouter, Groq, Together and DeepSeek.

```powershell
setx PILOT_PROVIDER open
setx PILOT_BASE_URL http://localhost:11434/v1
setx PILOT_OPEN_MODEL your-model-name
setx PILOT_API_KEY your-key
```

A server on your own PC usually needs no `PILOT_API_KEY`. The model **must support tool calling**, and should read images for tasks with pictures. Small models make more mistakes, so keep AUTO mode off until you trust yours.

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
