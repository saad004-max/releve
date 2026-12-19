"""Entraînement et validation du modèle de risque pédagogique.

- Découpage TEMPOREL : entraînement sur S1->S2 et S2->S3, test sur S3->S4
  (le modèle ne voit jamais le futur pendant l'entraînement).
- Baseline statistique : « à risque si moyenne du semestre < 10 ».
- Modèle : régression logistique standardisée (interprétable par ses coefficients).
  C et seuil choisis par validation temporelle interne (critère F2 : le rappel compte plus).
- Métriques : précision, rappel, F1, ROC-AUC, score de Brier, courbe de calibration.

Usage : python -m backend.ai.train [--csv data/notes_demo.csv]
"""
from __future__ import annotations

import argparse
import json
from itertools import combinations
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, brier_score_loss, confusion_matrix, f1_score,
                             fbeta_score, precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .features import FEATURES, construire_dataset

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
VERSION = "risque-logreg-1.0"
GRILLE_C = [0.1, 1.0, 10.0]
GRILLE_SEUILS = [0.3, 0.4, 0.5]


# Sens attendu de l'effet de chaque variable sur le risque (+1 : augmente, -1 : diminue)
SIGNES_ATTENDUS = {"moyenne": -1, "note_min": -1, "nb_echecs": +1, "absences_total": +1,
                   "taux_devoirs_moyen": -1, "evolution": -1}


def signes_coherents(model: Pipeline, cols: list[str]) -> bool:
    coefs = model.named_steps["clf"].coef_[0]
    return all(np.sign(c) == SIGNES_ATTENDUS[f] for f, c in zip(cols, coefs))


def creer_modele(C: float) -> Pipeline:
    return Pipeline([("scaler", StandardScaler()),
                     ("clf", LogisticRegression(C=C, max_iter=1000))])


def charger_notes(csv_path: Path, cours_path: Path | None = None) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["note_finale"] = (0.4 * df["note_cc"] + 0.6 * df["note_examen"]).round(2)
    cours_path = cours_path or csv_path.parent / "cours.csv"
    if cours_path.exists():
        cours = pd.read_csv(cours_path)[["intitule", "semestre", "coefficient"]]
        df = df.merge(cours, left_on=["matiere", "semestre"], right_on=["intitule", "semestre"],
                      how="left").drop(columns=["intitule"])
    return df


def metriques(y_true, y_pred, y_proba=None) -> dict:
    m = {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "rappel": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "f2": round(float(fbeta_score(y_true, y_pred, beta=2, zero_division=0)), 4),
        "matrice_confusion": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
    }
    if y_proba is not None:
        m["roc_auc"] = round(float(roc_auc_score(y_true, y_proba)), 4)
        m["brier"] = round(float(brier_score_loss(y_true, y_proba)), 4)
    return m


def decoupage_temporel(ds: pd.DataFrame, sem_test: str = "S3"):
    train = ds[ds["semestre"] < sem_test]
    test = ds[ds["semestre"] == sem_test]
    return train, test


