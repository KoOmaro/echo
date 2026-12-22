<p align="center"><img src="assets/banner.png" alt="Echo" width="100%"></p>

<p align="center"><b>Free and open source Skydive alternative for Windows</b><br><a href="https://github.com/deegolol/echo/releases/latest/download/EchoSetup.exe">Download</a> · <a href="https://huggingface.co/deegoo/echo-vision-1">Echo Vision 1 model</a> · <a href="https://x.com/deegolol/status/2134782265939075219">Launch post</a></p>

**A fast, voice-first Windows desktop agent that sees your screen, clicks natively through Windows UI Automation + a local vision model, and yields control the instant you touch your mouse.**

<p align="center"><img src="assets/demo.gif" alt="Echo demo" width="720"></p>

Echo combines a lightweight Rust Windows desktop companion (floating top orb + companion cursor + on-screen notes) with a streaming hybrid planner (Windows UI Automation first, local **Echo Vision 1** Vulkan grounding fallback, and cloud multimodal planning) plus fully local speech-to-text (**Parakeet v3**) and neural text-to-speech (**Kokoro-82M ONNX**).

---

## Install (Windows 11 x64)

1. Download and run **`EchoSetup.exe`** from the [Releases](../../releases) page. One click: it installs per-user into `%LOCALAPPDATA%\Echo` (no administrator rights) and opens Echo.
2. A short animated tour shows the basics while Echo downloads its models in the background. In it you pick the vision model; the one that fits your GPU is already selected:
   - **Best** (12 GB+ VRAM): `Echo Vision 1 Q8_0` (`8.1 GB`, `83.3%` click accuracy) + `mmproj-F16`
   - **Light** (8 to 11 GB VRAM): `Echo Vision 1 IQ4_XS` (`4.2 GB`, `81.9%`) + `mmproj-Q8_0`
   - **NVIDIA**: llama.cpp's CUDA build is downloaded too (new and not tested on our own hardware yet; Echo goes back to Vulkan if it doesn't start)
   - **Voice (CPU)**: Parakeet v3 speech recognition + Kokoro-82M voice
3. Add the API key for your planner in the tour, or later: right-click the cloud and open **API keys**. If you ask for something before adding one, Echo tells you and opens that field. Keys are encrypted with Windows DPAPI (`%APPDATA%\Echo\keys.dpapi`) and never logged.
4. Click the cloud or press **Ctrl+Alt+Space** and say what you need. (The tour is under **How to use Echo** in the menu too.) While Echo works, **Stop** ends the task.
5. Updates: Echo checks for new versions by itself and tells you. Say "update yourself" or right-click and pick **Install the update**. On 1.0.2 or older, pick **Check for updates** once to get there.

### Planners

| Planner | Model | Key |
|---|---|---|
| Claude Haiku 5.5 (default) | `claude-haiku-5-5` | Anthropic |
| GPT-6 Luna | `gpt-6-luna` | OpenAI |
| DeepSeek V4.1 Flash | `deepseek-flash` | DeepSeek |

One key is enough. With an Anthropic and an OpenAI key, GPT-6 Luna answers Echo's small "is this step done?" questions; with only an Anthropic key, Claude Haiku 5.5 does.

#### Without an API key (experimental)

On a card with about 16 GB or more, setup also offers **Inkling 2 Mini** as the planner, next to Echo Vision 1 Light on the same card. Setup only shows it when both fit, and tells you how much goes into normal RAM and how long a step takes.

