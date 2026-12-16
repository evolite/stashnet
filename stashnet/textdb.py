"""The text Read text found in scenes and images: <data>/search/text.db, SQLite from Python's standard library.

One row per item: items(code "scene:3" / "image:2", src, text (a JSON list), frames, norm, seen). norm is the text
normalised (text.normalise) for the text mode's query; seen marks the items a full Read text listed, so it can
drop the rest once it has listed everything. meta holds the reading rules (text.RULES): when they change,
everything is read again. WAL mode lets the text and studio modes read while Read text writes.

Before 0.23.0 the text was in text.json, rewritten whole every minute: the first open imports it and renames it
text.json.bak. A store opened only to read (create=False) with neither file is empty and makes no file."""
import json
import os
import sqlite3

import stashnet_text as text

DB, LEGACY = "text.db", "text.json"
CHUNK = 500  # codes per IN (...) query, below SQLite's limit on parameters


class TextStore:
    """{code: {src, text, frames}} of every item whose text was read, kept in SQLite."""

    def __init__(self, folder, create=False):
        self.path = os.path.join(folder, DB)
        self.db = None
        if not create and not os.path.exists(self.path) and not os.path.exists(os.path.join(folder, LEGACY)):
            return
        os.makedirs(folder, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS items (code TEXT PRIMARY KEY, src TEXT, text TEXT, frames TEXT, "
                        "norm TEXT, seen INTEGER DEFAULT 0)")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        rules = self.db.execute("SELECT value FROM meta WHERE key = 'rules'").fetchone()
        if rules is None or rules[0] != str(text.RULES):
            with self.db:
                self.db.execute("DELETE FROM items")
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('rules', ?)", (str(text.RULES),))
        self._import(os.path.join(folder, LEGACY))

    def _import(self, legacy):
        try:
            with open(legacy) as f:
                stored = json.load(f)
        except FileNotFoundError:  # none, or another process moved it in first
            return
        except ValueError:
            stored = {}
        if stored.get("rules") == text.RULES:
            self.put((code, entry) for code, entry in (stored.get("items") or {}).items())
        try:
            os.replace(legacy, legacy + ".bak")
        except FileNotFoundError:
            pass

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __len__(self):
        return self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0] if self.db else 0

    def __bool__(self):
        return bool(self.db) and self.db.execute("SELECT 1 FROM items LIMIT 1").fetchone() is not None

    def __contains__(self, code):
        return bool(self.db) and self.db.execute("SELECT 1 FROM items WHERE code = ?", (code,)).fetchone() is not None

    def __iter__(self):
        if self.db:
            for (code,) in self.db.execute("SELECT code FROM items ORDER BY code"):
                yield code

    def __getitem__(self, code):
        entry = self.get(code)
        if entry is None:
            raise KeyError(code)
        return entry

    def get(self, code, default=None):
        row = self.db.execute("SELECT src, text, frames FROM items WHERE code = ?", (code,)).fetchone() if self.db else None
        return default if row is None else {"src": row[0], "text": json.loads(row[1]), "frames": row[2]}

    def items(self):
        for code in self:
            yield code, self[code]

    def src_of(self, codes):
        """{code: src} of those of `codes` whose text is stored."""
        out, codes = {}, list(codes)
        for at in range(0, len(codes) if self.db else 0, CHUNK):
            part = codes[at:at + CHUNK]
            out.update(self.db.execute(f"SELECT code, src FROM items WHERE code IN ({','.join('?' * len(part))})",
                                       part).fetchall())
        return out

    def put(self, entries, run=0):
        """Stores (code, {src, text, frames}) pairs, in one transaction, as seen in the run `run`."""
        with self.db:
            self.db.executemany(
                "INSERT INTO items (code, src, text, frames, norm, seen) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(code) DO "
                "UPDATE SET src = excluded.src, text = excluded.text, frames = excluded.frames, norm = excluded.norm, "
                "seen = excluded.seen",
                ((code, e.get("src"), json.dumps(e.get("text") or []), e.get("frames"),
                  text.normalise(" ".join(e.get("text") or [])), run) for code, e in entries))

    def delete(self, codes):
        codes = list(codes)
        with self.db:
            for at in range(0, len(codes), CHUNK):
                part = codes[at:at + CHUNK]
                self.db.execute(f"DELETE FROM items WHERE code IN ({','.join('?' * len(part))})", part)

    def remap(self, mapping):
        """Re-keys every item for another Stash: `mapping` {old code: (new code, new src)}; items not in it are
        dropped. The codes pass through a "~" prefix, so an old code that is another item's new one never clashes."""
        with self.db:
            self.db.execute("CREATE TEMP TABLE remap (old TEXT PRIMARY KEY, new TEXT, src TEXT)")
            self.db.executemany("INSERT INTO remap VALUES (?, ?, ?)", ((old, new, src) for old, (new, src) in mapping.items()))
            self.db.execute("DELETE FROM items WHERE code NOT IN (SELECT old FROM remap)")
            self.db.execute("UPDATE items SET src = (SELECT src FROM remap WHERE old = items.code), "
                            "code = '~' || (SELECT new FROM remap WHERE old = items.code), seen = 0")
            self.db.execute("UPDATE items SET code = substr(code, 2)")
            self.db.execute("DROP TABLE remap")

    def mark_seen(self, codes, run):
        """A full Read text listed `codes` in its run `run`."""
        codes = list(codes)
        with self.db:
            for at in range(0, len(codes), CHUNK):
                part = codes[at:at + CHUNK]
                self.db.execute(f"UPDATE items SET seen = ? WHERE code IN ({','.join('?' * len(part))})", [run, *part])

    def drop_unseen(self, run):
        """After a full Read text listed everything: drops the items it didn't list (gone from Stash). Returns how many."""
        with self.db:
            return self.db.execute("DELETE FROM items WHERE seen != ?", (run,)).rowcount

    def counts(self):
        """{kind: items whose text is stored}."""
        if not self.db:
            return {}
        return dict(self.db.execute("SELECT substr(code, 1, instr(code, ':') - 1), COUNT(*) FROM items GROUP BY 1"))

    def matching(self, kinds, query=None):
        """The codes of `kinds` whose text was read, those whose text contains `query` (normalised) when given; SQLite
        scans the norm column, so no text is loaded."""
        if not self.db:
            return []
        where = " OR ".join("code LIKE ?" for _ in kinds) or "0"
        params = [f"{kind}:%" for kind in kinds]
        if query is not None:
            where, params = f"({where}) AND instr(norm, ?) > 0", [*params, query]
        return [code for (code,) in self.db.execute(f"SELECT code FROM items WHERE {where} ORDER BY code", params)]
