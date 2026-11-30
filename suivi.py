"""Suivi automatique : enregistre les pronostics AVANT les matchs, puis les compare aux résultats."""
import threading
from datetime import datetime, timedelta
from math import log

from db import SessionLocal, init_db
from models import Match, Player, Prediction
import aces
import espn
import predict
import cotes

_VERROU = threading.Lock()
ETAT_CYCLE = {"dernier": None, "resume": "jamais lance"}
MOTS_ANNULES = ("retire", "walkover", "cancel", "abandon", "default", "suspend", "postpon")


def aujourdhui():
    return datetime.now(espn.TZ).date()


def cle(tour, jour, a, b):
    return f"{tour}|{jour}|{a}|{b}"


def _sets_over(sets, ligne):
    return sum(p for k, p in sets.items() if sum(int(x) for x in k.split("-")) > ligne)


def _aces(tour, a, b, surface, best_of, jeux):
    """Une erreur sur les aces ne doit jamais bloquer les autres pronostics."""
    try:
        return aces.estimer(tour, a, b, surface, best_of, jeux, aujourdhui()) or {}
    except Exception as e:  # noqa: BLE001
        print(f"Aces indisponibles pour {a} - {b} : {e!r}")
        return {}


def calculer(m):
    out = predict.pronostic(m["tour"], m["a"], m["b"], "auto", 0, None, m["tournoi"])
    if "erreur" in out:
        return None
    esp = out["jeux_attendus"]
    ligne = int(esp) + 0.5
    bo5 = "5" in out.get("format", "")
    best_of = 5 if bo5 else 3
    ligne_sets = 3.5 if bo5 else 2.5
    res = {
        "p_sets": round(_sets_over(out["sets"], ligne_sets), 4),
        "ligne_sets": ligne_sets,
        "surface": out["surface"],
        "best_of": best_of,
        "p_a": list(out["proba_victoire_elo"].values())[0],
        "jeux_attendus": esp,
        "ligne": ligne,
        "p_over": out["over"].get(str(ligne)),
    }
    res.update(_aces(m["tour"], m["a"], m["b"], out["surface"], best_of, esp))
    return res


def creer_pronostics(max_nouveaux=25):
    n, today = 0, aujourdhui()
    with SessionLocal() as s:
        for d in range(0, 3):
            jour = today + timedelta(days=d)
            for tour in ("atp", "wta"):
                try:
                    matchs = espn.matchs_du_jour(tour, jour)
                except Exception:
                    continue
                filtrer = cotes.table_remplie(s)
                liste = cotes.charger(s, tour, jour) if filtrer else []
                for m in matchs:
                    if m["etat"] == "post":
                        continue
                    if filtrer and not cotes.chercher(liste, m["a"], m["b"]):
                        continue  # pas coté chez un bookmaker français : on l'ignore
                    k = cle(tour, jour, m["a"], m["b"])
                    if s.query(Prediction.id).filter_by(cle=k).first():
                        continue
                    if n >= max_nouveaux:
                        return n
                    try:
                        c = calculer(m)
                    except Exception:
                        c = None
                    base = dict(cle=k, tour=tour, jour=jour, tournoi=m["tournoi"], a=m["a"], b=m["b"])
                    s.add(Prediction(**base, **c) if c else Prediction(**base, statut="annule"))
                    s.commit()
                    n += 1
    return n


def completer_aces():
    """Ajoute les aces aux pronostics déjà créés, seulement pour les jours à venir."""
    n = 0
    with SessionLocal() as s:
        lst = s.query(Prediction).filter(Prediction.statut == "attente",
                                         Prediction.jour > aujourdhui(),
                                         Prediction.aces_att_a.is_(None)).all()
        for p in lst:
            res = _aces(p.tour, p.a, p.b, p.surface, p.best_of or 3, p.jeux_attendus)
            for champ, valeur in res.items():
                setattr(p, champ, valeur)
            n += bool(res)
        s.commit()
    return n


def maj_resultats():
    today, fait = aujourdhui(), 0
    with SessionLocal() as s:
        attente = s.query(Prediction).filter(Prediction.statut == "attente",
                                             Prediction.jour <= today).all()
        groupes = {}
        for p in attente:
            groupes.setdefault((p.tour, p.jour), []).append(p)
        for (tour, jour), lst in groupes.items():
            try:
                idx = {cle(tour, jour, m["a"], m["b"]): m for m in espn.matchs_du_jour(tour, jour)}
            except Exception:
                continue
            for p in lst:
                m = idx.get(p.cle)
                vieux = (today - jour).days > 3
                if not m or m["etat"] != "post":
                    if vieux:
                        p.statut = "annule"
                    continue
                st = (m["statut"] or "").lower()
                if m["gagnant"] is None or any(x in st for x in MOTS_ANNULES):
                    p.statut = "annule"
                    continue
                total = sum(sum(x) for x in m["scores"])
                nb_sets = len(m["scores"][0])
                p.gagnant, p.total_jeux = m["gagnant"], total
                if p.ligne_sets is not None and p.p_sets is not None and nb_sets > 0:
                    p.total_sets = nb_sets
                    p.ok_sets = int((p.p_sets > 0.5) == (nb_sets > p.ligne_sets))
                p.statut = "fait"
                p.ok_vainqueur = int((p.p_a > 0.5) == (m["gagnant"] == 0))
                if p.ligne is not None and p.p_over is not None and total > 0:
                    p.ok_over = int((p.p_over > 0.5) == (total > p.ligne))
                fait += 1
            s.commit()
    return fait


