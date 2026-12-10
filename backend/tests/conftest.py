import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from app.agents.interview_graph import init_turn_graph
from app.core import throttle
from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models.base import Base
from app.services.interview_service import reset_stream_claims


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine(settings.test_database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    TestSessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

    async def override_get_db():
        async with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    reset_stream_claims()
    throttle.reset_all()

    async with AsyncSqliteSaver.from_conn_string(":memory:") as saver:
        await init_turn_graph(saver)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client

    reset_stream_claims()
    throttle.reset_all()
    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
