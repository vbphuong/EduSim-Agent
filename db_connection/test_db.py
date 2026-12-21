import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
engine = create_engine(os.getenv("DATABASE_URL"))

with engine.connect() as conn:
    # Kiểm tra kết nối và extension pgvector
    version = conn.execute(text("SELECT version();")).scalar()
    has_vector = conn.execute(
        text("SELECT extname FROM pg_extension WHERE extname = 'vector';")
    ).scalar()
    tables = conn.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public';")
    ).scalars().all()

    print("Connected:", version.split(",")[0])
    print("pgvector active:", has_vector == "vector")
    print("Tables:", tables)