def maj_aces_reels():
    """Remplit les aces réels dès que le match apparaît dans la table matches."""
    n = 0
    with SessionLocal() as s:
        lst = s.query(Prediction).filter(
            Prediction.statut == "fait", Prediction.ok_aces.is_(None),
            Prediction.p_over_aces.isnot(None),
            Prediction.jour >= aujourdhui() - timedelta(days=60)).all()
        for p in lst:
            ids = []
            for nom in (p.a, p.b):
                trouves = s.query(Player.id).filter(Player.tour == p.tour, Player.name.ilike(nom)).all()
                ids.append(trouves[0][0] if len(trouves) == 1 else None)
            if None in ids:
                continue
            ia, ib = ids
            gagnant, perdant = (ia, ib) if p.gagnant == 0 else (ib, ia)
            # La date importée peut être celle du début du tournoi
            rows = s.query(Match).filter(
                Match.tour == p.tour, Match.winner_id == gagnant, Match.loser_id == perdant,
                Match.date >= p.jour - timedelta(days=21),
                Match.date <= p.jour + timedelta(days=1)).all()
            if len(rows) != 1 or rows[0].w_ace is None or rows[0].l_ace is None:
                continue
            x = rows[0]
            p.aces_a, p.aces_b = (x.w_ace, x.l_ace) if p.gagnant == 0 else (x.l_ace, x.w_ace)
            p.ok_aces = int((p.p_over_aces > 0.5) == (p.aces_a + p.aces_b > p.ligne_aces))
            n += 1
        s.commit()
    return n


def cycle():
    """Un tour complet : nouveaux pronostics + résultats. Un seul à la fois."""
    if not _VERROU.acquire(blocking=False):
        return "deja en cours"
    try:
        init_db()  # garantit que les nouvelles colonnes existent (GitHub Actions compris)
        r = maj_resultats()
        n = creer_pronostics()
        c = completer_aces()
        ar = maj_aces_reels()
        ETAT_CYCLE["dernier"] = datetime.now(espn.TZ).strftime("%d/%m %H:%M")
        ETAT_CYCLE["resume"] = (f"{n} nouveaux pronostics, {r} resultats enregistres, "
                                f"{c} aces completes, {ar} aces verifies")
    except Exception as e:  # noqa: BLE001
        ETAT_CYCLE["resume"] = f"erreur : {e!r}"
    finally:
        _VERROU.release()
    print(ETAT_CYCLE["resume"])
    return ETAT_CYCLE["resume"]


def calc_stats(rows):
    """rows : pronostics terminés (statut 'fait'). Fonction pure."""
    def moy(l):
        return sum(l) / len(l) if l else None

    def r(x, k=4):
        return None if x is None else round(x, k)

    y = [1.0 if p.gagnant == 0 else 0.0 for p in rows]
    ps = [min(max(p.p_a, 1e-6), 1 - 1e-6) for p in rows]
    forts = [p for p in rows if max(p.p_a, 1 - p.p_a) >= 0.65]
    ou = [p for p in rows if p.ok_over is not None]
    st = [p for p in rows if p.ok_sets is not None]
    ac = [p for p in rows if p.ok_aces is not None]
    par_tour = {}
    for t in ("atp", "wta"):
        L = [p for p in rows if p.tour == t]
        par_tour[t] = {"n": len(L), "reussite": r(moy([p.ok_vainqueur for p in L]))}
    return {
        "n": len(rows),
        "vainqueur": {
            "reussite": r(moy([p.ok_vainqueur for p in rows])),
            "brier": r(moy([(p - yy) ** 2 for p, yy in zip(ps, y)])),
            "log_loss": r(moy([-(log(p) if yy else log(1 - p)) for p, yy in zip(ps, y)])),
            "forts_n": len(forts),
            "forts_reussite": r(moy([p.ok_vainqueur for p in forts])),
        },
        "over_under": {
            "n": len(ou),
            "reussite": r(moy([p.ok_over for p in ou])),
            "jeux_prevus": r(moy([p.jeux_attendus for p in ou]), 2),
            "jeux_reels": r(moy([p.total_jeux for p in ou]), 2),
        },
        "sets": {"n": len(st), "reussite": r(moy([p.ok_sets for p in st]))},
        "aces": {
            "n": len(ac),
            "reussite": r(moy([p.ok_aces for p in ac])),
            "prevus": r(moy([p.aces_att_a + p.aces_att_b for p in ac]), 2),
            "reels": r(moy([p.aces_a + p.aces_b for p in ac]), 2),
        },
        "par_tour": par_tour,
    }


def stats():
    with SessionLocal() as s:
        faits = s.query(Prediction).filter(Prediction.statut == "fait").all()
        attente = s.query(Prediction).filter(Prediction.statut == "attente").count()
        derniers = (s.query(Prediction).filter(Prediction.statut == "fait")
                    .order_by(Prediction.jour.desc(), Prediction.id.desc()).limit(25).all())
        out = calc_stats(faits)
        out["en_attente"] = attente
        out["cycle"] = ETAT_CYCLE
        out["derniers"] = [{
            "jour": str(p.jour), "tournoi": p.tournoi, "a": p.a, "b": p.b, "p_a": round(p.p_a, 3),
            "gagnant": p.gagnant, "total_jeux": p.total_jeux, "ligne": p.ligne,
            "p_over": None if p.p_over is None else round(p.p_over, 3),
            "ok_vainqueur": p.ok_vainqueur, "ok_over": p.ok_over,
            "total_sets": p.total_sets, "ok_sets": p.ok_sets,
            "aces_att_a": p.aces_att_a, "aces_att_b": p.aces_att_b,
            "ligne_aces": p.ligne_aces, "p_over_aces": p.p_over_aces,
            "aces_a": p.aces_a, "aces_b": p.aces_b, "ok_aces": p.ok_aces,
        } for p in derniers]
        return out
