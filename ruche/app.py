"""Wires everything together."""
import time

from .blackboard import Blackboard
from .config import Config
from .keypool import KeyPool
from .modes import Engine
from .plugins import PluginHost
from .router import Router


class App:
    def __init__(self, home=None, transport=None, approve=None, log=None):
        self.cfg = Config(home)
        self.pool = KeyPool(self.cfg.keys, self.cfg.providers, self.cfg.data_dir / "keystate.json")
        self.router = Router(self.cfg, self.pool, transport)
        self.bb = Blackboard(self.cfg.data_dir / "blackboard.db")
        self.plugins = PluginHost(self.cfg)
        self.engine = Engine(self.cfg, self.router, self.bb, self.plugins, approve=approve, log=log)
        self._last_check = 0.0

    def refresh(self):
        """Hot reload: pick up edits to config files without restarting."""
        if time.time() - self._last_check < 1.0:
            return
        self._last_check = time.time()
        if self.cfg.changed():
            self.cfg.load()
            self.pool.update(self.cfg.keys, self.cfg.providers)
            self.plugins.load()
