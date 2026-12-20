# 🐝 Project Ruche

**Take a dream or a goal and get it built, for free.**

Ruche (French for *beehive*) turns a pile of free-tier AI keys into one hive. Each key is a worker. The hive routes work to whichever key is ready, shares one memory between them, and keeps going when individual keys run dry. It is built to run on a phone, in Termux.

> **The honest promise:** free models are weaker than the best paid ones, so Ruche doesn't pretend otherwise. What it does is wrap them in a loop of *plan → write → run → test → fix → review*. Verified output beats raw model quality, and a free hive that never stops working gets a long way.

### 📲 New here? Follow the [step-by-step install guide](INSTALL.md). It takes about 15 minutes and assumes no experience.

## What works today (v0.1)

- **Key pool with status lights.** Every key is `ready`, `working`, `cooling`, `exhausted` or `disabled`. Rate limits (`429` + `Retry-After`) become cooldown timers automatically. Bad keys disable themselves.
- **Smart routing.** Roles say what they need (long context, code, speed…). The router matches that to each model's tags and saves your strongest models for hard jobs and cheap ones for bulk work.
- **Shared memory (the blackboard).** Goals, tasks and notes live in SQLite, so work survives crashes and cooldowns.
- **Three modes:** `quick` (one answer), `thinking` (plan → draft → critique → revise), `swarm` (a planner splits the goal and parallel workers claim tasks).
- **Pause and resume.** If every key cools down, the swarm checkpoints and `resume` picks up exactly where it stopped. An `overnight` mode waits and keeps going instead.
- **A Researcher agent** whose only job is to search, read pages and file sources and examples as shared notes.
- **Plugins** that give agents tools: files, web search, shell (run-and-fix), Termux:API.
- **Dashboard** with live status lights. Tap a key to send a task to just that key.
- **Everything editable** in plain files. Changes apply without a restart.

## Quick start (Termux)

```bash
pkg update && pkg install python git
git clone https://github.com/h12eheh/Project-Ruche
cd Project-Ruche
python -m ruche init          # creates keys.toml and lists where to get free keys
# open keys.toml and paste your keys
python -m ruche test-keys     # checks every key works
python -m ruche ask "Build a spinning 3D cube in one HTML file" --mode swarm
python -m ruche serve         # dashboard: open the printed link in your browser
```

Needs Python 3.11+ and nothing else (standard library only).

Other commands: `status`, `goals`, `show <id>`, `resume <id>`, `tools`. Add `--key NAME` to `ask` to send everything to one key.

## Get free keys

Run `python -m ruche init` for the signup links. The built-in providers are Google Gemini, Groq, Cerebras, OpenRouter, Mistral, GitHub Models and local Ollama. Free limits and model IDs change often, so check each provider's console and edit `config/providers.toml`.

**One real account per person per provider.** Each family member makes their own key with their own account. Creating fake accounts to dodge limits breaks provider rules and gets accounts banned.

## Make it yours

| File | What you change |
|---|---|
| `keys.toml` | Your keys (git-ignored, never uploaded) |
| `config/providers.toml` | Providers, models, limits, capability tags, quality ratings |
| `config/roles.toml` | Roles: which tools, what they need, how strong a model they get |
| `config/modes.toml` | Modes are recipes. Copy one, rename it, tweak the roles and worker count |
| `config/plugins.toml` | Which plugins load and the approval policy |
| `prompts/*.md` | Every agent's personality and rules, re-read on every call |
| `plugins/*.py` | Drop in a Python file with a `register(api)` function to add tools |

A plugin is this small:

```python
def register(api):
    api.tool("shout", lambda text: text.upper(), permission="read",
             description="Uppercase some text.", args="text")
```

## Safety

- **Keys stay local.** They live in `keys.toml` (git-ignored) or environment variables. The dashboard never shows them. No telemetry.
- **Write tools ask first.** `read` tools run freely. `write` tools (shell commands, clipboard writes) need your approval on the terminal. Only tools you list in `auto_approve` skip the prompt. File writes are confined to the `workspace/` folder.
- **Web pages are untrusted.** The page fetcher blocks private and local addresses so a poisoned page can't point an agent at your own machine.
- **The dashboard is local-only.** It listens on `127.0.0.1`, needs a random token, and checks the Host header.

## Run the tests

```bash
python -m unittest discover -s tests
```

## Roadmap

See [ROADMAP.md](ROADMAP.md): Android APK, long-session memory, git auto-commit and undo, a built-in run-and-fix loop, self-benchmarking keys, and more.

## License

MIT. See [LICENSE](LICENSE).
