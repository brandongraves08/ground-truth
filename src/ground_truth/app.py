"""Ground Truth Flask application.

The app must start with no network, no model runtime, and no radio hardware.
No network calls are made at import or startup. The DB and schema are created on
first request; the app renders with an empty DB and with no model running.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from flask import Flask, abort, g, render_template, request

from ground_truth.config import load_config
from ground_truth.db import connect, init_schema
from ground_truth.llm.chat import answer as chat_answer
from ground_truth.llm.client import LocalModelClient
from ground_truth.rag.retrieve import retrieve
from ground_truth.readiness import run_readiness_checks


def _db_path(app: Flask) -> Path:
    return Path(app.config["GROUND_TRUTH_DB"])


def _ensure_db(app: Flask) -> None:
    """Create the DB file and schema if needed. Safe to call repeatedly."""
    path = _db_path(app)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        init_schema(conn)
    finally:
        conn.close()


def _get_db(app: Flask) -> sqlite3.Connection:
    """Return a per-request connection (stored on flask.g)."""
    if "db_conn" not in g:
        _ensure_db(app)
        conn = connect(_db_path(app))
        # Schema is ensured on first request; keep this cheap/idempotent so a
        # fresh DB file created mid-life is also usable.
        init_schema(conn)
        g.db_conn = conn
    return g.db_conn


def _close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db_conn", None)
    if conn is not None:
        conn.close()


def _counts(conn: sqlite3.Connection) -> dict[str, int]:
    docs = conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()
    chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()
    return {
        "documents": int(docs["n"]) if docs else 0,
        "chunks": int(chunks["n"]) if chunks else 0,
    }


def _make_model_client(app: Flask) -> LocalModelClient | None:
    """Build a LocalModelClient from config; return None if config is unusable."""
    base_url = (app.config.get("GROUND_TRUTH_MODEL_URL") or "").strip()
    model = (app.config.get("GROUND_TRUTH_MODEL_NAME") or "").strip()
    if not base_url or not model:
        return None
    try:
        return LocalModelClient(base_url=base_url, model=model, timeout=30.0)
    except Exception:
        # Misconfiguration should not crash the page; chat will report unavailable.
        return None


def _snippet(text: str, limit: int = 280) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3].rstrip() + "..."


def create_app(config: dict | None = None) -> Flask:
    """Create and configure the Ground Truth Flask app."""
    app = Flask(
        __name__,
        template_folder="../../templates",
        static_folder="../../static",
    )

    cfg = load_config(config)
    app.config.update(
        SECRET_KEY="ground-truth-local-dev",
        GROUND_TRUTH_SYNC_ENDPOINT="",
        GROUND_TRUTH_MODEL_HOST="127.0.0.1",
        GROUND_TRUTH_MODEL_PORT=11434,
        GROUND_TRUTH_DB=cfg.db_path,
        GROUND_TRUTH_MODEL_URL=cfg.model_url,
        GROUND_TRUTH_MODEL_NAME=cfg.model_name,
    )
    if config:
        # Allow explicit overrides (e.g. TESTING, DB path) to win.
        app.config.update(config)
        # Re-normalize model/db keys if overrides used the canonical names.
        if "GROUND_TRUTH_DB" in config or "db_path" in config:
            app.config["GROUND_TRUTH_DB"] = str(
                config.get("GROUND_TRUTH_DB") or config.get("db_path") or app.config["GROUND_TRUTH_DB"]
            )
        if "GROUND_TRUTH_MODEL_URL" in config or "model_url" in config:
            app.config["GROUND_TRUTH_MODEL_URL"] = str(
                config.get("GROUND_TRUTH_MODEL_URL") or config.get("model_url") or app.config["GROUND_TRUTH_MODEL_URL"]
            ).rstrip("/")
        if "GROUND_TRUTH_MODEL_NAME" in config or "model_name" in config:
            app.config["GROUND_TRUTH_MODEL_NAME"] = str(
                config.get("GROUND_TRUTH_MODEL_NAME") or config.get("model_name") or app.config["GROUND_TRUTH_MODEL_NAME"]
            )

    app.teardown_appcontext(_close_db)

    @app.get("/")
    def dashboard() -> str:
        checks = run_readiness_checks()
        conn = _get_db(app)
        stats = _counts(conn)
        return render_template("dashboard.html", checks=checks, stats=stats)

    @app.get("/health")
    def health() -> dict[str, str]:
        # Local liveness endpoint; does not probe external services.
        return {"status": "ok"}

    @app.get("/library")
    def library() -> str:
        conn = _get_db(app)
        rows = conn.execute(
            """
            SELECT id, title, path, added_at
            FROM documents
            ORDER BY added_at DESC, id DESC
            """
        ).fetchall()
        documents = [dict(row) for row in rows]
        return render_template("library.html", documents=documents)

    @app.get("/document/<int:document_id>")
    def document_detail(document_id: int) -> str:
        conn = _get_db(app)
        row = conn.execute(
            """
            SELECT id, title, path, sha256, source_url, license, added_at
            FROM documents
            WHERE id = ?
            """,
            (document_id,),
        ).fetchone()
        if row is None:
            abort(404)
        doc = dict(row)
        chunk_rows = conn.execute(
            """
            SELECT id, ordinal, page, section, text, start_offset, end_offset
            FROM chunks
            WHERE document_id = ?
            ORDER BY ordinal ASC, id ASC
            """,
            (document_id,),
        ).fetchall()
        chunks = [dict(r) for r in chunk_rows]
        return render_template("document.html", document=doc, chunks=chunks)

    @app.get("/search")
    def search_page() -> str:
        q = (request.args.get("q") or "").strip()
        conn = _get_db(app)
        results: list[dict[str, Any]] = []
        mode = "keyword"
        message = ""
        if q:
            # Use retrieve() with embedder=None for explicit mode reporting while
            # keeping retrieval local/keyword-only (no vector/model dependency).
            retrieval = retrieve(conn, q, k=10, embedder=None)
            mode = retrieval.mode
            message = retrieval.message
            for item in retrieval.items:
                results.append(
                    {
                        "document_id": item.document_id,
                        "title": item.title,
                        "path": item.path,
                        "page": item.page,
                        "section": item.section,
                        "chunk_id": item.chunk_id,
                        "score": item.score,
                        "snippet": _snippet(item.text),
                        "text": item.text,
                    }
                )
        return render_template(
            "search.html",
            query=q,
            results=results,
            mode=mode,
            message=message,
        )

    @app.get("/chat")
    def chat_get() -> str:
        return render_template(
            "chat.html",
            question="",
            answer=None,
            status=None,
            citations=[],
            mode=None,
            model_name=app.config.get("GROUND_TRUTH_MODEL_NAME", ""),
        )

    @app.post("/chat")
    def chat_post() -> str:
        question = (request.form.get("question") or "").strip()
        conn = _get_db(app)
        client = _make_model_client(app)
        if not question:
            result = {
                "text": "Enter a question to search the local library.",
                "citations": [],
                "status": "empty",
                "mode": "keyword",
            }
        else:
            ans = chat_answer(conn, question, client=client, k=8)
            result = {
                "text": ans.text,
                "citations": [c.to_dict() for c in ans.citations],
                "status": ans.status,
                "mode": ans.mode,
            }
        return render_template(
            "chat.html",
            question=question,
            answer=result["text"],
            status=result["status"],
            citations=result["citations"],
            mode=result["mode"],
            model_name=app.config.get("GROUND_TRUTH_MODEL_NAME", ""),
        )

    @app.errorhandler(404)
    def not_found(_err: Any) -> tuple[str, int]:
        return render_template("error.html", message="Not found."), 404

    return app


# Convenience for `flask --app ground_truth.app:app run`
app = create_app()
