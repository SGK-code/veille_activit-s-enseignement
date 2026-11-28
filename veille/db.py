"""Stockage SQLite (un simple fichier, versionné dans le dépôt par GitHub Actions)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS snapshot (num TEXT PRIMARY KEY, id TEXT NOT NULL, etat TEXT, path TEXT);
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY, num TEXT, texte TEXT, date_debut TEXT, date_fin TEXT,
    etat TEXT, source TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS jorf_texts (
    cid TEXT PRIMARY KEY, title TEXT, date_publi TEXT, nature TEXT, summary TEXT, seen_at TEXT
);
CREATE TABLE IF NOT EXISTS code_changes (
    run_date TEXT, kind TEXT, num TEXT, old_id TEXT, new_id TEXT, path TEXT, summary TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    run_date TEXT, code_changes INTEGER, jorf_texts INTEGER, llm_calls INTEGER, report TEXT
);
-- changements d'articles déjà publiés mais pas encore applicables
CREATE TABLE IF NOT EXISTS upcoming (
    num TEXT, future_key TEXT, kind TEXT, date_effet TEXT, current_id TEXT, future_id TEXT,
    path TEXT, source TEXT, summary TEXT, first_seen TEXT,
    status TEXT DEFAULT 'à venir', reminded INTEGER DEFAULT 0,
    PRIMARY KEY (num, future_key)
);
"""


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        # migration des bases créées avant l'ajout des versions d'articles
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(articles)")}
        for col in ("versions", "source_fin"):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE articles ADD COLUMN {col} TEXT")
        if "run_date" not in {r[1] for r in self.conn.execute("PRAGMA table_info(jorf_texts)")}:
            self.conn.execute("ALTER TABLE jorf_texts ADD COLUMN run_date TEXT")

    # meta
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))

    # snapshot du code
    def load_snapshot(self) -> dict[str, dict]:
        rows = self.conn.execute("SELECT num, id, etat, path FROM snapshot").fetchall()
        return {r["num"]: {"id": r["id"], "etat": r["etat"], "path": r["path"]} for r in rows}

    def save_snapshot(self, snap: dict[str, dict]) -> None:
        self.conn.execute("DELETE FROM snapshot")
        self.conn.executemany(
            "INSERT INTO snapshot(num, id, etat, path) VALUES (?, ?, ?, ?)",
            [(n, v["id"], v.get("etat"), v.get("path")) for n, v in snap.items()],
        )

    # cache des versions d'articles (un id LEGIARTI = une version figée)
    def get_article(self, article_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM articles WHERE id=?", (article_id,)).fetchone()
        if not row:
            return None
        art = dict(row)
        art["versions"] = json.loads(art.get("versions") or "[]")
        return art

    def put_article(self, art: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO articles(id, num, texte, date_debut, date_fin, etat, source, source_fin, versions, "
            "fetched_at) VALUES (:id, :num, :texte, :date_debut, :date_fin, :etat, :source, :source_fin, :versions, "
            ":fetched_at)",
            {"source_fin": None, **art, "versions": json.dumps(art.get("versions") or [], ensure_ascii=False),
             "fetched_at": datetime.now().isoformat(timespec="seconds")},
        )

    # changements à venir
    def upcoming_exists(self, num: str, key: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM upcoming WHERE num=? AND future_key=?", (num, key)).fetchone() is not None

    def save_upcoming(self, e: dict, today: str, reminded: bool = False) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO upcoming(num, future_key, kind, date_effet, current_id, future_id, path, source, "
            "summary, first_seen, status, reminded) VALUES (?,?,?,?,?,?,?,?,?,?, 'à venir', ?)",
            (e["num"], e["future_key"], e["kind"], e.get("date_effet"), e.get("old_id"), e.get("new_id"),
             e.get("path"), e.get("source"), e.get("summary"), today, int(reminded)),
        )

    def pending_upcoming(self, today: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM upcoming WHERE status='à venir' AND (date_effet IS NULL OR date_effet > ?) "
            "ORDER BY date_effet IS NULL, date_effet, num", (today,)).fetchall()
        return [dict(r) for r in rows]

    def due_reminders(self, today: str, until: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM upcoming WHERE status='à venir' AND reminded=0 AND date_effet > ? AND date_effet <= ? "
            "ORDER BY date_effet, num", (today, until)).fetchall()
        return [dict(r) for r in rows]

    def mark_reminded(self, rows: list[dict]) -> None:
        self.conn.executemany("UPDATE upcoming SET reminded=1 WHERE num=? AND future_key=?",
                              [(r["num"], r["future_key"]) for r in rows])

    def refresh_upcoming_status(self, today: str, keys: set, complete: bool) -> None:
        """Passe en « appliqué » ce dont la date est atteinte ; en « retiré » ce qui a disparu
        de Légifrance (report ou annulation) — seulement si la liste du passage est complète."""
        self.conn.execute("UPDATE upcoming SET status='appliqué' WHERE status='à venir' AND date_effet <= ?", (today,))
        if not complete:
            return
        rows = self.conn.execute("SELECT num, future_key, status FROM upcoming WHERE status IN ('à venir','retiré')")
        for r in rows.fetchall():
            present = (r["num"], r["future_key"]) in keys
            new_status = "à venir" if present else "retiré"
            if new_status != r["status"]:
                self.conn.execute("UPDATE upcoming SET status=? WHERE num=? AND future_key=?",
                                  (new_status, r["num"], r["future_key"]))

    def announced_on(self, kind: str, old_id: str | None, new_id: str | None) -> str | None:
        key = f"ABROG:{old_id}" if kind == "abrogé" else new_id
        if not key:
            return None
        row = self.conn.execute("SELECT first_seen FROM upcoming WHERE future_key=?", (key,)).fetchone()
        return row["first_seen"] if row else None

    # JORF
    def jorf_seen(self, cid: str) -> bool:
        return self.conn.execute("SELECT 1 FROM jorf_texts WHERE cid=?", (cid,)).fetchone() is not None

    def save_jorf(self, item: dict, run_date: str | None = None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO jorf_texts(cid, title, date_publi, nature, summary, seen_at, run_date) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item["cid"], item["title"], item.get("date"), item.get("nature"), item.get("summary"),
             datetime.now().isoformat(timespec="seconds"), run_date),
        )

    def save_code_change(self, run_date: str, ch: dict) -> None:
        self.conn.execute(
            "INSERT INTO code_changes(run_date, kind, num, old_id, new_id, path, summary) VALUES (?,?,?,?,?,?,?)",
            (run_date, ch["kind"], ch["num"], ch.get("old_id"), ch.get("new_id"), ch.get("path"), ch.get("summary")),
        )

    def log_run(self, run_date: str, n_code: int, n_jorf: int, llm_calls: int, report: str | None) -> None:
        self.conn.execute(
            "INSERT INTO runs(run_date, code_changes, jorf_texts, llm_calls, report) VALUES (?,?,?,?,?)",
            (run_date, n_code, n_jorf, llm_calls, report),
        )

    # reprise de la partie IA d'une veille déjà enregistrée
    def last_run_date(self) -> str | None:
        row = self.conn.execute("SELECT run_date FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
        return row["run_date"] if row else None

    def jorf_by_day(self, day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT cid, title, date_publi AS date, nature, summary FROM jorf_texts "
            "WHERE run_date=? OR (run_date IS NULL AND substr(seen_at,1,10)=?)", (day, day)).fetchall()
        return [dict(r) for r in rows]

    def code_changes_by_day(self, day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT rowid AS _rowid, kind, num, old_id, new_id, path, summary FROM code_changes WHERE run_date=?",
            (day,)).fetchall()
        return [dict(r) for r in rows]

    def upcoming_by_day(self, day: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT num, future_key, kind, date_effet, current_id AS old_id, future_id AS new_id, path, source, summary "
            "FROM upcoming WHERE first_seen=? ORDER BY date_effet IS NULL, date_effet, num", (day,)).fetchall()
        return [{**dict(r), "upcoming": True} for r in rows]

    def reminded_around(self, day: str, window: int) -> list[dict]:
        from datetime import date, timedelta
        until = (date.fromisoformat(day) + timedelta(days=window)).isoformat()
        rows = self.conn.execute(
            "SELECT * FROM upcoming WHERE reminded=1 AND first_seen < ? AND date_effet > ? AND date_effet <= ? "
            "ORDER BY date_effet, num", (day, day, until)).fetchall()
        return [dict(r) for r in rows]

    def update_summaries(self, jorf_items: list[dict], changes: list[dict], upcoming: list[dict]) -> None:
        self.conn.executemany("UPDATE jorf_texts SET summary=? WHERE cid=?",
                              [(i["summary"], i["cid"]) for i in jorf_items if i.get("summary")])
        self.conn.executemany("UPDATE code_changes SET summary=? WHERE rowid=?",
                              [(c["summary"], c["_rowid"]) for c in changes if c.get("summary") and c.get("_rowid")])
        self.conn.executemany("UPDATE upcoming SET summary=? WHERE num=? AND future_key=?",
                              [(e["summary"], e["num"], e["future_key"]) for e in upcoming if e.get("summary")])

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()