def entrainer(notes: pd.DataFrame) -> tuple[Pipeline, dict]:
    ds = construire_dataset(notes)
    train, test = decoupage_temporel(ds)
    if train.empty or test.empty:
        raise ValueError("Données insuffisantes pour un découpage temporel (>= 4 semestres requis)")

    y_tr, y_te = train["risque"], test["risque"]
    X_te_all = test[FEATURES]

    # Baseline statistique
    base_pred = (X_te_all["moyenne"] < 10).astype(int)
    base_proba = 1 / (1 + np.exp(X_te_all["moyenne"] - 10))   # score monotone pour AUC/Brier
    baseline = metriques(y_te, base_pred, base_proba)

    # Sélection des hyperparamètres (C, seuil) sur une validation TEMPORELLE interne :
    # apprentissage S1->S2, validation S2->S3. Le jeu de test S3->S4 n'est pas utilisé ici.
    # On explore aussi les sous-ensembles de variables, en n'acceptant que les modèles dont
    # chaque coefficient a le sens pédagogique attendu (explications cohérentes).
    fit_tr, val = train[train["semestre"] == "S1"], train[train["semestre"] == "S2"]
    meilleur = None
    for k in range(2, len(FEATURES) + 1):
        for subset in combinations(FEATURES, k):
            cols = list(subset)
            for C in GRILLE_C:
                m = creer_modele(C).fit(fit_tr[cols], fit_tr["risque"])
                if not signes_coherents(m, cols):
                    continue
                p = m.predict_proba(val[cols])[:, 1]
                brier = brier_score_loss(val["risque"], p)
                for seuil in GRILLE_SEUILS:
                    score = fbeta_score(val["risque"], (p >= seuil).astype(int), beta=2,
                                        zero_division=0)
                    # F2 arrondi à 0,01 ; à égalité : meilleure calibration (Brier), puis simplicité
                    cle = (round(score, 2), -round(brier, 4), -k)
                    if meilleur is None or cle > meilleur[0]:
                        meilleur = (cle, cols, C, seuil)
    (score_val, _, _), features, best_c, seuil = meilleur

    X_tr, X_te = train[features], test[features]
    model = creer_modele(best_c).fit(X_tr, y_tr)
    proba = model.predict_proba(X_te)[:, 1]
    pred = (proba >= seuil).astype(int)
    modele = metriques(y_te, pred, proba)

    frac_pos, mean_pred = calibration_curve(y_te, proba, n_bins=5, strategy="quantile")
    coefs = model.named_steps["clf"].coef_[0]

    rapport = {
        "version": VERSION,
        "date_entrainement": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "decoupage": {"entrainement": "S1->S2, S2->S3", "test": "S3->S4",
                      "n_train": int(len(train)), "n_test": int(len(test)),
                      "taux_risque_train": round(float(y_tr.mean()), 4),
                      "taux_risque_test": round(float(y_te.mean()), 4)},
        "features": features,
        "features_candidates": FEATURES,
        "variables_exclues": ["sexe", "âge", "origine", "nationalité", "situation sociale",
                              "bourse", "handicap", "adresse"],
        "selection": {"methode": ("validation temporelle (apprentissage S1->S2, validation S2->S3), "
                                  "critère F2 (rappel privilégié), contrainte de cohérence des signes"),
                      "features": features, "C": best_c, "seuil": seuil,
                      "f2_validation": score_val, "signes_attendus": SIGNES_ATTENDUS},
        "seuil_decision": seuil,
        "baseline": {"description": "À risque si moyenne du semestre < 10", **baseline},
        "modele": {"description": f"Régression logistique standardisée (C={best_c}, seuil={seuil})",
                   **modele},
        "calibration": {"proba_moyenne_predite": [round(float(v), 3) for v in mean_pred],
                        "frequence_observee": [round(float(v), 3) for v in frac_pos]},
        "coefficients": {f: round(float(c), 4) for f, c in zip(features, coefs)},
        "avertissement": ("Estimation statistique sur données synthétiques. "
                          "Une prédiction n'est pas une décision académique."),
    }
    # Modèle final ré-entraîné sur toutes les transitions disponibles pour la production
    final = creer_modele(best_c).fit(ds[features], ds["risque"])
    if not signes_coherents(final, features):
        raise RuntimeError("Le modèle final ne respecte pas la cohérence des signes")
    return final, rapport


def sauvegarder(model: Pipeline, rapport: dict, dossier: Path = ARTIFACTS) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, dossier / "model.joblib")
    (dossier / "evaluation.json").write_text(json.dumps(rapport, indent=2, ensure_ascii=False),
                                             encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(ROOT / "data" / "notes_demo.csv"))
    args = ap.parse_args()
    m, r = entrainer(charger_notes(Path(args.csv)))
    sauvegarder(m, r)
    print(json.dumps({"baseline": r["baseline"], "modele": r["modele"]}, indent=2, ensure_ascii=False))
