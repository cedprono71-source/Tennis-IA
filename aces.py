"""Modèle aces : taux du serveur x tendance du retourneur x points de service attendus."""
import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from math import exp, floor, lgamma, log

from db import SessionLocal
from models import Match, Player

JOURS_HISTO = 3 * 365
K_SERVICE = 300      # points "fictifs" au niveau moyen (petits échantillons)
K_RETOUR = 600       # l'effet du retourneur est lissé plus fortement
MIN_POINTS = 200     # en dessous, pas de pronostic pour ce joueur
DISPERSION = 8.0     # loi binomiale négative : valeur de départ, À CALIBRER
SURFACES = {"dur": "hard", "terre": "clay", "terre battue": "clay",
            "gazon": "grass", "moquette": "carpet"}

_CACHE = {}


def _norm(nom):
    t = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().replace("-", " ").split())


def _surface(s):
    s = (s or "").strip().lower()
    return SURFACES.get(s, s)


def _jeux(score):
    """Nombre de jeux du match, None si abandon / forfait / score illisible."""
    if not score or re.search(r"RET|W/O|DEF|ABD|ABN|walkover", score, re.I):
        return None
    propre = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", score)
    sets = re.findall(r"(\d+)-(\d+)", propre)
    return sum(int(a) + int(b) for a, b in sets) or None


def _charger(tour, avant):
    k = (tour, avant)
    if k in _CACHE:
        return _CACHE[k]
    with SessionLocal() as s:
        noms = defaultdict(list)
        for pid, nom in s.query(Player.id, Player.name).filter(Player.tour == tour):
            noms[_norm(nom)].append(pid)
        lignes = (s.query(Match.winner_id, Match.loser_id, Match.surface, Match.best_of,
                          Match.score, Match.w_ace, Match.w_svpt, Match.l_ace, Match.l_svpt)
                  .filter(Match.tour == tour, Match.date < avant,
                          Match.date >= avant - timedelta(days=JOURS_HISTO),
                          Match.w_ace.isnot(None), Match.l_ace.isnot(None),
                          Match.w_svpt > 0, Match.l_svpt > 0)
                  .all())

    moy = defaultdict(lambda: [0, 0])      # surface -> [aces, points]
    rythme = defaultdict(lambda: [0, 0])   # (surface, best_of) -> [points, jeux]
    volume = defaultdict(lambda: [0, 0])   # best_of -> [points, matchs]
    for r in lignes:
        surf = _surface(r.surface)
        for cle in (surf, "tous"):
            moy[cle][0] += r.w_ace + r.l_ace
            moy[cle][1] += r.w_svpt + r.l_svpt
        jeux = _jeux(r.score)
        if jeux:
            for cle in ((surf, r.best_of), ("tous", r.best_of), ("tous", None)):
                rythme[cle][0] += r.w_svpt + r.l_svpt
                rythme[cle][1] += jeux
            volume[r.best_of][0] += r.w_svpt + r.l_svpt
            volume[r.best_of][1] += 1

    # joueur -> surface -> [aces réels, aces attendus, points]
    serv = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0]))
    ret = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0]))
    for r in lignes:
        surf = _surface(r.surface)
        taux = moy[surf][0] / moy[surf][1]
        for sv, rt, aces, pts in ((r.winner_id, r.loser_id, r.w_ace, r.w_svpt),
                                  (r.loser_id, r.winner_id, r.l_ace, r.l_svpt)):
            for table, joueur in ((serv, sv), (ret, rt)):
                for cle in (surf, "tous"):
                    x = table[joueur][cle]
                    x[0] += aces
                    x[1] += pts * taux
                    x[2] += pts

    data = dict(noms=noms, moy=moy, rythme=rythme, volume=volume, serv=serv, ret=ret)
    for vieux in [c for c in _CACHE if c[1] != avant]:  # garde ATP et WTA du jour
        del _CACHE[vieux]
    _CACHE[k] = data
    return data


def _trouver(data, nom):
    """Nom exact (sans accents ni majuscules). Ambigu ou absent : None."""
    ids = [i for i in data["noms"].get(_norm(nom), []) if i in data["serv"]]
    return ids[0] if len(ids) == 1 else None


def _facteur(table, joueur, surf, moyenne, k):
    """Ratio aces réels / attendus, lissé vers 1 puis vers le niveau global du joueur."""
    stats = table.get(joueur, {})
    a, e, _ = stats.get("tous", (0, 0, 0))
    general = (a + k * moyenne) / (e + k * moyenne)
    a, e, _ = stats.get(surf, (0, 0, 0))
    return (a + k * moyenne * general) / (e + k * moyenne)


def proba_plus(moyenne, ligne, r=DISPERSION):
    """P(total d'aces > ligne) avec une binomiale négative."""
    if moyenne <= 0:
        return 0.0
    cumul = 0.0
    for k in range(int(floor(ligne)) + 1):
        cumul += exp(lgamma(k + r) - lgamma(r) - lgamma(k + 1)
                     + r * log(r / (r + moyenne)) + k * log(moyenne / (r + moyenne)))
    return max(0.0, min(1.0, 1 - cumul))


def estimer(tour, a, b, surface, best_of=3, jeux_attendus=None, avant=None):
    """Renvoie les aces attendus, ou None si les données sont insuffisantes."""
    data = _charger(tour, avant or date.today())
    ia, ib = _trouver(data, a), _trouver(data, b)
    if not ia or not ib:
        return None
    if min(data["serv"][ia]["tous"][2], data["serv"][ib]["tous"][2]) < MIN_POINTS:
        return None
    surf = _surface(surface)
    if not data["moy"].get(surf, [0, 0])[1]:
        surf = "tous"
    moyenne = data["moy"][surf][0] / data["moy"][surf][1]

    points = None
    if jeux_attendus:
        for cle in ((surf, best_of), ("tous", best_of), ("tous", None)):
            pts, jeux = data["rythme"].get(cle, (0, 0))
            if jeux:
                points = pts / jeux * jeux_attendus
                break
    if points is None:
        pts, n = data["volume"].get(best_of, (0, 0))
        if not n:
            return None
        points = pts / n
    par_joueur = points / 2

    attendus = []
    for serveur, retourneur in ((ia, ib), (ib, ia)):
        taux = (moyenne
                * _facteur(data["serv"], serveur, surf, moyenne, K_SERVICE)
                * _facteur(data["ret"], retourneur, surf, moyenne, K_RETOUR))
        attendus.append(par_joueur * min(taux, 0.5))

    total = sum(attendus)
    ligne = int(total) + 0.5
    return {
        "aces_att_a": round(attendus[0], 1),
        "aces_att_b": round(attendus[1], 1),
        "ligne_aces": ligne,
        "p_over_aces": round(proba_plus(total, ligne), 4),
    }


def _lignes(moyenne, r, ecart):
    base = int(moyenne)
    return {str(l): round(proba_plus(moyenne, l, r), 4)
            for l in (base + d + 0.5 for d in range(-ecart, ecart + 1)) if l > 0}


def bloc_page(res, nom_a, nom_b):
    """Met le résultat d'estimer() au format attendu par page.py (r.aces)."""
    a, b = res["aces_att_a"], res["aces_att_b"]
    total = round(a + b, 1)
    return {
        "total": {"attendus": total, "over": _lignes(total, DISPERSION, 3)},
        "a": {"nom": nom_a, "attendus": a, "over": _lignes(a, DISPERSION / 2, 2)},
        "b": {"nom": nom_b, "attendus": b, "over": _lignes(b, DISPERSION / 2, 2)},
    }
