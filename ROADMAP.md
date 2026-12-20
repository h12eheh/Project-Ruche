# Roadmap

The goal: give anyone **Claude-level results from free keys, for longer**. The recipe is a verified loop (plan, write, run, test, fix, review) on top of many free keys.

## v0.1 (done)

- [x] Key pool with status lights, cooldowns, daily budgets, health scoring
- [x] Capability and quality routing, automatic failover
- [x] Blackboard (SQLite) with tasks, dependencies, notes, retries
- [x] Quick, thinking and swarm modes, plus an overnight swarm
- [x] Pause and resume when every key is cooling down
- [x] Researcher role, with web search and page fetching
- [x] Plugin system with read/write permissions and approvals
- [x] Local dashboard with tap-to-pin keys
- [x] Hot-reloaded config, prompts and plugins
- [x] Test suite (43 tests) and a CI-ready layout

## Next: from 7/10 to 9/10

**Long-session memory**
- [ ] Repo map: a compact outline of every file so small-context models can work on big projects
- [ ] Rolling summaries and file-level retrieval
- [ ] Checkpoint `thinking` mode too, not just `swarm`

**Safe, verified editing**
- [ ] Edit by diff instead of rewriting whole files
- [ ] Auto-commit to git at every step, with one-tap undo
- [ ] Built-in run-and-fix loop: tests, lint and build run automatically and failures go back to the coder
- [ ] Vision critic: screenshot the result and have a vision model say what looks wrong

**Smarter keys**
- [ ] Self-benchmark on setup: each key takes a mini coding test, and models get ranked per role
- [ ] Response caching so repeated prompts and research are never paid for twice
- [ ] Cloudflare Workers AI, Cohere and NVIDIA providers
- [ ] Offline fallback that prefers a local Ollama model when every free tier is spent

**3D, games and algorithms**
- [ ] Built-in Three.js preview server so you can see results on your phone
- [ ] Starter recipes: spinning 3D scene, simple game loop, shader playground
- [ ] OpenSCAD / Blender script roles for modeling on a PC

**More plugins**
- [ ] GitHub (read repos, open pull requests)
- [ ] Telegram / Discord bot to command the hive from any phone
- [ ] Google Drive and Notion/Obsidian knowledge base
- [ ] MCP bridge so any Model Context Protocol server becomes a plugin

**Ship it as an app**
- [ ] Standalone Android APK (web UI plus embedded runtime), built and signed by GitHub Actions into Releases
- [ ] Keys stored in the Android Keystore
- [ ] Guided onboarding: a direct signup link per provider, paste-key box, a test button
- [ ] Share and import presets (modes, roles, plugins) through the repo
- [ ] F-Droid listing
