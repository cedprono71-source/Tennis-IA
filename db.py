import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

# Local : SQLite. En ligne : définir DATABASE_URL (Neon / Postgres).
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///tennis.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


# Colonnes ajoutées après la création de la table predictions
NOUVELLES_COLONNES = {
    "p_sets": "FLOAT",
    "ligne_sets": "FLOAT",
    "total_sets": "INTEGER",
    "ok_sets": "INTEGER",
    "aces_att_a": "FLOAT",
    "aces_att_b": "FLOAT",
    "ligne_aces": "FLOAT",
    "p_over_aces": "FLOAT",
    "aces_a": "INTEGER",
    "aces_b": "INTEGER",
    "ok_aces": "INTEGER",
}


def init_db():
    import models  # noqa: F401
    Base.metadata.create_all(engine)
    existantes = {c["name"] for c in inspect(engine).get_columns("predictions")}
    with engine.begin() as c:
        for col, typ in NOUVELLES_COLONNES.items():
            if col not in existantes:
                c.execute(text(f"ALTER TABLE predictions ADD COLUMN {col} {typ}"))
