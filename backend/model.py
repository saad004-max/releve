"""Chargement du modèle et inférence explicable."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import joblib
import pandas as pd

from .features import FEATURES, LIBELLES

SEUIL_ABSENCES = 25
NIVEAUX = [(0.30, "faible"), (0.60, "modéré"), (1.01, "élevé")]
AVERTISSEMENT = ("Estimation statistique indicative, calculée sur des variables de résultats et "
                 "d'assiduité. Elle ne constitue pas une décision académique et doit être "
                 "interprétée par l'équipe pédagogique.")

PISTES = {
    "moyenne": "Proposer un entretien de suivi pédagogique et un plan de travail personnalisé.",
    "note_min": "Orienter vers du tutorat ciblé sur la matière la plus faible.",
    "nb_echecs": "Prévoir des séances de soutien / remédiation sur les matières non validées.",
    "absences_total": "Échanger avec l'étudiant sur l'assiduité (contacter le référent si besoin).",
    "taux_devoirs_moyen": "Mettre en place un accompagnement méthodologique (organisation, rendus).",
    "evolution": "Repérer précocement la baisse : point d'étape avec l'enseignant référent.",
}


class ModeleIndisponible(Exception):
    pass


class ModeleRisque:
    def __init__(self, dossier: Path) -> None:
        self.dossier = dossier
        self._model = None
        self._eval: dict = {}
        self._lock = threading.Lock()

    def charger(self) -> None:
        with self._lock:
            path = self.dossier / "model.joblib"
            if not path.exists():
                raise ModeleIndisponible(f"Modèle introuvable : {path}")
            self._model = joblib.load(path)
            ev = self.dossier / "evaluation.json"
            self._eval = json.loads(ev.read_text(encoding="utf-8")) if ev.exists() else {}

    @property
    def disponible(self) -> bool:
        return self._model is not None

    @property
    def evaluation(self) -> dict:
        return self._eval

    @property
    def version(self) -> str:
        return self._eval.get("version", "inconnue")

    @property
    def seuil(self) -> float:
        return float(self._eval.get("seuil_decision", 0.5))

    @staticmethod
    def niveau(proba: float) -> str:
        for borne, nom in NIVEAUX:
            if proba < borne:
                return nom
        return "élevé"

    def predire(self, indicateurs: dict) -> dict:
        if self._model is None:
            raise ModeleIndisponible("Service de prédiction indisponible")
        cols = list(self._model.feature_names_in_)
        manquantes = [f for f in cols if f not in indicateurs]
        if manquantes:
            raise ValueError(f"Indicateurs manquants : {manquantes}")
        X = pd.DataFrame([[float(indicateurs[f]) for f in cols]], columns=cols)
        proba = float(self._model.predict_proba(X)[0, 1])

        # Explication locale : contribution = coefficient x valeur standardisée (modèle linéaire)
        scaler = self._model.named_steps["scaler"]
        coefs = self._model.named_steps["clf"].coef_[0]
        z = (X.values[0] - scaler.mean_) / scaler.scale_
        contrib = coefs * z
        facteurs = sorted(
            ({"variable": f, "libelle": LIBELLES[f], "valeur": round(float(X.iloc[0][f]), 2),
              "contribution": round(float(c), 3),
              "effet": "augmente le risque" if c > 0 else "diminue le risque"}
             for f, c in zip(cols, contrib)),
            key=lambda d: abs(d["contribution"]), reverse=True)

        aggravants = [f for f in facteurs if f["contribution"] > 0.15][:3]
        non_utilises = {LIBELLES[f]: round(float(indicateurs[f]), 2)
                        for f in FEATURES if f not in cols and f in indicateurs}
        pistes = [PISTES[f["variable"]] for f in aggravants]
        # Règle métier complémentaire (hors modèle) : absentéisme marqué
        if float(indicateurs.get("absences_total", 0)) >= SEUIL_ABSENCES and PISTES["absences_total"] not in pistes:
            pistes.append(PISTES["absences_total"] + " Règle métier : "
                          f"{SEUIL_ABSENCES} absences ou plus sur le semestre.")
        if not pistes:
            pistes = ["Aucun signal marqué : suivi habituel."]

        return {
            "probabilite": round(proba, 3),
            "niveau": self.niveau(proba),
            "signal_risque": proba >= self.seuil,
            "seuil_decision": self.seuil,
            "facteurs": facteurs,
            "indicateurs_informatifs": non_utilises,
            "pistes_soutien": pistes,
            "pistes_statut": "Suggestions générales à valider par l'équipe pédagogique",
            "version_modele": self.version,
            "avertissement": AVERTISSEMENT,
        }


_instance: ModeleRisque | None = None


def get_modele() -> ModeleRisque:
    global _instance
    if _instance is None:
        from backend.app.config import get_settings
        _instance = ModeleRisque(get_settings().model_dir)
        try:
            _instance.charger()
        except ModeleIndisponible:
            pass
    return _instance


def reset_modele() -> None:
    global _instance
    _instance = None


__all__ = ["ModeleRisque", "ModeleIndisponible", "get_modele", "reset_modele"]
