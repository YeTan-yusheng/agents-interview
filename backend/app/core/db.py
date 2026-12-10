from collections.abc import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from app.core.config import settings

engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
)

AsyncSessionLocal = async_sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as db:
        yield db


async def ensure_interview_schema(db_engine: AsyncEngine) -> None:
    """增量补列：create_all 不会给已有 interviews 表补新列，启动时按需安全补齐。"""
    async with db_engine.begin() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT COLUMN_NAME, CHARACTER_MAXIMUM_LENGTH "
                    "FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'interviews'"
                )
            )
        ).all()
        if not rows:
            return
        cols = {str(name).lower(): length for name, length in rows}
        topic_len = cols.get("topic")
        if topic_len is not None and int(topic_len) < 200:
            await conn.execute(text("ALTER TABLE interviews MODIFY COLUMN topic VARCHAR(200) NOT NULL"))
        additions = [
            ("scene", "VARCHAR(32) NOT NULL DEFAULT 'job'"),
            ("company", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("position", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("difficulty", "VARCHAR(16) NOT NULL DEFAULT 'standard'"),
            ("selected_rounds", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("current_round", "VARCHAR(32) NOT NULL DEFAULT 'hr'"),
            ("report_json", "TEXT NULL"),
        ]
        for col, ddl in additions:
            if col not in cols:
                await conn.execute(text(f"ALTER TABLE interviews ADD COLUMN {col} {ddl}"))

        msg_rows = (
            await conn.execute(
                text(
                    "SELECT COLUMN_NAME "
                    "FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'messages'"
                )
            )
        ).scalars().all()
        msg_cols = {str(c).lower() for c in msg_rows}
        if msg_cols:
            msg_additions = [
                ("round", "VARCHAR(32) NOT NULL DEFAULT ''"),
                ("is_followup", "TINYINT(1) NOT NULL DEFAULT 0"),
                ("probe_focus", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ]
            for col, ddl in msg_additions:
                if col not in msg_cols:
                    await conn.execute(text(f"ALTER TABLE messages ADD COLUMN {col} {ddl}"))

        user_rows = (
            await conn.execute(
                text(
                    "SELECT COLUMN_NAME "
                    "FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users'"
                )
            )
        ).scalars().all()
        user_cols = {str(c).lower() for c in user_rows}
        if user_cols:
            user_additions = [
                ("nickname", "VARCHAR(40) NOT NULL DEFAULT ''"),
                ("email", "VARCHAR(120) NULL"),
                ("email_verified", "TINYINT(1) NOT NULL DEFAULT 1"),
                ("token_epoch", "INT NOT NULL DEFAULT 0"),
            ]
            for col, ddl in user_additions:
                if col not in user_cols:
                    await conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
            email_idx = (
                await conn.execute(
                    text(
                        "SELECT INDEX_NAME FROM information_schema.STATISTICS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'email' AND NON_UNIQUE = 0"
                    )
                )
            ).first()
            if not email_idx:
                await conn.execute(text("CREATE UNIQUE INDEX uq_users_email ON users (email)"))