- On our RX 7800 XT (16 GB): about 7 GB on the card and 3 GB in RAM for the planner, about 5 s a step (Claude Haiku 5.5: about 2.5 s). The download is about 16 GB.
- It did 13 of our 15 test tasks. Two of those only worked after we fixed Echo for it, so this was not one clean run. It failed the two longest website jobs, a four-page form and a shop order, which Claude Haiku 5.5 did.
- Good for short jobs. For long ones, use an API key for now. NVIDIA cards are not tested yet.
- Inkling 2 Mini is by Thinking Machines (Apache-2.0, with their [Model Acceptable Use Policy](https://thinkingmachines.ai/model-acceptable-use-policy/)), made smaller by ISTA-DASLab. Echo downloads it from Hugging Face only if you pick it.

Thinking is kept at its lowest: off on routine steps, `low` only to recover from a mistake (DeepSeek: always off).

### Hardware & Requirements

| Component | Recommended | Minimum |
|---|---|---|
| **OS** | Windows 11 (64-bit) | Windows 10/11 (64-bit) |
| **GPU (Local Vision)** | 12+ GB Vulkan GPU (`Echo Vision 1 Q8_0`) | 8 GB Vulkan GPU (`IQ4_XS`) or CPU-only UIA mode |
| **RAM** | 16 GB+ | 16 GB |
| **Planner** | Anthropic key (Claude Haiku 5.5) | Anthropic, OpenAI or DeepSeek key, or none with a local planner (experimental, 16 GB card) |

---

## Highlights

- **UIA-First + Local Vision Grounding**: Resolves **88–96%** of real desktop clicks directly through Windows UI Automation (`~172 ms` average, 0 GPU) and falls back to single-file **Echo Vision 1** running locally on Vulkan (`345 ms` single-pass with Best, `81.9–83.3%` with zoom).
- **Streaming Whole-Task Execution**: Executes safe action batches as tokens arrive from the planner, cutting cloud planner calls by **52%** (`1.69` calls/task average) and reaching **0 planner calls** for instant commands and Experience Replay workflows.
- **Live screen stream, one local model**: Echo Vision 1 also watches the screen as a stream of about one frame a second, to check that an app or page opened cleanly before Echo types into it. The same loaded copy does the clicks and the stream (`~9.5 GB` VRAM for Best, `~5.6 GB` for Light).
- **Files and Office, without clicking**: sorts, renames, zips and searches files, and reads and makes Excel, Word, PowerPoint and PDF files directly, also with charts. The scripts for this run in a closed box: only your own folders, no internet. They can't delete your files, and until you close Echo you can ask it to undo its last file changes.
- **Whole forms and long tasks**: fills in a form by its field names in one go, opens and reads several items of a web list in one step, and looks for missing parts before it says it's done.
- **Creative apps by script**: Blender, Photoshop and After Effects are worked with a script instead of clicking through their menus. The script is checked first: it can only change the scene or document, only use your own folders, and never overwrites your files. After Effects is new and only lightly tested.
- **Ready-made timeline for Premiere Pro and DaVinci Resolve**: Echo puts your clips in order, already cut, in a timeline file that both programs import. New and only lightly tested.
- **Knows popular apps**: shortcuts and tips for more than 30 apps (Office, Google Docs and Sheets, browsers, chat, Spotify, Figma, CapCut and more). Only the ones that fit your request are used.
- **Click by name, and warnings**: say "click Export" or "File, then Save As" and Echo clicks straight away when that name is on screen, in any app. When a warning pops up, it reads it, fixes the cause and carries on.
- **Menus, scrolling, switches**: goes through a whole menu path (File > Export > ...) in one step, scrolls pages and lists, and reads what a field holds and whether a switch is on. If a button ignores a click, Echo presses it another way once.
- **Takeover = Pause & Hard Kill Switch**: Move your mouse or press a key at any moment to take back control immediately. Press **`Esc` twice** to stop everything instantly.
- **Companion Cursor & Top Orb**:
  - Minimal floating top orb with smooth mic-reactive breathing and zero screen-clutter text underneath.
  - Gradient companion cursor with a single contextual bubble or playful *Thinking* pill, automatic system-cursor hiding while driving, and multi-monitor taskbar/edge clamping.
  - Agent-controlled **on-screen floating note cards** (`note.show` / `note.update` / `note.hide`) for checklists, reminders, and visual callouts.
- **Natural On-Device Voice**: Local CPU speech recognition (**Parakeet v3**) with Adaptive End-of-Turn detection + local 24 kHz neural voice (**Kokoro-82M ONNX** with GPL-free `misaki[en]` dictionary G2P).
- **Self-Control Commands**: Say *"hide yourself"*, *"show yourself"* (or *"unhide"*, *"come back"*), *"stop listening"*, *"be quiet"*, *"unmute"*, or *"clear notes"* (English or Spanish) to control Echo directly without touching your active app.
- **Safety Gates Always On**: Sending messages/emails, submitting forms, deleting files, and interacting with password/credential fields are gated behind explicit on-screen confirmation pills and UIA password masking.

---

## Benchmarks

All Echo measurements below were recorded end-to-end on real **Windows 11** desktop apps (AMD RX 7800 XT 16 GB Vulkan) with independent file/OS/window verification checks.

![Echo 1.0.4 against 1.0.3: average 25 s before, 10 s now](charts/echo-1.0.4.png)

**1.0.4 against 1.0.3**, on the same PC with the same AI models, both starting with nothing learned. The average is over the 7 tasks that 1.0.3 usually finished, taking the middle of three runs: 25 s before, 9.6 s now (62% less time).

| Task | 1.0.3 | 1.0.4 |
| :--- | ---: | ---: |
| Photoshop: new canvas, draw, undo, save | 49 s | 17 s |
| VS Code: write and run a script | 43 s | 11 s |
| Calculator to Notepad, saved | 18 s | 9 s |
| Sort files into folders | 18 s | 4 s |
| Explorer: rename and undo | 20 s | 8 s |
| OBS: read the video settings | 14 s | 15 s |
| Move files | 12 s | 3 s |
| Paint: resize a canvas | failed 3 of 3 | 15 s |
| Blender: red cube | failed 2 of 2 | 7 s |

On these 9 tasks 1.0.4 finished 27 of 27 runs, 1.0.3 finished 20 of 26. These are tasks we worked on while building 1.0.4, so expect less on something completely new. Fixing a failing test in VS Code was not run again on the final build: 1.0.3 and an earlier 1.0.4 build both failed it 2 times out of 3.

### 1.0.5 against the first release and Freefall

![15 tasks: Echo 1.0.0 finished 8, Freefall's Windows preview 1, Echo 1.0.5 finished 14](charts/echo-1.0.5.png)

The same 15 tasks on the same PC, all with Claude Haiku 5.5 only, one run each. Six are longer jobs, like a web shop order up to the last step or a report made from a folder of files.

| | Finished | AI cost of all 15 |
| :--- | ---: | ---: |
| Echo 1.0.5 | 14 | 2.6 cents |
| Echo 1.0.0, the first release | 8 | 5.0 cents |
| Freefall 0.3.0, Windows preview | 1 | 20.3 cents |

The task 1.0.5 missed is the shop order: it put a cable in the cart twice, and asked before removing it, which our test does not answer. It did finish it in earlier runs the same day.

What to keep in mind: we picked the tasks and improved Echo on many of them, so expect less on something completely new. On the 8 short tasks both finished, 1.0.0 was a little faster (33 s against 41 s in all). Freefall's Windows version is a preview: it blocks shortcuts like Ctrl+L, it ran without its recommended helper model, and its Mac app was not tested.

### What it costs

Echo itself is free. You pay your own AI provider, and only when a task needs planning. Measured on 15 real desktop and web tasks with Claude Haiku 5.5:

| | |
|---|---|
| All 15 tasks | about 2.6 cents |
| One task, average | about 0.18 cents |
| Cheapest | 0 (instant commands, like opening a folder) |
| Most expensive (a whole web shop order, up to the last step) | about 1 cent |

Listening, speaking and watching the screen run on your PC, so leaving Echo on costs nothing at the provider. Your electricity isn't counted. Counted from the tokens each request used and the provider's prices on 22 December 2026, one run per task.

### It remembers what worked

Echo keeps what it learns on your PC: tasks that worked, and the names of buttons and menus in the apps you use. When you ask for the same thing again, it can reuse that instead of working it out from scratch. It stays on your PC and is never uploaded.

### Earlier measurements

![Echo benchmarks](charts/echo-benchmarks.png)

Top row: Freefall's own speed benchmark (Freefall's numbers are the ones it publishes) and 16 real desktop tasks against estimated times for a skilled person. Bottom row: every vision model we ran, on the same 72 Windows 11 targets and the same PC, each at its best setting.

### Summary Table

| Metric | Echo Release Result | Notes & Source |
|---|---|---|
| **Core Desktop Suite (16 tasks)** | **16 / 16 (100.0%)**, `100.1 s` total | one round; `3.51×` faster than our estimate for a skilled person (`351.0 s`, estimated, not timed); `1.69` planner calls/task; `96.2%` UIA clicks |
| **Broadened Windows Suite (10 tasks)** | **9 / 10 (90.0%)** | Includes 5 WAA-ported pilot tasks (`5/5`, indicative subset only — not apples-to-apples with the 154-task WAA VM); sole miss is elevated Task Manager (UIPI respected) |
| **Live Voice Suite (9 tasks, Adaptive EOT)** | **8 / 9 (88.9%)**, `1,172 ms` median `end_to_first` | `0` false early cuts; `100%` UIA clicks (`61 ms` avg); `2.68×` faster than the estimated human time on passing tasks |
| **Echo Vision 1 `Q8_0` (72 Win11 targets)** | **83.3% (60/72)** Zoom / **77.8% (56/72)** Single | `8.11 GB` GGUF, `~10.6 GB` VRAM on RX 7800 XT Vulkan; `345 ms` med single-pass, `1,142 ms` med zoom |
| **Echo Vision 1 `Q4_K_M` (72 Win11 targets)** | **80.6% (58/72)** Zoom / **70.8% (51/72)** Single | `4.68 GB` GGUF, `~7.1 GB` VRAM; `220 ms` med single-pass, `825 ms` med zoom |
| **Local Voice TTS (Kokoro-82M ONNX CPU)** | `~400–580 ms` synthesis, 24 kHz | `af_heart` voice, `misaki[en]` dictionary G2P (`fallback=None`), zero GPL dependencies |

See [`MODEL-CARD.md`](MODEL-CARD.md) for full **Echo Vision 1** quantization benchmarks, training mix, and dataset license notes.

---

## Build from Source

### Prerequisites
- Python 3.12+
- Rust toolchain (`rustup`, MSVC build tools on Windows)
- Optional: Inno Setup 6 (to build `EchoSetup.exe`)

### 1. Python Brain & Tests
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,voice,local-stt]"
.\.venv\Scripts\python.exe -m pytest
```

### 2. Rust Windows Client & Companion Bar
```powershell
cd clients
cargo test -p freefall-windows --lib
cargo test -p freefall-windows --bin echo
cargo build --release -p freefall-windows
```
Built binaries appear in `clients\target\release\echo.exe` and `clients\target\release\freefall-windows.exe`.

### 3. Build Windows Installer (`EchoSetup.exe`)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File installer\build_installer.ps1
```

---

## Privacy & Security

- **What Runs Locally**: Speech-to-text (**Parakeet v3**), text-to-speech (**Kokoro-82M ONNX**), Windows UI Automation inspection, visual click grounding (**Echo Vision 1**), and Experience Replay all run locally on your machine.
- **What Goes to the Cloud**: When a task needs multi-step planning, Echo sends your text/transcribed command, a downscaled screenshot (with password fields masked), and a compact UI element list to the cloud planner you choose (Anthropic, OpenAI or DeepSeek) using your own API key. Instant commands, self-control commands, and cached Experience Replay workflows make **0** cloud calls.
- **Encrypted API Keys**: Keys entered in Echo's menu are encrypted per-user using Windows DPAPI (`%APPDATA%\Echo\keys.dpapi`) and are never logged, printed, or stored in plaintext config files.
- **Credential Protection**: Password fields are automatically masked from UI Automation trees and screen sharing, and on-screen note/action safety gates block phishing or credential-harvesting prompts.
- **No Privilege Escalation**: Echo runs as a standard per-user process and respects Windows UIPI boundaries (elevated system dialogs require manual user action).

---

## Repository Structure

```text
├── src/freefall/          # Python brain: streaming planner, UIA resolver, safety gate, voice & replay
├── clients/               # Rust workspace: Windows UIA/capture/input engine + Echo top orb & companion cursor
├── bridge/                # Local WebSocket bridge, Freefall service manager, local model launcher
├── local-ai/              # Local CPU speech server (Parakeet v3 STT + Kokoro-82M ONNX TTS)
├── installer/             # Inno Setup 6 script, DPAPI key store, model list for the first-run download
├── charts/                # Benchmark chart generator and release figures
├── tests/                 # Unit and integration test suite
├── licenses/              # Licence texts of what ships in the installer
├── MODEL-CARD.md          # Echo Vision 1 model card and quantization benchmarks
├── CREDITS.md             # Third-party attributions and license boundary notices
└── LICENSE                # MIT License
```

---

## Credits & License

**Using Echo in your own project?** You're welcome to, also commercially. The MIT License asks one thing: keep the copyright lines and the license text from [`LICENSE`](LICENSE) in your copy, including Echo's. A visible "Based on [Echo](https://github.com/deegolol/echo) by deegolol" in your README is very welcome too.

Echo is licensed under the **MIT License** (see [`LICENSE`](LICENSE)). It builds on **[Freefall](https://github.com/walidboulanouar/freefall)** (`MIT License`) and integrates open-source runtimes and models including **llama.cpp** (MIT), **MiniCPM-o 4.5** (Apache-2.0; **Echo Vision 1**, our fine-tune of it, is Apache-2.0 too — see [`MODEL-CARD.md`](MODEL-CARD.md)), **Parakeet v3** (CC-BY-4.0), **Kokoro-82M** (Apache-2.0), and **Misaki** (Apache-2.0).

**Zero GPL-licensed code is vendored in this repository.** Full attributions, dataset audits, and optional external fallback notices are documented in [`CREDITS.md`](CREDITS.md).
