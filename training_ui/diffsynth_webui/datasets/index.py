"""Rebuildable browse index for large JSONL datasets. Never used for training."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing, contextmanager

from . import storage as ds
from .schema import is_empty
from .validation import check


def _values(record):
    item = record["item"]
    prompt = item.get("prompt")
    paths = [p.as_posix() for p in ds.sample_files(item)]
    if isinstance(prompt, str):
        paths.append(prompt)
    return (
        record["index"], bool(record["errors"]), is_empty(prompt),
        "\n".join(paths).casefold(), json.dumps(record, ensure_ascii=False),
    )


def _populate(conn, name, layout):
    conn.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY, errors INTEGER, empty INTEGER, search_text TEXT, record TEXT)")
    records = check(name, ds.read_metadata(name), layout)
    conn.executemany("INSERT INTO samples VALUES(?,?,?,?,?)", map(_values, records))


def _use_disk_index(name):
    metadata = ds.metadata_path(name)
    return metadata.is_file() and metadata.stat().st_size >= 128 * 1024


@contextmanager
def _memory_index(name, layout):
    with closing(sqlite3.connect(":memory:")) as conn:
        _populate(conn, name, layout)
        yield conn


@contextmanager
def _disk_index(name, version, layout, refresh=False):
    path = ds.index_cache(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = json.dumps(["search_text", version, layout], sort_keys=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS current_view (key TEXT, built REAL)")
        current = conn.execute("SELECT key, built FROM current_view").fetchone()
        if refresh or not current or current[0] != key or time.time() - current[1] > 600:
            conn.execute("BEGIN")
            conn.execute("DROP TABLE IF EXISTS samples")
            _populate(conn, name, layout)
            conn.execute("DELETE FROM current_view")
            conn.execute("INSERT INTO current_view VALUES(?,?)", (key, time.time()))
        yield conn


def selected_items(name, version, layout, indices):
    if not _use_disk_index(name):
        rows = ds.read_metadata(name)
        if any(i < 0 or i >= len(rows) for i in indices):
            raise ValueError("Invalid sample selection")
        return [rows[i] for i in indices]

    with _disk_index(name, version, layout) as conn:
        items = []
        for offset in range(0, len(indices), 900):
            batch = indices[offset:offset + 900]
            marks = ",".join("?" for _ in batch)
            rows = conn.execute(f"SELECT record FROM samples WHERE id IN ({marks}) ORDER BY id", batch)
            items.extend(json.loads(row[0])["item"] for row in rows)
        if len(items) != len(indices):
            raise ValueError("Invalid sample selection")
        return items


def browse(name, version, layout, status, search, page, size, refresh=False, indices_only=False):
    index = _disk_index(name, version, layout, refresh) if _use_disk_index(name) else _memory_index(name, layout)
    with index as conn:
        where = {"errors": "errors=1", "empty": "empty=1", "ready": "errors=0"}.get(
            status, "1"
        )
        args = []
        if search:
            where += " AND instr(search_text, ?) > 0"
            args.append(search.casefold())
        if indices_only:
            ids = conn.execute("SELECT id FROM samples WHERE " + where + " ORDER BY id", args)
            return {"indices": [row[0] for row in ids]}
        total, errors, empty = conn.execute(
            "SELECT count(*),total(errors),total(empty) FROM samples"
        ).fetchone()
        counts = {
            "total": total,
            "errors": int(errors),
            "empty": int(empty),
            "ready": total - int(errors),
        }
        n = counts.get(status, total)
        if search:
            n = conn.execute("SELECT count(*) FROM samples WHERE " + where, args).fetchone()[0]
        rows = conn.execute(
            "SELECT record FROM samples WHERE " + where + " ORDER BY id LIMIT ? OFFSET ?",
            [*args, size, (page - 1) * size],
        )
        return {"counts": counts, "total": n, "records": [json.loads(row[0]) for row in rows]}
