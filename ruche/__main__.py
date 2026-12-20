import sys
from pathlib import Path

_args = sys.argv[1:]
if _args[:1] == ["setup"]:
    from .setup import run
    run(Path.cwd())
else:
    from .cli import main
    main(_args or ["serve"])
