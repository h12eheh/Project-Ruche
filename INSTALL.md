# 📲 Install Ruche, step by step

No coding experience needed. Budget about 15 minutes, most of it signing up for free keys.

You need: an Android phone, an internet connection, and a Google or GitHub account for the free keys.

---

## Step 1: Install Termux

Termux is a free terminal app for Android. **Don't use the Play Store version. It is outdated and breaks.**

Get it from one of these:

- [F-Droid](https://f-droid.org/packages/com.termux/) (install the F-Droid app first, then Termux), or
- [GitHub releases](https://github.com/termux/termux-app/releases) (download the `.apk` that matches your phone, usually `arm64-v8a`)

If Android asks, allow installing apps from that source.

## Step 2: Update Termux

Open Termux and run these. When it asks `Y/n`, type `y` and press Enter.

```bash
pkg update && pkg upgrade
```

If it complains about mirrors, run `termux-change-repo`, pick any mirror, then try again.

## Step 3: Install Python and Git

```bash
pkg install python git
```

Check it worked:

```bash
python --version
```

You should see **3.11 or higher**.

## Step 4: Download Ruche

```bash
git clone https://github.com/h12eheh/Project-Ruche
cd Project-Ruche
```

## Step 5: Set up your key file

```bash
python -m ruche init
```

This creates `keys.toml` (your private key file, which is never uploaded) and prints where to get free keys.

## Step 6: Get free keys

Start with these two. Each takes about two minutes.

| Provider | Get a key | Good for |
|---|---|---|
| Google Gemini | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Big context, images |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) | Very fast answers |

More keys means more speed and more free capacity:

| Provider | Get a key |
|---|---|
| Cerebras | [cloud.cerebras.ai](https://cloud.cerebras.ai) |
| OpenRouter | [openrouter.ai/keys](https://openrouter.ai/keys) |
| Mistral | [console.mistral.ai/api-keys](https://console.mistral.ai/api-keys) |
| GitHub Models | [github.com/settings/personal-access-tokens](https://github.com/settings/personal-access-tokens) (needs the "models" permission) |

**Rule: one real account per person per provider.** Family members each make their own key with their own account. Fake accounts to dodge limits get banned.

Free limits and model names change. If something doesn't work later, check the provider's page.

## Step 7: Paste your keys in

Open the file in the Termux editor:

```bash
nano keys.toml
```

Replace each `paste-your-key-here` with your real key, keeping the quotation marks. To add more keys, copy a `[[key]]` block and give it a new `name`.

**Typing in nano on a phone:**
- Paste: long-press the screen and tap Paste.
- Save and exit: tap **CTRL** in the extra-keys row, then **X**, then press **Y**, then **Enter**.

## Step 8: Test your keys

```bash
python -m ruche test-keys
```

You want a ✅ next to each key. If you see ❌:

| Message | What it means |
|---|---|
| `HTTP 401` or `403` | The key is wrong. Copy it again and check for spaces |
| `HTTP 404` or "model not found" | A model name changed. Edit `config/providers.toml` |
| `rate limited` | Just wait. The key is cooling down |

## Step 9: Give the hive its first goal

A quick question:

```bash
python -m ruche ask "Explain how a hash map works in 3 sentences"
```

The full swarm, with many keys working together:

```bash
python -m ruche ask "Build a spinning 3D cube in one HTML file" --mode swarm
```

When it asks `Allow tool ...? [y/N]`, an agent wants to run something on your phone. Read it and type `y` to allow or `n` to refuse.

Things it made are saved in the `workspace/` folder.

## Step 10: Open the dashboard

```bash
python -m ruche serve
```

It prints a link starting with `http://127.0.0.1:8787/`. Copy the whole link (it includes `?t=...`) and open it in your phone's browser. You'll see a light for every key, and you can tap a key to send a goal to just that one.

Press **CTRL+C** in Termux to stop it.

---

## Optional extras

**Phone powers (clipboard, battery):**

```bash
pkg install termux-api
```

Then install the **Termux:API** app from the same place you got Termux.

**Let the Researcher search the web.** Get a free key from [Tavily](https://tavily.com) or [Brave Search](https://brave.com/search/api/), then:

```bash
echo 'export TAVILY_API_KEY=your-key-here' >> ~/.bashrc
```

Close and reopen Termux so it takes effect. (For Brave, use `BRAVE_API_KEY` instead.)

**Keep it running overnight.** Pull down the Termux notification and tap **Acquire wakelock** so Android doesn't put it to sleep. Then use the overnight mode:

```bash
python -m ruche ask "Your big goal" --mode overnight
```

**If a goal pauses** because every key is cooling down:

```bash
python -m ruche goals        # find the goal number
python -m ruche resume 3     # continue goal #3
```

**Update to the newest version:**

```bash
cd Project-Ruche
git pull
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `No module named ruche` | You're not in the folder. Run `cd Project-Ruche` first |
| `python: command not found` | Run `pkg install python` |
| Everything says `cooling` | Normal on free tiers. Wait a minute or add more keys |
| `No search key set` | Do the web search step above |
| Dashboard says 403 | Open the full link Termux printed, including `?t=...` |
| Want to see every key's state | `python -m ruche status` |

## On a computer instead?

The same steps work on Mac, Linux and Windows. Install [Python 3.11+](https://www.python.org/downloads/) and Git, skip the Termux steps, and run the same `git clone` and `python -m ruche` commands.

Stuck? [Open an issue](https://github.com/h12eheh/Project-Ruche/issues) and paste the error.

An Android app (APK) is on the [roadmap](ROADMAP.md).
