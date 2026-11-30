from sqlalchemy import String, Integer, Float, Date, DateTime, Text, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from db import Base


class Player(Base):
    __tablename__ = "players"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # "atp:104925"
    tour: Mapped[str] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String)
    hand: Mapped[str | None] = mapped_column(String(5), nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    country: Mapped[str | None] = mapped_column(String(10), nullable=True)


class Tournament(Base):
    __tablename__ = "tournaments"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # "atp:2024-580"
    tour: Mapped[str] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String)
    surface: Mapped[str | None] = mapped_column(String(20), nullable=True)  # Hard/Clay/Grass/Carpet
    level: Mapped[str | None] = mapped_column(String(10), nullable=True)  # G, M, A, PM...
    best_of: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tour: Mapped[str] = mapped_column(String(3))
    tourney_id: Mapped[str] = mapped_column(ForeignKey("tournaments.id"))
    match_num: Mapped[int] = mapped_column(Integer)
    date: Mapped[object] = mapped_column(Date, index=True)
    surface: Mapped[str | None] = mapped_column(String(20), nullable=True)
    round: Mapped[str | None] = mapped_column(String(10), nullable=True)
    best_of: Mapped[int | None] = mapped_column(Integer, nullable=True)
    winner_id: Mapped[str] = mapped_column(ForeignKey("players.id"))
    loser_id: Mapped[str] = mapped_column(ForeignKey("players.id"))
    score: Mapped[str | None] = mapped_column(String, nullable=True)
    minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Stats de service (None si absentes : Challengers, anciennes années...)
    w_ace: Mapped[int | None] = mapped_column(Integer, nullable=True)
    w_df: Mapped[int | None] = mapped_column(Integer, nullable=True)
    w_svpt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    w_1stin: Mapped[int | None] = mapped_column(Integer, nullable=True)
    w_1stwon: Mapped[int | None] = mapped_column(Integer, nullable=True)
    w_2ndwon: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_ace: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_df: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_svpt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_1stin: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_1stwon: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l_2ndwon: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint("tourney_id", "match_num", name="uq_match"),
        Index("ix_match_tour_date", "tour", "date"),
    )


class EloRating(Base):
    """Rating de chaque joueur APRÈS un match (sert au backtest et à la prédiction)."""
    __tablename__ = "elo_ratings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id"), index=True)
    date: Mapped[object] = mapped_column(Date)
    elo_global: Mapped[float] = mapped_column(Float)
    elo_surface: Mapped[float] = mapped_column(Float)
    surface: Mapped[str | None] = mapped_column(String(20), nullable=True)


class Prediction(Base):
    """Un pronostic enregistré avant le match, puis comparé au résultat réel."""
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cle: Mapped[str] = mapped_column(String, unique=True, index=True)  # tour|date|a|b
    tour: Mapped[str] = mapped_column(String(3))
    jour: Mapped[object] = mapped_column(Date, index=True)
    tournoi: Mapped[str | None] = mapped_column(String, nullable=True)
    a: Mapped[str] = mapped_column(String)
    b: Mapped[str] = mapped_column(String)
    surface: Mapped[str | None] = mapped_column(String(20), nullable=True)
    best_of: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p_a: Mapped[float | None] = mapped_column(Float, nullable=True)          # proba que A gagne
    jeux_attendus: Mapped[float | None] = mapped_column(Float, nullable=True)
    ligne: Mapped[float | None] = mapped_column(Float, nullable=True)        # ligne over/under suivie
    p_over: Mapped[float | None] = mapped_column(Float, nullable=True)
    statut: Mapped[str] = mapped_column(String(12), default="attente")       # attente / fait / annule
    gagnant: Mapped[int | None] = mapped_column(Integer, nullable=True)      # 0 = A, 1 = B
    total_jeux: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ok_vainqueur: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ok_over: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p_sets: Mapped[float | None] = mapped_column(Float, nullable=True)       # proba de dépasser ligne_sets
    ligne_sets: Mapped[float | None] = mapped_column(Float, nullable=True)   # 2.5 (3 sets) ou 3.5 (5 sets)
    total_sets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ok_sets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Aces
    aces_att_a: Mapped[float | None] = mapped_column(Float, nullable=True)   # attendus pour A
    aces_att_b: Mapped[float | None] = mapped_column(Float, nullable=True)   # attendus pour B
    ligne_aces: Mapped[float | None] = mapped_column(Float, nullable=True)   # total du match
    p_over_aces: Mapped[float | None] = mapped_column(Float, nullable=True)
    aces_a: Mapped[int | None] = mapped_column(Integer, nullable=True)       # réels
    aces_b: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ok_aces: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Cote(Base):
    """Cotes des bookmakers français (The Odds API) pour un match."""
    __tablename__ = "cotes_fr"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    tour: Mapped[str] = mapped_column(String(5))          # atp / wta / meta
    debut: Mapped[object] = mapped_column(DateTime, nullable=True, index=True)  # UTC
    maj: Mapped[object] = mapped_column(DateTime)
    donnees: Mapped[str] = mapped_column(Text)            # JSON
