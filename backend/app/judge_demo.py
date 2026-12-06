"""Launch a fresh, offline Project Atlas demo on a temporary SQLite database."""

import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.enums import SourceType


ATLAS_REFERENCE_DATE = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
ATLAS_REPLAY_START = datetime(2026, 11, 24, tzinfo=timezone.utc)
ATLAS_EVENTS = (
    ("Project Atlas used Bottle from 2024 to 2025.", SourceType.OFFICIAL_DOC, "legacy_archive"),
    ("Project Atlas uses Flask with PostgreSQL. It is deployed on Render.", SourceType.ARCHITECTURE_DECISION, "adr_001"),
    ("On November 28, 2026, Project Atlas migrated from Flask to FastAPI.", SourceType.COMMIT, "commit_20261128"),
    ("The Atlas admin service uses Django.", SourceType.USER_STATEMENT, "eng_standup"),
    ("I think Project Atlas now uses Node.js, but I'm not sure.", SourceType.CHAT, "slack_random"),
    ("The Atlas billing service uses Sanic.", SourceType.ARCHITECTURE_DECISION, "billing_adr_01"),
    ("The Atlas billing service uses Tornado.", SourceType.OFFICIAL_DOC, "billing_spec_02"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    with TemporaryDirectory(prefix="memorymesh-judge-") as directory:
        db_path = Path(directory, "atlas.db").as_posix()
        os.environ.update(
            APP_ENV="judge-demo",
            API_PREFIX="/api/v1",
            DATABASE_URL=f"sqlite:///{db_path}",
            LLM_PROVIDER="fallback",
            GEMINI_API_KEY="",
            EMBEDDING_BACKEND="hash",
            HF_HUB_OFFLINE="1",
            ADMIN_API_KEY="",
            ALLOW_DESTRUCTIVE_DEMO_ROUTES="false",
            PUBLIC_DEMO_MODE="false",
            TRUST_UNAUTHENTICATED_SOURCE_TYPES="false",
        )

        # The application's session factory reads settings at import time.
        import uvicorn
        from app.core.config import Settings
        from app.database.init_db import init_db
        from app.database.knowledge_history import init_knowledge_history
        from app.database.session import SessionLocal, engine
        from app.main import create_app
        from app.schemas.memory import IngestRequest
        from app.services.conflict_engine.ingestion import IngestionService

        try:
            init_db(engine)
            init_knowledge_history(engine, started_at=ATLAS_REPLAY_START)
            ingestion = IngestionService(
                settings=Settings(_env_file=None, llm_provider="fallback", embedding_backend="hash"),
                clock=lambda: ATLAS_REFERENCE_DATE,
            )
            with SessionLocal() as db:
                for index, (text, source_type, source_name) in enumerate(ATLAS_EVENTS):
                    # The migration happened November 28 and was learned November 30.
                    learned_at = (
                        ATLAS_REPLAY_START + timedelta(days=1, hours=index)
                        if index < 2
                        else ATLAS_REPLAY_START + timedelta(days=6, hours=index)
                    )
                    db.info["knowledge_clock"] = lambda captured_at=learned_at: captured_at
                    ingestion.ingest(
                        db,
                        IngestRequest(
                            text=text,
                            source_type=source_type,
                            source_name=source_name,
                            source_reference="synthetic_project_atlas",
                            reported_at=learned_at,
                            reference_date=ATLAS_REFERENCE_DATE,
                        ),
                    )
            uvicorn.run(create_app(run_init_db=False), host=args.host, port=args.port)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
