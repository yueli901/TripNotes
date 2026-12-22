"""Work done for each photograph, kept by the content it was made from.

A project keeps this store beside its work folder. `make` clears the work folder and keeps the store,
so a photograph read again from the same file, with the same settings, by the same code and the same
libraries, is not worked on again. `clean` deletes the store too. Each kind of work has a folder named
by a hash of the source of the modules that do it, of the library versions and of its settings. A
change to any of them starts a new folder and removes the old one. An entry counts once its record is
written, after its files. Its files are read-only and are linked into the work folder, so a step that
wrote to one in place would fail instead of changing the store. A drive that refuses links and
permissions, such as a Windows drive seen from WSL, gets copies that stay writable.
"""
from contextlib import suppress
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import threading

import numpy as np


def versions(*names):
    return {n: getattr(importlib.import_module(n), "__version__", "") for n in ("numpy", "PIL", *names)}


class Store:
    """The shelves of one project's store, and how much each build took from them and put on them."""

    def __init__(self, root):
        self.root, self.shelves = Path(root), {}

    def shelf(self, kind, modules, libraries=(), **settings):
        self.shelves[kind] = Shelf(self.root, kind, modules, libraries, **settings)
        return self.shelves[kind]

    def counts(self):
        return {kind: dict(found=s.found, kept=s.kept, **s.notes) for kind, s in self.shelves.items()}


class Shelf:
    """The kept results of one kind of work."""

    def __init__(self, store, kind, modules, libraries=(), **settings):
        made = hashlib.sha256()
        for module in modules:
            made.update(Path(module).read_bytes())
        made.update(json.dumps(dict(settings, versions=versions(*libraries)), sort_keys=True, default=str).encode())
        self.folder = Path(store) / kind / made.hexdigest()[:16]
        if self.folder.parent.is_dir():
            for old in self.folder.parent.iterdir():
                if old != self.folder:
                    shutil.rmtree(old)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.found = self.kept = 0
        self.notes = {}
        self.lock = threading.Lock()

    @staticmethod
    def key(*parts):
        return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:32]

    def path(self, key, suffix):
        return self.folder / (key + suffix)

    def get(self, key):
        path = self.path(key, ".json")
        if not path.is_file():
            return None
        with self.lock:
            self.found += 1
        return json.loads(path.read_text(encoding="utf8"))

    def keep(self, key, record, **files):
        """Keep a record, with files of the work folder linked in by their suffix, such as jpg=path."""
        for suffix, source in files.items():
            target = self.path(key, "." + suffix)
            if target.exists():
                target.unlink()
            try:
                os.link(source, target)
            except OSError:
                shutil.copyfile(source, target)
            with suppress(OSError):
                os.chmod(target, 0o400)
        part = self.path(key, f".json.{os.getpid()}-{threading.get_ident()}")
        part.write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
        part.replace(self.path(key, ".json"))
        with self.lock:
            self.kept += 1

    def array(self, key, vector):
        part = self.path(key, f".npy.{os.getpid()}")
        with open(part, "wb") as f:
            np.save(f, vector)
        part.replace(self.path(key, ".npy"))

    def place(self, key, suffix, target):
        """Put a kept file at its place in the work folder."""
        try:
            os.link(self.path(key, "." + suffix), target)
        except OSError:
            shutil.copyfile(self.path(key, "." + suffix), target)
