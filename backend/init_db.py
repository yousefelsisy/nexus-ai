#!/usr/bin/env python3
"""Initialize the database using SQLAlchemy models."""

import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings
from app.db import Base

async def init_db():
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=True,
        connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await engine.dispose()
    print("Database initialized successfully")

if __name__ == "__main__":
    asyncio.run(init_db())