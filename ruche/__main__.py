import sys
from pathlib import Path

_args = sys.argv[1:]
_keys = Path.cwd() / "keys.toml"
_ready = _keys.exists() and "paste-your-key-here" not in _keys.read_text()
if _args[:1] == ["setup"] or (not _args and not _ready):
    from .setup import run
    run(Path.cwd())
else:
    from .cli import main
    main(_args or ["status"])
