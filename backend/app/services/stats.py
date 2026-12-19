"""Calcul des indicateurs agrégés (analyse descriptive)."""
from __future__ import annotations

import math
import sqlite3

import pandas as pd

SEUIL = 10.0
BINS = list(range(0, 21, 2))  # 0-2, 2-4, ..., 18-20


def charger_notes(db: sqlite3.Connection, semestre: str | None = None, matiere: str | None = None,
                  groupe: str | None = None, groupes_autorises: list[str] | None = None) -> pd.DataFrame:
    sql = ("SELECT n.etudiant_id, n.groupe, n.semestre, n.matiere, n.note_cc, n.note_examen, "
           "n.note_finale, n.absences, n.taux_devoirs, COALESCE(c.coefficient, 1) AS coefficient "
           "FROM notes n LEFT JOIN cours c ON c.intitule = n.matiere AND c.semestre = n.semestre "
           "WHERE 1=1")
    params: list = []
    if semestre:
        sql += " AND n.semestre = ?"; params.append(semestre)
    if matiere:
        sql += " AND n.matiere = ?"; params.append(matiere)
    if groupe:
        sql += " AND n.groupe = ?"; params.append(groupe)
    if groupes_autorises is not None:
        if not groupes_autorises:
            return pd.DataFrame(columns=["etudiant_id", "groupe", "semestre", "matiere",
                                         "note_cc", "note_examen", "note_finale",
                                         "absences", "taux_devoirs", "coefficient"])
        sql += f" AND n.groupe IN ({','.join('?' * len(groupes_autorises))})"
        params.extend(groupes_autorises)
    return pd.read_sql_query(sql, db, params=params)


def _r(x) -> float | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return round(float(x), 2)


def indicateurs(df: pd.DataFrame) -> dict:
    """Indicateurs au niveau des notes (une ligne = un étudiant dans une matière)."""
    if df.empty:
        return {"effectif_etudiants": 0, "nb_notes": 0, "moyenne": None, "mediane": None,
                "ecart_type": None, "min": None, "max": None, "taux_validation": None,
                "absences_moyennes": None}
    n = df["note_finale"]
    return {
        "effectif_etudiants": int(df["etudiant_id"].nunique()),
        "nb_notes": int(len(df)),
        "moyenne": _r(n.mean()),
        "mediane": _r(n.median()),
        "ecart_type": _r(n.std(ddof=0)),
        "min": _r(n.min()),
        "max": _r(n.max()),
        "taux_validation": _r((n >= SEUIL).mean() * 100),
        "absences_moyennes": _r(df["absences"].mean()),
    }


def distribution(df: pd.DataFrame) -> list[dict]:
    if df.empty:
        return [{"intervalle": f"[{a};{a + 2}[", "effectif": 0} for a in BINS[:-1]]
    counts = pd.cut(df["note_finale"], bins=BINS, right=False, include_lowest=True).value_counts(sort=False)
    # la note 20 exactement est rattachée au dernier intervalle
    res = [{"intervalle": f"[{int(iv.left)};{int(iv.right)}[", "effectif": int(c)}
           for iv, c in counts.items()]
    res[-1]["effectif"] += int((df["note_finale"] == 20).sum())
    res[-1]["intervalle"] = "[18;20]"
    return res


def comparaison(df: pd.DataFrame, dimension: str, min_effectif: int) -> list[dict]:
    """Agrégats par matière / groupe / semestre. Les cellules trop petites sont masquées."""
    if df.empty:
        return []
    out = []
    for valeur, sous in df.groupby(dimension):
        ind = indicateurs(sous)
        if ind["effectif_etudiants"] < min_effectif:
            out.append({dimension: valeur, "masque": True,
                        "raison": f"effectif < {min_effectif} (protection de la vie privée)"})
            continue
        out.append({dimension: valeur, "masque": False, **ind})
    return out


def moyennes_semestre(df: pd.DataFrame) -> pd.DataFrame:
    """Moyenne générale par étudiant et par semestre, pondérée par les coefficients des modules."""
    d = df.assign(coefficient=df.get("coefficient", 1.0)).copy()
    d["_p"] = d["note_finale"] * d["coefficient"]
    g = d.groupby(["etudiant_id", "groupe", "semestre"])[["_p", "coefficient"]].sum()
    return (g["_p"] / g["coefficient"]).round(2).reset_index(name="moyenne_generale")


def taux_reussite_semestre(df: pd.DataFrame) -> float | None:
    if df.empty:
        return None
    m = moyennes_semestre(df)
    return _r((m["moyenne_generale"] >= SEUIL).mean() * 100)
