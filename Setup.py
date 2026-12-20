"""Guided setup: paste keys, provider is detected, keys are saved and tested."""
from pathlib import Path

PREFIXES = [("AIza", "gemini"), ("gsk_", "groq"), ("csk-", "cerebras"),
            ("sk-or-", "openrouter"), ("github_pat_", "github"), ("ghp_", "github")]


def detect(secret, providers):
    if secret.lower() == "ollama" and "ollama" in providers:
        return "ollama"
    for prefix, name in PREFIXES:
        if secret.startswith(prefix) and name in providers:
            return name
    return None


def run(home):
    from .app import App
    from .cli import cmd_test_keys
    home = Path(home)
    path = home / "keys.toml"
    providers = App(home).cfg.providers
    names = list(providers)
    print("🐝 Ruche setup\n")
    for i, n in enumerate(names, 1):
        print(f"  {i}. {n:11} {providers[n].get('signup', '')}")
    print("\nOpen a link, make a free key, copy it, then paste it here.")
    print("Press Enter on an empty line when you're done.\n")
    old = path.read_text() if path.exists() else ""
    if "paste-your-key-here" in old:
        old = ""
    blocks, counts = [], {}
    while True:
        secret = input("Paste a key: ").strip().strip("\"'")
        if not secret:
            break
        prov = detect(secret, providers)
        if prov:
            print(f"  looks like {prov}")
        else:
            pick = input(f"  which provider? (1-{len(names)}): ").strip()
            if not (pick.isdigit() and 1 <= int(pick) <= len(names)):
                print("  skipped")
                continue
            prov = names[int(pick) - 1]
        n = counts.get(prov, old.count(f'provider = "{prov}"')) + 1
        counts[prov] = n
        name = f"Me-{prov}" + (f"-{n}" if n > 1 else "")
        blocks.append(f'\n[[key]]\nname = "{name}"\nprovider = "{prov}"\nsecret = "{secret}"\n')
    if not blocks:
        print("No new keys added.")
        return
    path.write_text(old + "".join(blocks))
    try:
        path.chmod(0o600)
    except OSError:
        pass
    print(f"\nSaved {len(blocks)} key(s). Testing...\n")
    cmd_test_keys(None)
    print('\nTry it:  python -m ruche ask "Build a spinning 3D cube in one HTML file" --mode swarm')
    print("Dashboard:  python -m ruche serve")
