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
from time import time_ns

import numpy as np

from .voice import digest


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


class Hashes:
    """The SHA-256 of original files, kept in one table of a project's store by path, size, times and inode,
    so that an original is read again only once it changes. A program can set back the time a file was
    modified but not the time its inode changed, which every write moves. An original changed less than
    2 seconds before it is read, the coarsest step of a file time (FAT), is hashed and not kept, since a
    second write within one step can leave the same times. The table holds the originals of the last
    inventory. Without a store every file is hashed."""

    def __init__(self, store=None):
        self.shelf = store and store.shelf("hashes", ())
        index = self.shelf and self.shelf.path("index", ".json")
        self.table = json.loads(index.read_text(encoding="utf8")) if index and index.is_file() else {}
        self.used = {}

    def __call__(self, path):
        if not self.shelf:
            return digest(path)
        name = str(Path(path).absolute())
        before = os.stat(name)
        stamp = [before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino]
        entry = self.used.get(name) or self.table.get(name)
        if entry and entry[:4] == stamp:
            self.shelf.found += 1
            self.used[name] = entry
            return entry[4]
        since = time_ns()
        sha = digest(Path(name))
        self.shelf.notes["hashed"] = self.shelf.notes.get("hashed", 0) + 1
        after = os.stat(name)
        steady = [after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino] == stamp
        if steady and max(stamp[1:3]) < since - 2 * 10**9:
            self.used[name] = [*stamp, sha]
            self.shelf.kept += 1
        return sha

    def save(self):
        if self.shelf and self.used != self.table:
            part = self.shelf.path("index", f".json.{os.getpid()}")
            part.write_text(json.dumps(self.used, ensure_ascii=False), encoding="utf8")
            part.replace(self.shelf.path("index", ".json"))
            self.table = dict(self.used)
