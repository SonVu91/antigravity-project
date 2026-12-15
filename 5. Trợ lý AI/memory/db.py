"""Local SQLite + Lightweight Semantic Memory Store.

Stores operational tasks, technical notes, procedural user rules, .max asset
library index, portfolio case studies (with batch checkpoints), and pending
Telegram human-in-the-loop approvals.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "memory" / "sqlite" / "ops_tasks.db"


def get_memory_root() -> Path:
    """Resolve memory root directory (supports MEMORY_DIR in .env for Google Drive / OneDrive sync)."""
    custom = os.getenv("MEMORY_DIR", "").strip()
    if custom:
        return Path(custom).expanduser().resolve()
    return BASE_DIR / "memory"


def get_default_db_path() -> Path:
    return get_memory_root() / "sqlite" / "ops_tasks.db"


def get_standards_docs_dir() -> Path:
    docs_dir = get_memory_root() / "standards_docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    return docs_dir


def _tokenize(text: str) -> Counter[str]:
    tokens = re.findall(r"[a-zA-Z0-9_\u00C0-\u1EF9]+", text.lower())
    return Counter(tokens)


def _cosine_similarity(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class MemoryStore:
    """Thread-safe SQLite store with built-in token-vector semantic retrieval."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT,
                    summary TEXT NOT NULL,
                    due_at TEXT,
                    status TEXT NOT NULL DEFAULT 'open',
                    source TEXT DEFAULT 'telegram',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT,
                    content TEXT NOT NULL,
                    material_codes TEXT DEFAULT '[]',
                    source TEXT DEFAULT 'telegram',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT NOT NULL DEFAULT 'global',
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'conversation',
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS asset_library (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    name TEXT NOT NULL,
                    max_file_path TEXT NOT NULL UNIQUE,
                    preview_path TEXT,
                    style_tags TEXT DEFAULT '[]',
                    width_mm REAL,
                    depth_mm REAL,
                    height_mm REAL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS portfolio_cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_name TEXT NOT NULL,
                    folder_path TEXT NOT NULL UNIQUE,
                    cad_files TEXT DEFAULT '[]',
                    skp_files TEXT DEFAULT '[]',
                    max_files TEXT DEFAULT '[]',
                    render_images TEXT DEFAULT '[]',
                    tier1_status TEXT NOT NULL DEFAULT 'pending',
                    tier2_skp_status TEXT NOT NULL DEFAULT 'pending',
                    tier2_max_status TEXT NOT NULL DEFAULT 'pending',
                    extracted_summary TEXT DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pending_approvals (
                    approval_id TEXT PRIMARY KEY,
                    approval_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS study_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    source_urls TEXT DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'queued',
                    current_round INTEGER NOT NULL DEFAULT 0,
                    last_score INTEGER NOT NULL DEFAULT 0,
                    pdf_path TEXT,
                    open_decisions_json TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS open_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    study_id INTEGER,
                    item_key TEXT NOT NULL,
                    description TEXT NOT NULL,
                    options_text TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    locked_value TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_base (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    source_type TEXT NOT NULL DEFAULT 'study_100',
                    content TEXT NOT NULL,
                    pdf_path TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------ Tasks
    def add_task(
        self,
        summary: str,
        project_id: Optional[str] = None,
        due_at: Optional[str] = None,
        source: str = "telegram",
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO tasks (project_id, summary, due_at, source, created_at) VALUES (?, ?, ?, ?, ?)",
                (project_id, summary, due_at, source, now),
            )
            return int(cur.lastrowid)

    def list_tasks(self, status: str = "open") -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY id DESC", (status,)
            ).fetchall()
            return [dict(r) for r in rows]

    def complete_task(self, task_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET status = 'done' WHERE id = ?", (task_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------ Notes
    def add_note(
        self,
        content: str,
        project_id: Optional[str] = None,
        material_codes: Optional[list[str]] = None,
        source: str = "telegram",
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes (project_id, content, material_codes, source, created_at) VALUES (?, ?, ?, ?, ?)",
                (project_id, content, json.dumps(material_codes or [], ensure_ascii=False), source, now),
            )
            return int(cur.lastrowid)

    def search_notes(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        q_vec = _tokenize(query)
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM notes").fetchall()]
        scored = []
        for row in rows:
            blob = f"{row.get('project_id') or ''} {row['content']} {row['material_codes']}"
            score = _cosine_similarity(q_vec, _tokenize(blob))
            if score > 0:
                row["score"] = round(score, 4)
                scored.append(row)
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    # ------------------------------------------------------------- User Rules
    def add_user_rule(
        self,
        title: str,
        content: str,
        scope: str = "global",
        source: str = "conversation",
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO user_rules (scope, title, content, source, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                (scope, title, content, source, now),
            )
            return int(cur.lastrowid)

    def list_user_rules(self, scope: Optional[str] = None, active_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM user_rules WHERE 1=1"
        params: list[Any] = []
        if active_only:
            sql += " AND active = 1"
        if scope:
            sql += " AND (scope = ? OR scope = 'global')"
            params.append(scope)
        sql += " ORDER BY id DESC"
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def toggle_user_rule(self, rule_id: int, active: bool) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE user_rules SET active = ? WHERE id = ?", (1 if active else 0, rule_id)
            )
            return cur.rowcount > 0

    def delete_user_rule(self, rule_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM user_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0

    def retrieve_relevant_rules(self, query: str, scope: Optional[str] = None, limit: int = 5) -> list[dict[str, Any]]:
        rules = self.list_user_rules(scope=scope, active_only=True)
        if not query.strip():
            return rules[:limit]
        q_vec = _tokenize(query)
        scored = []
        for rule in rules:
            blob = f"{rule['scope']} {rule['title']} {rule['content']}"
            score = _cosine_similarity(q_vec, _tokenize(blob))
            rule["score"] = round(score, 4)
            scored.append(rule)
        scored.sort(key=lambda x: (x["score"], x["id"]), reverse=True)
        return scored[:limit]

    # ---------------------------------------------------------- Asset Library
    def upsert_asset(
        self,
        category: str,
        name: str,
        max_file_path: str,
        preview_path: Optional[str] = None,
        style_tags: Optional[list[str]] = None,
        width_mm: Optional[float] = None,
        depth_mm: Optional[float] = None,
        height_mm: Optional[float] = None,
    ) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO asset_library (category, name, max_file_path, preview_path, style_tags, width_mm, depth_mm, height_mm, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(max_file_path) DO UPDATE SET
                    category=excluded.category,
                    name=excluded.name,
                    preview_path=excluded.preview_path,
                    style_tags=excluded.style_tags,
                    width_mm=COALESCE(excluded.width_mm, asset_library.width_mm),
                    depth_mm=COALESCE(excluded.depth_mm, asset_library.depth_mm),
                    height_mm=COALESCE(excluded.height_mm, asset_library.height_mm),
                    updated_at=excluded.updated_at
                """,
                (
                    category.lower(),
                    name,
                    max_file_path,
                    preview_path,
                    json.dumps(style_tags or [], ensure_ascii=False),
                    width_mm,
                    depth_mm,
                    height_mm,
                    now,
                ),
            )

    def search_assets(
        self,
        category: str,
        style_tags: Optional[list[str]] = None,
        target_width_mm: Optional[float] = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        query = f"{category} {' '.join(style_tags or [])}"
        q_vec = _tokenize(query)
        with self._connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM asset_library WHERE category = ? OR category LIKE ?",
                    (category.lower(), f"%{category.lower()}%"),
                ).fetchall()
            ]
            if not rows:
                rows = [dict(r) for r in conn.execute("SELECT * FROM asset_library").fetchall()]

        scored = []
        for row in rows:
            blob = f"{row['category']} {row['name']} {row['style_tags']}"
            sim = _cosine_similarity(q_vec, _tokenize(blob))
            size_bonus = 0.0
            if target_width_mm and row.get("width_mm"):
                diff = abs(float(row["width_mm"]) - target_width_mm) / max(target_width_mm, 1.0)
                size_bonus = max(0.0, 0.3 * (1.0 - diff))
            row["score"] = round(sim + size_bonus, 4)
            scored.append(row)
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    # -------------------------------------------------------- Portfolio Cases
    def upsert_portfolio_case(self, case: dict[str, Any]) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO portfolio_cases (
                    project_name, folder_path, cad_files, skp_files, max_files, render_images,
                    tier1_status, tier2_skp_status, tier2_max_status, extracted_summary, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(folder_path) DO UPDATE SET
                    project_name=excluded.project_name,
                    cad_files=excluded.cad_files,
                    skp_files=excluded.skp_files,
                    max_files=excluded.max_files,
                    render_images=excluded.render_images,
                    tier1_status=excluded.tier1_status,
                    tier2_skp_status=excluded.tier2_skp_status,
                    tier2_max_status=excluded.tier2_max_status,
                    extracted_summary=excluded.extracted_summary,
                    updated_at=excluded.updated_at
                """,
                (
                    case["project_name"],
                    case["folder_path"],
                    json.dumps(case.get("cad_files", []), ensure_ascii=False),
                    json.dumps(case.get("skp_files", []), ensure_ascii=False),
                    json.dumps(case.get("max_files", []), ensure_ascii=False),
                    json.dumps(case.get("render_images", []), ensure_ascii=False),
                    case.get("tier1_status", "pending"),
                    case.get("tier2_skp_status", "pending"),
                    case.get("tier2_max_status", "pending"),
                    json.dumps(case.get("extracted_summary", {}), ensure_ascii=False),
                    now,
                ),
            )

    def list_portfolio_cases(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM portfolio_cases ORDER BY id DESC").fetchall()]
        for r in rows:
            for col in ("cad_files", "skp_files", "max_files", "render_images", "extracted_summary"):
                try:
                    r[col] = json.loads(r[col]) if isinstance(r[col], str) else r[col]
                except json.JSONDecodeError:
                    pass
        return rows

    def search_similar_cases(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        cases = self.list_portfolio_cases()
        q_vec = _tokenize(query)
        scored = []
        for c in cases:
            blob = f"{c['project_name']} {json.dumps(c.get('extracted_summary', {}), ensure_ascii=False)}"
            c["score"] = round(_cosine_similarity(q_vec, _tokenize(blob)), 4)
            scored.append(c)
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    # ------------------------------------------------------ Pending Approvals
    def save_approval(self, approval_id: str, approval_type: str, payload: dict[str, Any]) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO pending_approvals (approval_id, approval_type, payload_json, status, created_at)
                VALUES (?, ?, ?, 'pending', ?)
                """,
                (approval_id, approval_type, json.dumps(payload, ensure_ascii=False), now),
            )

    def get_approval(self, approval_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["payload"] = json.loads(d["payload_json"])
        return d

    def update_approval_status(self, approval_id: str, status: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE pending_approvals SET status = ? WHERE approval_id = ?",
                (status, approval_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------ Study Queue
    def enqueue_study_topic(self, topic: str, source_urls: Optional[list[str]] = None) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO study_queue (topic, source_urls, status, updated_at) VALUES (?, ?, 'queued', ?)",
                (topic, json.dumps(source_urls or [], ensure_ascii=False), now),
            )
            return int(cur.lastrowid)

    def list_study_queue(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM study_queue ORDER BY id ASC").fetchall()]
        for r in rows:
            for col in ("source_urls", "open_decisions_json"):
                try:
                    r[col] = json.loads(r[col]) if isinstance(r[col], str) else r[col]
                except json.JSONDecodeError:
                    pass
        return rows

    def update_study_item(
        self,
        study_id: int,
        status: Optional[str] = None,
        current_round: Optional[int] = None,
        last_score: Optional[int] = None,
        pdf_path: Optional[str] = None,
        open_decisions: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        now = datetime.now().isoformat()
        fields: list[str] = ["updated_at = ?"]
        params: list[Any] = [now]
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if current_round is not None:
            fields.append("current_round = ?")
            params.append(current_round)
        if last_score is not None:
            fields.append("last_score = ?")
            params.append(last_score)
        if pdf_path is not None:
            fields.append("pdf_path = ?")
            params.append(pdf_path)
        if open_decisions is not None:
            fields.append("open_decisions_json = ?")
            params.append(json.dumps(open_decisions, ensure_ascii=False))
        params.append(study_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE study_queue SET {', '.join(fields)} WHERE id = ?", params)

    # --------------------------------------------------------- Open Decisions
    def add_open_decision(
        self,
        item_key: str,
        description: str,
        options_text: str = "",
        study_id: Optional[int] = None,
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO open_decisions (study_id, item_key, description, options_text, status, updated_at) "
                "VALUES (?, ?, ?, ?, 'open', ?)",
                (study_id, item_key, description, options_text, now),
            )
            return int(cur.lastrowid)

    def list_open_decisions(self, status: str = "open") -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM open_decisions WHERE status = ? ORDER BY id DESC", (status,)
                ).fetchall()
            ]

    def lock_open_decision(self, decision_id: int, locked_value: str) -> bool:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE open_decisions SET status = 'locked', locked_value = ?, updated_at = ? WHERE id = ?",
                (locked_value, now, decision_id),
            )
            return cur.rowcount > 0

    # ----------------------------------------------------------- Chat History
    def add_chat_message(self, chat_id: str, role: str, content: str) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO chat_history (chat_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (str(chat_id), role, content[:4000], now),
            )
            return int(cur.lastrowid)

    def get_recent_chat(self, chat_id: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content, created_at FROM chat_history WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
                (str(chat_id), limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    # --------------------------------------------------------- Knowledge Base
    def add_knowledge(
        self,
        topic: str,
        content: str,
        source_type: str = "study_100",
        pdf_path: Optional[str] = None,
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO knowledge_base (topic, source_type, content, pdf_path, created_at) VALUES (?, ?, ?, ?, ?)",
                (topic, source_type, content, pdf_path, now),
            )
            return int(cur.lastrowid)

    def search_knowledge(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        q_vec = _tokenize(query)
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM knowledge_base ORDER BY id DESC").fetchall()]
        if not query.strip():
            return rows[:limit]
        scored = []
        for r in rows:
            score = _cosine_similarity(q_vec, _tokenize(f"{r['topic']} {r['content']}"))
            if score > 0:
                r["score"] = round(score, 4)
                scored.append(r)
        scored.sort(key=lambda x: (x["score"], x["id"]), reverse=True)
        return scored[:limit]
