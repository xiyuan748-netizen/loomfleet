"""Durable run and job tables with a bounded, write-back working set.

The controller owns this module under one lock. Active records stay in memory
until a terminal state is committed. History reads do not hydrate the full
database. Schema 2 kept everything in a single JSON document.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import MutableMapping
from itertools import islice
from pathlib import Path

SCHEMA = 3
LIVE = frozenset(("working", "merging", "queue", "busy", "waiting", "preparing"))
TABLES = ("runs", "jobs")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def meta(db: sqlite3.Connection) -> dict:
    """Also used by offline checkpoints created by 0.2."""
    row = db.execute("SELECT data FROM mesh WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {}


class Records(MutableMapping):
    def __init__(self, db, kind):
        self.db = db
        self.kind = kind
        self._keys = {}
        self._cache = {}
        self._saved = {}
        self._deleted = set()
        self._children = {}
        cursor = db.execute(
            "SELECT uid,owner,status,CASE WHEN status IN ('working','merging','queue','busy','waiting','preparing') THEN payload END FROM records WHERE kind=? ORDER BY seq",
            (kind,),
        )
        for uid, owner, status, body in cursor:
            self._keys[uid] = owner
            if owner:
                self._children.setdefault(owner, {})[uid] = None
            if status in LIVE:
                self._cache[uid] = json.loads(body)
                self._saved[uid] = body

    def __len__(self):
        return len(self._keys)

    def __iter__(self):
        return iter(self._keys)

    def __contains__(self, uid):
        return uid in self._keys

    def __getitem__(self, uid):
        if uid not in self._keys:
            raise KeyError(uid)
        if uid not in self._cache:
            body = self.db.execute(
                "SELECT payload FROM records WHERE kind=? AND uid=?", (self.kind, uid)
            ).fetchone()[0]
            self._cache[uid] = json.loads(body)
            self._saved[uid] = body
        return self._cache[uid]

    def __setitem__(self, uid, row):
        if row.get("id") != uid:
            raise ValueError("Record ID mismatch")
        owner = row.get("run", "")
        if uid in self._keys and self._keys[uid] != owner:
            raise ValueError("Cannot move a job between runs")
        self._keys[uid] = owner
        if owner:
            self._children.setdefault(owner, {})[uid] = None
        self._cache[uid] = row
        self._deleted.discard(uid)

    def __delitem__(self, uid):
        owner = self._keys.pop(uid)
        if owner:
            children = self._children[owner]
            children.pop(uid)
            if not children:
                self._children.pop(owner)
        self._cache.pop(uid, None)
        self._saved.pop(uid, None)
        self._deleted.add(uid)

    def children(self, owner):
        return [self[uid] for uid in self._children.get(owner, ())]

    def active(self):
        return [entry for entry in self._cache.values() if entry["status"] in LIVE]

    def recent(self, limit=100, offset=0):
        # A read-only projection, so looking at history has no effect on writes.
        return [
            self.peek(uid)
            for uid in islice(reversed(self._keys), offset, offset + limit)
        ]

    def peek(self, uid):
        if uid in self._cache:
            return self._cache[uid]
        if uid not in self._keys:
            raise KeyError(uid)
        return json.loads(
            self.db.execute(
                "SELECT payload FROM records WHERE kind=? AND uid=?", (self.kind, uid)
            ).fetchone()[0]
        )

    def write(self):
        self.db.executemany(
            "DELETE FROM records WHERE kind=? AND uid=?",
            [(self.kind, k) for k in self._deleted],
        )
        dirty = {}
        for k, v in self._cache.items():
            body = encode(v)
            if body != self._saved.get(k):
                self.db.execute(
                    """INSERT INTO records(kind,uid,owner,status,payload) VALUES(?,?,?,?,?)
                    ON CONFLICT(kind,uid) DO UPDATE SET status=excluded.status,payload=excluded.payload""",
                    (self.kind, k, self._keys[k], v["status"], body),
                )
                dirty[k] = body
        return dirty

    def committed(self, dirty):
        self._deleted.clear()
        self._saved.update(dirty)
        for k in list(self._cache):
            if self._cache[k]["status"] not in LIVE:
                self._cache.pop(k)
                self._saved.pop(k, None)


def commit(db, state):
    with db:
        changes = {section: state[section].write() for section in TABLES}
        raw = encode({k: v for k, v in state.items() if k not in TABLES})
        db.execute(
            """INSERT INTO mesh(id,data) VALUES(1,?)
                    ON CONFLICT(id) DO UPDATE SET data=excluded.data
                    WHERE data<>excluded.data""",
            (raw,),
        )
    for section in TABLES:
        state[section].committed(changes[section])


def open_store(path: Path, defaults: dict):
    db = sqlite3.connect(path, timeout=20, check_same_thread=False)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA:
            raise ValueError("Newer database. Upgrade Loomfleet to start this hub.")
        db.execute("CREATE TABLE IF NOT EXISTS mesh(id integer primary key,data text)")
        raw = meta(db)
        legacy = {name: raw.pop(name, {}) for name in TABLES}
        if version < SCHEMA and raw:
            # Keep the previous database as a private, local rollback point.
            old = path.with_name("pre-v3.sqlite")
            if not old.exists():
                tmp = old.with_suffix(".partial")
                copy = sqlite3.connect(tmp)
                try:
                    db.backup(copy)
                finally:
                    copy.close()
                tmp.replace(old)
        db.execute("""CREATE TABLE IF NOT EXISTS records(
            seq INTEGER PRIMARY KEY,kind TEXT NOT NULL,uid TEXT NOT NULL,
            owner TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,UNIQUE(kind,uid))""")
        db.execute("CREATE INDEX IF NOT EXISTS record_order ON records(kind,seq)")
        state = {**defaults, **raw}
        for name in TABLES:
            state[name] = Records(db, name)
            state[name].update(legacy[name])
        if version < SCHEMA:
            commit(db, state)
            db.execute(f"PRAGMA user_version={SCHEMA}")
        return db, state
    except BaseException:
        db.close()
        raise
