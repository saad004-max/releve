"""Construction des variables (features) du modèle de risque pédagogique.

Variables AUTORISÉES uniquement (résultats et assiduité). Aucune variable sensible
(sexe, âge, origine, bourse, handicap, adresse...) n'est utilisée ni même stockée.

Unité d'observation : (étudiant, semestre t).
Cible : l'étudiant n'atteint pas 10/20 de moyenne au semestre t+1.
"""
from __future__ import annotations

import pandas as pd

SEMESTRES = ["S1", "S2", "S3", "S4", "S5", "S6"]
FEATURES = ["moyenne", "note_min", "nb_echecs", "absences_total", "taux_devoirs_moyen", "evolution"]
LIBELLES = {
    "moyenne": "Moyenne du semestre",
    "note_min": "Note la plus basse",
    "nb_echecs": "Nombre de matières < 10",
    "absences_total": "Absences cumulées",
    "taux_devoirs_moyen": "Taux de devoirs rendus",
    "evolution": "Évolution vs semestre précédent",
}
SEUIL_VALIDATION = 10.0


def sem_index(sem: str) -> int:
    return SEMESTRES.index(sem)


def agreger_semestres(notes: pd.DataFrame) -> pd.DataFrame:
    """notes : colonnes etudiant_id, groupe, semestre, note_finale, absences, taux_devoirs
    et, si disponible, coefficient (la moyenne du semestre est alors pondérée)."""
    notes = notes.copy()
    if "coefficient" not in notes.columns:
        notes["coefficient"] = 1.0
    notes["coefficient"] = notes["coefficient"].fillna(1.0)
    notes["_pondere"] = notes["note_finale"] * notes["coefficient"]
    g = notes.groupby(["etudiant_id", "semestre"])
    agg = g.agg(
        groupe=("groupe", "first"),
        _somme=("_pondere", "sum"),
        _coefs=("coefficient", "sum"),
        note_min=("note_finale", "min"),
        nb_echecs=("note_finale", lambda s: int((s < SEUIL_VALIDATION).sum())),
        absences_total=("absences", "sum"),
        taux_devoirs_moyen=("taux_devoirs", "mean"),
    ).reset_index()
    agg["moyenne"] = agg["_somme"] / agg["_coefs"]
    agg = agg.drop(columns=["_somme", "_coefs"])
    agg["sem_idx"] = agg["semestre"].map(sem_index)
    agg = agg.sort_values(["etudiant_id", "sem_idx"])
    prev = agg.groupby("etudiant_id")["moyenne"].shift(1)
    prev_idx = agg.groupby("etudiant_id")["sem_idx"].shift(1)
    consecutif = (agg["sem_idx"] - prev_idx) == 1
    agg["evolution"] = (agg["moyenne"] - prev).where(consecutif, 0.0).fillna(0.0)
    return agg.reset_index(drop=True)


def construire_dataset(notes: pd.DataFrame) -> pd.DataFrame:
    """Associe les features du semestre t à la cible observée au semestre t+1.

    Un étudiant absent au semestre t+1 alors que ce semestre existe dans les données
    (abandon) est compté comme n'ayant pas validé : risque = 1.
    """
    agg = agreger_semestres(notes)
    suivant = agg[["etudiant_id", "sem_idx", "moyenne"]].copy()
    suivant["sem_idx"] -= 1
    suivant = suivant.rename(columns={"moyenne": "moyenne_suivante"})
    dernier_sem = agg["sem_idx"].max()
    ds = agg[agg["sem_idx"] < dernier_sem].merge(suivant, on=["etudiant_id", "sem_idx"], how="left")
    ds["abandon"] = ds["moyenne_suivante"].isna()
    ds["risque"] = ((ds["moyenne_suivante"] < SEUIL_VALIDATION) | ds["abandon"]).astype(int)
    return ds
