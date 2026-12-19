"""Validation ligne à ligne d'un fichier CSV académique."""
from __future__ import annotations

import io
import re

import pandas as pd

COLONNES_REQUISES = ["etudiant_id", "groupe", "semestre", "matiere",
                     "note_cc", "note_examen", "absences", "taux_devoirs"]
ID_PATTERN = re.compile(r"^ETU-\d{4}$")
GROUPE_PATTERN = re.compile(r"^G\d{1,2}$")
SEMESTRES = {"S1", "S2", "S3", "S4", "S5", "S6"}
POIDS_CC, POIDS_EXAMEN = 0.4, 0.6
MAX_LIGNES = 20000


class FichierInvalide(Exception):
    def __init__(self, message: str, details: list | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


def lire_csv(contenu: bytes) -> pd.DataFrame:
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise FichierInvalide("Encodage non supporté : le fichier doit être en UTF-8")
    if not texte.strip():
        raise FichierInvalide("Fichier vide")
    try:
        df = pd.read_csv(io.StringIO(texte), dtype=str, keep_default_na=False)
    except Exception:
        raise FichierInvalide("CSV mal formé : impossible de lire le fichier")
    df.columns = [c.strip().lower() for c in df.columns]
    manquantes = [c for c in COLONNES_REQUISES if c not in df.columns]
    if manquantes:
        raise FichierInvalide("Colonnes manquantes", [{"colonnes": manquantes}])
    if len(df) == 0:
        raise FichierInvalide("Le fichier ne contient aucune ligne de données")
    if len(df) > MAX_LIGNES:
        raise FichierInvalide(f"Trop de lignes (max {MAX_LIGNES})")
    return df[COLONNES_REQUISES]


def _nombre(v: str, nom: str, mini: float, maxi: float, erreurs: list, entier: bool = False):
    v = (v or "").strip().replace(",", ".")
    if v == "":
        erreurs.append(f"{nom} : valeur manquante")
        return None
    try:
        x = float(v)
    except ValueError:
        erreurs.append(f"{nom} : '{v}' n'est pas un nombre")
        return None
    if entier and not x.is_integer():
        erreurs.append(f"{nom} : doit être un entier")
        return None
    if not (mini <= x <= maxi):
        erreurs.append(f"{nom} : {x:g} hors échelle [{mini:g} ; {maxi:g}]")
        return None
    return int(x) if entier else round(x, 2)


def valider(df: pd.DataFrame, cles_existantes: set[tuple] | None = None) -> tuple[list[dict], list[dict]]:
    """Retourne (lignes_valides, rejets). Numéro de ligne = ligne du fichier (en-tête = 1)."""
    cles_existantes = cles_existantes or set()
    vues: set[tuple] = set()
    valides, rejets = [], []
    for i, row in enumerate(df.to_dict("records"), start=2):
        err: list[str] = []
        etu = (row["etudiant_id"] or "").strip().upper()
        groupe = (row["groupe"] or "").strip().upper()
        sem = (row["semestre"] or "").strip().upper()
        mat = (row["matiere"] or "").strip()
        if not ID_PATTERN.match(etu):
            err.append("etudiant_id : format attendu ETU-0000 (identifiant pseudonymisé)")
        if not GROUPE_PATTERN.match(groupe):
            err.append("groupe : format attendu G1, G2...")
        if sem not in SEMESTRES:
            err.append("semestre : valeur attendue S1 à S6")
        if not mat or len(mat) > 60:
            err.append("matiere : obligatoire (60 caractères max)")
        cc = _nombre(row["note_cc"], "note_cc", 0, 20, err)
        ex = _nombre(row["note_examen"], "note_examen", 0, 20, err)
        ab = _nombre(row["absences"], "absences", 0, 200, err, entier=True)
        td = _nombre(row["taux_devoirs"], "taux_devoirs", 0, 1, err)
        cle = (etu, sem, mat)
        if not err:
            if cle in vues:
                err.append("doublon dans le fichier (même étudiant, semestre et matière)")
            elif cle in cles_existantes:
                err.append("doublon : note déjà enregistrée en base")
        if err:
            rejets.append({"ligne": i, "etudiant_id": etu or None, "erreurs": err})
            continue
        vues.add(cle)
        valides.append({
            "etudiant_id": etu, "groupe": groupe, "semestre": sem, "matiere": mat,
            "note_cc": cc, "note_examen": ex,
            "note_finale": round(POIDS_CC * cc + POIDS_EXAMEN * ex, 2),
            "absences": ab, "taux_devoirs": td,
        })
    return valides, rejets
