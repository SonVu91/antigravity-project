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

                CREATE TABLE IF NOT EXISTS skp_catalog (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL UNIQUE,
                    file_name TEXT NOT NULL,
                    project_name TEXT NOT NULL DEFAULT '',
                    source_group TEXT NOT NULL DEFAULT 'portfolio',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    mtime REAL NOT NULL DEFAULT 0,
                    learned INTEGER NOT NULL DEFAULT 0,
                    learned_kb_id INTEGER,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS zalo_archived_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_path TEXT NOT NULL,
                    archived_path TEXT NOT NULL UNIQUE,
                    file_name TEXT NOT NULL,
                    extension TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'other',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL DEFAULT '',
                    received_at TEXT NOT NULL,
                    notified INTEGER NOT NULL DEFAULT 0,
                    learned_kb_id INTEGER
                );

                CREATE TABLE IF NOT EXISTS procedural_playbooks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL DEFAULT 'general',
                    title TEXT NOT NULL,
                    trigger_keywords TEXT DEFAULT '[]',
                    checklist_json TEXT DEFAULT '[]',
                    default_params_json TEXT DEFAULT '{}',
                    open_decisions_json TEXT DEFAULT '[]',
                    source_study_id INTEGER,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    summary TEXT DEFAULT '',
                    pdf_path TEXT NOT NULL UNIQUE,
                    md_path TEXT DEFAULT '',
                    study_id INTEGER,
                    playbook_id INTEGER,
                    status TEXT NOT NULL DEFAULT 'pending_review',
                    boss_note TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS golden_templates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    template_id TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL DEFAULT 'kitchen_cabinet',
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending_boss_approval',
                    spec_json TEXT NOT NULL DEFAULT '{}',
                    lessons_json TEXT NOT NULL DEFAULT '{}',
                    reference_image_path TEXT DEFAULT '',
                    mau1_png_path TEXT DEFAULT '',
                    mau1_pdf_path TEXT DEFAULT '',
                    mau2_png_path TEXT DEFAULT '',
                    training_log_json TEXT NOT NULL DEFAULT '[]',
                    lan_score INTEGER NOT NULL DEFAULT 0,
                    rounds_used INTEGER NOT NULL DEFAULT 1,
                    boss_note TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    locked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS design_sessions (
                    session_id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL DEFAULT 'default',
                    category TEXT NOT NULL DEFAULT 'kitchen_cabinet',
                    template_id TEXT DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'discussing',
                    version INTEGER NOT NULL DEFAULT 1,
                    spec_json TEXT NOT NULL DEFAULT '{}',
                    history_json TEXT NOT NULL DEFAULT '[]',
                    mau2_png_path TEXT DEFAULT '',
                    mau1_png_path TEXT DEFAULT '',
                    mau1_pdf_path TEXT DEFAULT '',
                    approval_id TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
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

    # ------------------------------------------------------------ SKP Catalog
    def upsert_skp_catalog(
        self,
        file_path: str,
        file_name: str,
        project_name: str = "",
        source_group: str = "portfolio",
        size_bytes: int = 0,
        mtime: float = 0.0,
    ) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO skp_catalog (
                    file_path, file_name, project_name, source_group, size_bytes, mtime, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    file_name=excluded.file_name,
                    project_name=excluded.project_name,
                    source_group=excluded.source_group,
                    size_bytes=excluded.size_bytes,
                    mtime=excluded.mtime,
                    updated_at=excluded.updated_at
                """,
                (file_path, file_name, project_name, source_group, int(size_bytes), float(mtime), now),
            )

    def list_skp_catalog(
        self,
        only_unlearned: bool = False,
        source_group: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM skp_catalog WHERE 1=1"
        params: list[Any] = []
        if only_unlearned:
            sql += " AND learned = 0"
        if source_group:
            sql += " AND source_group = ?"
            params.append(source_group)
        sql += " ORDER BY project_name ASC, file_name ASC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def search_skp_catalog(self, query: str, only_unlearned: bool = False, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.list_skp_catalog(only_unlearned=only_unlearned, limit=500)
        if not query.strip():
            return rows[:limit]
        q_low = query.lower().strip()
        q_vec = _tokenize(query)
        scored = []
        for r in rows:
            blob = f"{r['project_name']} {r['file_name']} {r['file_path']} {r['source_group']}"
            sim = _cosine_similarity(q_vec, _tokenize(blob))
            substr_bonus = 0.5 if q_low in blob.lower() else 0.0
            score = round(sim + substr_bonus, 4)
            if score > 0:
                r["score"] = score
                scored.append(r)
        scored.sort(key=lambda x: (x["score"], -x["size_bytes"]), reverse=True)
        return scored[:limit]

    def mark_skp_learned(self, file_path: str, kb_id: int) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE skp_catalog SET learned = 1, learned_kb_id = ?, updated_at = ? WHERE file_path = ?",
                (kb_id, now, file_path),
            )

    def get_skp_catalog_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM skp_catalog").fetchone()[0]
            learned = conn.execute("SELECT COUNT(*) FROM skp_catalog WHERE learned = 1").fetchone()[0]
            by_group = {
                r[0]: r[1]
                for r in conn.execute(
                    "SELECT source_group, COUNT(*) FROM skp_catalog GROUP BY source_group"
                ).fetchall()
            }
        return {"total": total, "learned": learned, "unlearned": total - learned, "by_group": by_group}

    # ---------------------------------------------------- Zalo Archived Files
    def add_zalo_archived_file(
        self,
        original_path: str,
        archived_path: str,
        file_name: str,
        extension: str,
        category: str,
        size_bytes: int,
        sha256: str,
        notified: bool = False,
        learned_kb_id: Optional[int] = None,
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO zalo_archived_files (
                    original_path, archived_path, file_name, extension, category,
                    size_bytes, sha256, received_at, notified, learned_kb_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    original_path,
                    archived_path,
                    file_name,
                    extension.lower(),
                    category,
                    int(size_bytes),
                    sha256,
                    now,
                    1 if notified else 0,
                    learned_kb_id,
                ),
            )
            return int(cur.lastrowid or 0)

    def has_zalo_original_path(self, original_path: str, size_bytes: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM zalo_archived_files WHERE original_path = ? AND size_bytes = ? LIMIT 1",
                (original_path, int(size_bytes)),
            ).fetchone()
            return row is not None

    def get_zalo_file_by_hash(self, sha256: str) -> Optional[dict[str, Any]]:
        if not sha256:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM zalo_archived_files WHERE sha256 = ? LIMIT 1", (sha256,)
            ).fetchone()
            return dict(row) if row else None

    def list_zalo_archived_files(
        self,
        category: Optional[str] = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM zalo_archived_files WHERE 1=1"
        params: list[Any] = []
        if category:
            sql += " AND category = ?"
            params.append(category.lower())
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def get_zalo_archive_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM zalo_archived_files").fetchone()[0]
            by_cat = {
                r[0]: r[1]
                for r in conn.execute(
                    "SELECT category, COUNT(*) FROM zalo_archived_files GROUP BY category"
                ).fetchall()
            }
        return {"total": total, "by_category": by_cat}

    # -------------------------------------------------- Procedural Playbooks
    def _decode_playbook_row(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["trigger_keywords"] = json.loads(d.pop("trigger_keywords", "[]") or "[]")
        d["checklist"] = json.loads(d.pop("checklist_json", "[]") or "[]")
        d["default_params"] = json.loads(d.pop("default_params_json", "{}") or "{}")
        d["open_decisions"] = json.loads(d.pop("open_decisions_json", "[]") or "[]")
        d["active"] = bool(d.get("active", 1))
        return d

    def upsert_playbook(
        self,
        slug: str,
        title: str,
        category: str = "general",
        trigger_keywords: Optional[list[str]] = None,
        checklist: Optional[list[str]] = None,
        default_params: Optional[dict[str, Any]] = None,
        open_decisions: Optional[list[str]] = None,
        source_study_id: Optional[int] = None,
    ) -> int:
        now = datetime.now().isoformat()
        kw_json = json.dumps(trigger_keywords or [], ensure_ascii=False)
        chk_json = json.dumps(checklist or [], ensure_ascii=False)
        prm_json = json.dumps(default_params or {}, ensure_ascii=False)
        od_json = json.dumps(open_decisions or [], ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO procedural_playbooks (
                    slug, category, title, trigger_keywords, checklist_json,
                    default_params_json, open_decisions_json, source_study_id,
                    usage_count, active, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    category = excluded.category,
                    title = excluded.title,
                    trigger_keywords = excluded.trigger_keywords,
                    checklist_json = excluded.checklist_json,
                    default_params_json = excluded.default_params_json,
                    open_decisions_json = excluded.open_decisions_json,
                    source_study_id = COALESCE(excluded.source_study_id, procedural_playbooks.source_study_id),
                    updated_at = excluded.updated_at
                """,
                (slug, category, title, kw_json, chk_json, prm_json, od_json, source_study_id, now),
            )
            row = conn.execute(
                "SELECT id FROM procedural_playbooks WHERE slug = ?", (slug,)
            ).fetchone()
            return int(row["id"]) if row else 0

    def list_playbooks(self, active_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM procedural_playbooks"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY usage_count DESC, id DESC"
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
            return [self._decode_playbook_row(r) for r in rows]

    def search_playbooks(
        self,
        query: str,
        category: Optional[str] = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        candidates = self.list_playbooks(active_only=True)
        if not candidates:
            return []
        q_vec = _tokenize(query)
        scored: list[tuple[float, dict[str, Any]]] = []
        for pb in candidates:
            if category and pb["category"] != category and pb["category"] != "general":
                # Keep non-matching category only if text similarity is strong
                cat_bonus = 0.0
            elif category and pb["category"] == category:
                cat_bonus = 0.35
            else:
                cat_bonus = 0.0
            blob = " ".join(
                [
                    pb["title"],
                    pb["category"],
                    " ".join(pb.get("trigger_keywords", [])),
                    " ".join(pb.get("checklist", [])),
                ]
            )
            sim = _cosine_similarity(q_vec, _tokenize(blob)) + cat_bonus
            if sim > 0.05:
                item = dict(pb)
                item["score"] = round(sim, 4)
                scored.append((sim, item))
        scored.sort(key=lambda x: (x[0], x[1].get("usage_count", 0)), reverse=True)
        return [item for _, item in scored[:limit]]

    def increment_playbook_usage(self, playbook_id: int) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE procedural_playbooks SET usage_count = usage_count + 1, updated_at = ? WHERE id = ?",
                (now, playbook_id),
            )

    def set_playbook_active(self, playbook_id: int, active: bool) -> bool:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE procedural_playbooks SET active = ?, updated_at = ? WHERE id = ?",
                (1 if active else 0, now, playbook_id),
            )
            return cur.rowcount > 0

    # ---------------------------------------------------- Reports & Approvals
    def upsert_report(
        self,
        title: str,
        pdf_path: str,
        category: str = "general",
        summary: str = "",
        md_path: str = "",
        study_id: Optional[int] = None,
        playbook_id: Optional[int] = None,
        status: str = "pending_review",
    ) -> int:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reports (
                    title, category, summary, pdf_path, md_path,
                    study_id, playbook_id, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pdf_path) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    summary = CASE WHEN excluded.summary != '' THEN excluded.summary ELSE reports.summary END,
                    md_path = CASE WHEN excluded.md_path != '' THEN excluded.md_path ELSE reports.md_path END,
                    study_id = COALESCE(excluded.study_id, reports.study_id),
                    playbook_id = COALESCE(excluded.playbook_id, reports.playbook_id)
                """,
                (title, category, summary, str(pdf_path), str(md_path), study_id, playbook_id, status, now),
            )
            row = conn.execute("SELECT id FROM reports WHERE pdf_path = ?", (str(pdf_path),)).fetchone()
            return int(row["id"]) if row else 0

    def list_reports(self, status: Optional[str] = None, limit: int = 20) -> list[dict[str, Any]]:
        sql = "SELECT * FROM reports"
        params: list[Any] = []
        if status:
            sql += " WHERE status = ?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def get_report(self, report_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM reports WHERE id = ?", (int(report_id),)).fetchone()
            return dict(row) if row else None

    def update_report_status(self, report_id: int, status: str, boss_note: str = "") -> bool:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE reports SET status = ?, boss_note = ?, reviewed_at = ? WHERE id = ?",
                (status, boss_note, now, int(report_id)),
            )
            return cur.rowcount > 0

    @staticmethod
    def _derive_report_title(pdf: Path, md_path: Path) -> str:
        """Readable report title: prefer the companion .md H1 (proper Vietnamese), else a cleaned file stem.

        Previously `stem.replace('_',' ').title()` produced junk such as 'Ok C C Em H C Ti P I Nh H C'.
        """
        try:
            if md_path.exists():
                for line in md_path.read_text(encoding="utf-8", errors="replace").splitlines()[:5]:
                    m = re.match(r"^#\s+(.+?)\s*$", line)
                    if m:
                        return m.group(1)[:200]
        except OSError:
            pass
        stem = re.sub(r"^\d{1,2}_", "", pdf.stem)           # drop '01_' ordering prefix
        stem = re.sub(r"^\d{8}_\d{4}_", "", stem)            # drop '20261215_2000_' timestamp prefix
        stem = re.sub(r"_(100|\d{2})$", "", stem)            # drop trailing score suffix
        words = stem.replace("_", " ").strip()
        return (words[:1].upper() + words[1:]) if words else pdf.stem

    def sync_existing_pdf_reports(self, docs_dir: Optional[Path] = None) -> int:
        """Import any existing PDFs in standards_docs/ not yet tracked in `reports`."""
        target = docs_dir or get_standards_docs_dir()
        if not target.exists():
            return 0
        # Map known PDFs from knowledge_base for nicer titles
        kb_titles: dict[str, str] = {}
        with self._connect() as conn:
            for r in conn.execute("SELECT topic, pdf_path FROM knowledge_base WHERE pdf_path IS NOT NULL").fetchall():
                if r["pdf_path"]:
                    kb_titles[str(r["pdf_path"])] = str(r["topic"])

        imported = 0
        pdfs = sorted(target.glob("*.pdf"), key=lambda p: p.stat().st_mtime)
        for pdf in pdfs:
            full = str(pdf)
            with self._connect() as conn:
                exists = conn.execute("SELECT id FROM reports WHERE pdf_path = ?", (full,)).fetchone()
            if exists:
                continue
            md_candidate = pdf.with_suffix(".md")
            title = kb_titles.get(full) or self._derive_report_title(pdf, md_candidate)
            self.upsert_report(
                title=title,
                pdf_path=full,
                md_path=str(md_candidate) if md_candidate.exists() else "",
                summary="Báo cáo chuẩn sản xuất 100/100 đã lưu trong Google Drive / standards_docs.",
                status="pending_review",
            )
            imported += 1
        return imported

    # --------------------------------------- Golden Templates (Category Registry)
    def upsert_golden_template(
        self,
        template_id: str,
        category: str,
        title: str,
        spec: dict[str, Any],
        lessons: dict[str, Any],
        status: str = "pending_boss_approval",
        reference_image_path: str = "",
        mau1_png_path: str = "",
        mau1_pdf_path: str = "",
        mau2_png_path: str = "",
        training_log: Optional[list[dict[str, Any]]] = None,
        lan_score: int = 0,
        rounds_used: int = 1,
        boss_note: str = "",
    ) -> dict[str, Any]:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO golden_templates (
                    template_id, category, title, status, spec_json, lessons_json,
                    reference_image_path, mau1_png_path, mau1_pdf_path, mau2_png_path,
                    training_log_json, lan_score, rounds_used, boss_note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(template_id) DO UPDATE SET
                    category = excluded.category,
                    title = excluded.title,
                    status = excluded.status,
                    spec_json = excluded.spec_json,
                    lessons_json = excluded.lessons_json,
                    reference_image_path = excluded.reference_image_path,
                    mau1_png_path = excluded.mau1_png_path,
                    mau1_pdf_path = excluded.mau1_pdf_path,
                    mau2_png_path = excluded.mau2_png_path,
                    training_log_json = excluded.training_log_json,
                    lan_score = excluded.lan_score,
                    rounds_used = excluded.rounds_used,
                    boss_note = CASE WHEN excluded.boss_note != '' THEN excluded.boss_note ELSE golden_templates.boss_note END,
                    updated_at = excluded.updated_at
                """,
                (
                    template_id,
                    category,
                    title,
                    status,
                    json.dumps(spec, ensure_ascii=False),
                    json.dumps(lessons, ensure_ascii=False),
                    str(reference_image_path or ""),
                    str(mau1_png_path or ""),
                    str(mau1_pdf_path or ""),
                    str(mau2_png_path or ""),
                    json.dumps(training_log or [], ensure_ascii=False),
                    int(lan_score),
                    int(rounds_used),
                    boss_note,
                    now,
                    now,
                ),
            )
        return self.get_golden_template(template_id) or {"template_id": template_id}

    @staticmethod
    def _decode_golden_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for jcol, out_key in (
            ("spec_json", "spec"),
            ("lessons_json", "lessons"),
            ("training_log_json", "training_log"),
        ):
            try:
                d[out_key] = json.loads(d.pop(jcol) or ("[]" if out_key == "training_log" else "{}"))
            except Exception:
                d[out_key] = [] if out_key == "training_log" else {}
        return d

    def get_golden_template(self, template_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM golden_templates WHERE template_id = ?", (template_id,)
            ).fetchone()
            return self._decode_golden_row(row) if row else None

    def get_locked_golden_template(self, category: str = "kitchen_cabinet") -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM golden_templates
                WHERE category = ? AND status = 'locked'
                ORDER BY locked_at DESC, id DESC LIMIT 1
                """,
                (category,),
            ).fetchone()
            return self._decode_golden_row(row) if row else None

    def list_golden_templates(
        self,
        category: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM golden_templates WHERE 1=1"
        params: list[Any] = []
        if category:
            sql += " AND category = ?"
            params.append(category)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            return [self._decode_golden_row(r) for r in conn.execute(sql, params).fetchall()]

    def lock_golden_template(self, template_id: str, boss_note: str = "") -> Optional[dict[str, Any]]:
        """Lock a Golden Template as the active standard for its category (archiving previous locked ones)."""
        tpl = self.get_golden_template(template_id)
        if not tpl:
            return None
        now = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE golden_templates SET status = 'archived', updated_at = ? WHERE category = ? AND status = 'locked' AND template_id != ?",
                (now, tpl["category"], template_id),
            )
            conn.execute(
                "UPDATE golden_templates SET status = 'locked', boss_note = ?, locked_at = ?, updated_at = ? WHERE template_id = ?",
                (boss_note, now, now, template_id),
            )
        return self.get_golden_template(template_id)

    def update_golden_template_status(self, template_id: str, status: str, boss_note: str = "") -> bool:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE golden_templates SET status = ?, boss_note = ?, updated_at = ? WHERE template_id = ?",
                (status, boss_note, now, template_id),
            )
            return cur.rowcount > 0

    # --------------------------------------- Stateful Design Sessions (v1->v2->v3)
    @staticmethod
    def _decode_session_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["spec"] = json.loads(d.pop("spec_json") or "{}")
        except Exception:
            d["spec"] = {}
        try:
            d["history"] = json.loads(d.pop("history_json") or "[]")
        except Exception:
            d["history"] = []
        return d

    def create_design_session(
        self,
        session_id: str,
        chat_id: str,
        category: str,
        title: str,
        spec: dict[str, Any],
        template_id: str = "",
        mau2_png_path: str = "",
        initial_instruction: str = "",
    ) -> dict[str, Any]:
        now = datetime.now().isoformat()
        history = [
            {
                "version": 1,
                "instruction": initial_instruction or title,
                "mau2_png_path": str(mau2_png_path or ""),
                "timestamp": now,
            }
        ]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO design_sessions (
                    session_id, chat_id, category, template_id, title, status, version,
                    spec_json, history_json, mau2_png_path, mau1_png_path, mau1_pdf_path,
                    approval_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'discussing', 1, ?, ?, ?, '', '', '', ?, ?)
                """,
                (
                    session_id,
                    str(chat_id or "default"),
                    category,
                    template_id,
                    title,
                    json.dumps(spec, ensure_ascii=False),
                    json.dumps(history, ensure_ascii=False),
                    str(mau2_png_path or ""),
                    now,
                    now,
                ),
            )
        return self.get_design_session(session_id) or {"session_id": session_id}

    def get_design_session(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM design_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return self._decode_session_row(row) if row else None

    def get_active_design_session(self, chat_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            if chat_id is not None:
                row = conn.execute(
                    """
                    SELECT * FROM design_sessions
                    WHERE chat_id = ? AND status = 'discussing'
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (str(chat_id),),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM design_sessions
                    WHERE status = 'discussing'
                    ORDER BY updated_at DESC LIMIT 1
                    """
                ).fetchone()
            return self._decode_session_row(row) if row else None

    def update_design_session(
        self,
        session_id: str,
        spec: Optional[dict[str, Any]] = None,
        status: Optional[str] = None,
        version: Optional[int] = None,
        mau2_png_path: Optional[str] = None,
        mau1_png_path: Optional[str] = None,
        mau1_pdf_path: Optional[str] = None,
        approval_id: Optional[str] = None,
        append_history: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        cur = self.get_design_session(session_id)
        if not cur:
            return None
        now = datetime.now().isoformat()
        new_spec = spec if spec is not None else cur["spec"]
        new_status = status if status is not None else cur["status"]
        new_ver = version if version is not None else cur["version"]
        new_m2 = str(mau2_png_path) if mau2_png_path is not None else cur["mau2_png_path"]
        new_m1_png = str(mau1_png_path) if mau1_png_path is not None else cur["mau1_png_path"]
        new_m1_pdf = str(mau1_pdf_path) if mau1_pdf_path is not None else cur["mau1_pdf_path"]
        new_aid = approval_id if approval_id is not None else cur["approval_id"]
        hist = list(cur.get("history", []))
        if append_history:
            hist.append(append_history)

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE design_sessions SET
                    status = ?, version = ?, spec_json = ?, history_json = ?,
                    mau2_png_path = ?, mau1_png_path = ?, mau1_pdf_path = ?,
                    approval_id = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (
                    new_status,
                    int(new_ver),
                    json.dumps(new_spec, ensure_ascii=False),
                    json.dumps(hist, ensure_ascii=False),
                    new_m2,
                    new_m1_png,
                    new_m1_pdf,
                    new_aid,
                    now,
                    session_id,
                ),
            )
        return self.get_design_session(session_id)

    def list_design_sessions(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM design_sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._decode_session_row(r) for r in rows]
