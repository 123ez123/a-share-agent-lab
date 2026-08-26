"""训练样本与运行状态持久化仓库。

负责 episodes / decisions / agent_reviews / training_events 等核心训练数据的落库。
所有训练轮数、决策历史、复盘记录均以本仓库为唯一事实来源。
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from ashare_agent.schemas.models import ActionType, DataSource


TRAINING_DB = "data/training.db"


class TrainingRepository:
    """SQLite 持久化仓库，用于训练样本、决策与复盘。"""

    def __init__(self, db_path: str = TRAINING_DB):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                CREATE TABLE IF NOT EXISTS episodes (
                    episode_id TEXT PRIMARY KEY,
                    random_seed INTEGER,
                    masked_symbol TEXT,
                    real_symbol TEXT,
                    real_symbol_name TEXT,
                    start_time TEXT,
                    end_time TEXT,
                    dataset_split TEXT,
                    data_version TEXT,
                    strategy_version TEXT,
                    initial_cash REAL,
                    final_equity REAL,
                    max_drawdown REAL,
                    status TEXT,
                    created_at TEXT,
                    finished_at TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS decisions (
                    decision_id TEXT PRIMARY KEY,
                    episode_id TEXT,
                    bar_time TEXT,
                    actor TEXT,
                    action TEXT,
                    position_pct REAL,
                    order_type TEXT,
                    limit_price REAL,
                    confidence INTEGER,
                    reasons TEXT,
                    rule_ids TEXT,
                    strategy_version TEXT,
                    model_name TEXT,
                    prompt_version TEXT,
                    input_hash TEXT,
                    risk_passed INTEGER,
                    risk_reason TEXT,
                    details TEXT,
                    created_at TEXT
                )
            """)
            # 迁移：旧表补 details 列（用户价格行为决策详情）
            cols = [r[1] for r in c.execute("PRAGMA table_info(decisions)").fetchall()]
            if "details" not in cols:
                c.execute("ALTER TABLE decisions ADD COLUMN details TEXT")
            c.execute("""
                CREATE TABLE IF NOT EXISTS agent_reviews (
                    review_id TEXT PRIMARY KEY,
                    episode_id TEXT,
                    summary TEXT,
                    good_decisions TEXT,
                    bad_decisions TEXT,
                    missed_opportunities TEXT,
                    rule_violations TEXT,
                    error_categories TEXT,
                    candidate_changes TEXT,
                    confidence REAL,
                    created_at TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS training_events (
                    event_id TEXT PRIMARY KEY,
                    sequence INTEGER,
                    timestamp TEXT,
                    episode_id TEXT,
                    agent TEXT,
                    state TEXT,
                    message TEXT,
                    rule_ids TEXT,
                    strategy_version TEXT,
                    severity TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS model_calls (
                    call_id TEXT PRIMARY KEY,
                    provider TEXT,
                    model TEXT,
                    episode_id TEXT,
                    token_count INTEGER,
                    duration_ms INTEGER,
                    cost_estimate REAL,
                    status TEXT,
                    created_at TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS drawings (
                    drawing_id TEXT PRIMARY KEY,
                    episode_id TEXT,
                    symbol TEXT,
                    visible_bar_time TEXT,
                    drawing_type TEXT,
                    price_lower REAL,
                    price_upper REAL,
                    created_at TEXT
                )
            """)
            conn.commit()

    # ------------------------------------------------------------------
    # Episodes
    # ------------------------------------------------------------------
    def create_episode(self, episode: Dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO episodes
                (episode_id, random_seed, masked_symbol, real_symbol, real_symbol_name,
                 start_time, end_time, dataset_split, data_version, strategy_version,
                 initial_cash, final_equity, max_drawdown, status, created_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                episode["episode_id"], episode.get("random_seed"),
                episode.get("masked_symbol"), episode.get("real_symbol"),
                episode.get("real_symbol_name"), episode.get("start_time"), episode.get("end_time"),
                episode.get("dataset_split"), episode.get("data_version"),
                episode.get("strategy_version"), episode.get("initial_cash"),
                episode.get("final_equity"), episode.get("max_drawdown"),
                episode.get("status", "ACTIVE"), episode.get("created_at"), episode.get("finished_at"),
            ))
            conn.commit()

    def finish_episode(self, episode_id: str, final_equity: float, max_drawdown: float, end_time: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                UPDATE episodes SET final_equity=?, max_drawdown=?, status='FINISHED', finished_at=?
                WHERE episode_id=?
            """, (final_equity, max_drawdown, end_time, episode_id))
            conn.commit()

    def get_episode(self, episode_id: str) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM episodes WHERE episode_id=?", (episode_id,))
            row = c.fetchone()
            return dict(row) if row else None

    def list_episodes(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM episodes ORDER BY created_at DESC")
            return [dict(r) for r in c.fetchall()]

    def count_episodes(self) -> int:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM episodes")
            return c.fetchone()[0]

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------
    def save_decision(self, decision: Dict[str, Any]) -> None:
        decision.setdefault("decision_id", f"dec_{uuid.uuid4().hex[:10]}")
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR IGNORE INTO decisions
                (decision_id, episode_id, bar_time, actor, action, position_pct, order_type,
                 limit_price, confidence, reasons, rule_ids, strategy_version, model_name,
                 prompt_version, input_hash, risk_passed, risk_reason, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                decision["decision_id"], decision.get("episode_id"), decision.get("bar_time"),
                decision.get("actor"), decision.get("action"), decision.get("position_pct"),
                decision.get("order_type"), decision.get("limit_price"), decision.get("confidence"),
                json.dumps(decision.get("reasons", []), ensure_ascii=False),
                json.dumps(decision.get("rule_ids", []), ensure_ascii=False),
                decision.get("strategy_version"), decision.get("model_name"),
                decision.get("prompt_version"), decision.get("input_hash"),
                decision.get("risk_passed"), decision.get("risk_reason"),
                json.dumps(decision.get("details", {}), ensure_ascii=False),
                decision.get("created_at", datetime.now().isoformat()),
            ))
            conn.commit()

    def list_decisions(self, episode_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            if episode_id:
                c.execute("SELECT * FROM decisions WHERE episode_id=? ORDER BY created_at ASC", (episode_id,))
            else:
                c.execute("SELECT * FROM decisions ORDER BY created_at DESC")
            rows = [dict(r) for r in c.fetchall()]
        for r in rows:
            r["reasons"] = json.loads(r["reasons"] or "[]")
            r["rule_ids"] = json.loads(r["rule_ids"] or "[]")
            try:
                r["details"] = json.loads(r.get("details") or "{}")
            except (json.JSONDecodeError, TypeError):
                r["details"] = {}
        return rows

    # ------------------------------------------------------------------
    # Agent Reviews
    # ------------------------------------------------------------------
    def save_review(self, review: Dict[str, Any]) -> None:
        review.setdefault("review_id", f"rev_{uuid.uuid4().hex[:10]}")
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO agent_reviews
                (review_id, episode_id, summary, good_decisions, bad_decisions,
                 missed_opportunities, rule_violations, error_categories, candidate_changes,
                 confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                review["review_id"], review.get("episode_id"), review.get("summary"),
                json.dumps(review.get("good_decisions", []), ensure_ascii=False),
                json.dumps(review.get("bad_decisions", []), ensure_ascii=False),
                json.dumps(review.get("missed_opportunities", []), ensure_ascii=False),
                json.dumps(review.get("rule_violations", []), ensure_ascii=False),
                json.dumps(review.get("error_categories", []), ensure_ascii=False),
                json.dumps(review.get("candidate_changes", []), ensure_ascii=False),
                review.get("confidence", 0.0),
                review.get("created_at", datetime.now().isoformat()),
            ))
            conn.commit()

    def list_reviews(self, episode_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            if episode_id:
                c.execute("SELECT * FROM agent_reviews WHERE episode_id=? ORDER BY created_at DESC", (episode_id,))
            else:
                c.execute("SELECT * FROM agent_reviews ORDER BY created_at DESC")
            rows = [dict(r) for r in c.fetchall()]
        list_fields = ["good_decisions", "bad_decisions", "missed_opportunities", "rule_violations", "error_categories", "candidate_changes"]
        for r in rows:
            for f in list_fields:
                r[f] = json.loads(r[f] or "[]")
        return rows

    # ------------------------------------------------------------------
    # Training Events (日志落库)
    # ------------------------------------------------------------------
    def save_event(self, event: Dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR IGNORE INTO training_events
                (event_id, sequence, timestamp, episode_id, agent, state, message, rule_ids, strategy_version, severity)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.get("event_id"), event.get("sequence"), event.get("timestamp"),
                event.get("episode_id"), event.get("agent"), event.get("state"),
                event.get("message"), json.dumps(event.get("rule_ids", []), ensure_ascii=False),
                event.get("strategy_version"), event.get("severity", "info"),
            ))
            conn.commit()

    def list_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM training_events ORDER BY sequence DESC LIMIT ?", (limit,))
            rows = [dict(r) for r in c.fetchall()]
        for r in rows:
            r["rule_ids"] = json.loads(r["rule_ids"] or "[]")
        return rows

    # ------------------------------------------------------------------
    # Model Calls
    # ------------------------------------------------------------------
    def save_model_call(self, call: Dict[str, Any]) -> None:
        call.setdefault("call_id", f"mc_{uuid.uuid4().hex[:10]}")
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO model_calls
                (call_id, provider, model, episode_id, token_count, duration_ms, cost_estimate, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                call["call_id"], call.get("provider"), call.get("model"), call.get("episode_id"),
                call.get("token_count"), call.get("duration_ms"), call.get("cost_estimate"),
                call.get("status", "OK"), call.get("created_at", datetime.now().isoformat()),
            ))
            conn.commit()

    def export_decisions_jsonl(self, path: str) -> int:
        """导出决策为 JSONL 供后续训练样本使用。"""
        rows = self.list_decisions()
        os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
        with open(path, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return len(rows)

    # ------------------------------------------------------------------
    # Drawings（用户画线）
    # ------------------------------------------------------------------
    def save_drawing(self, drawing: Dict[str, Any]) -> None:
        drawing.setdefault("drawing_id", f"drw_{uuid.uuid4().hex[:10]}")
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR REPLACE INTO drawings
                (drawing_id, episode_id, symbol, visible_bar_time, drawing_type, price_lower, price_upper, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                drawing["drawing_id"], drawing.get("episode_id"), drawing.get("symbol"),
                drawing.get("visible_bar_time"), drawing.get("drawing_type"),
                drawing.get("price_lower"), drawing.get("price_upper"),
                drawing.get("created_at", datetime.now().isoformat()),
            ))
            conn.commit()

    def list_drawings(self, episode_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            if episode_id:
                c.execute("SELECT * FROM drawings WHERE episode_id=? ORDER BY created_at ASC", (episode_id,))
            else:
                c.execute("SELECT * FROM drawings ORDER BY created_at ASC")
            return [dict(r) for r in c.fetchall()]

    def delete_drawing(self, drawing_id: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM drawings WHERE drawing_id=?", (drawing_id,))
            conn.commit()

    def clear_drawings(self, episode_id: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM drawings WHERE episode_id=?", (episode_id,))
            conn.commit()
