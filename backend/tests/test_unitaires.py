"""Tests unitaires : validation, calcul des indicateurs, features, modèle."""
from __future__ import annotations

import pandas as pd
import pytest

from backend.ai.features import agreger_semestres, construire_dataset
from backend.app.services import stats
from backend.app.services.validation import FichierInvalide, lire_csv, valider

ENTETE = "etudiant_id,groupe,semestre,matiere,note_cc,note_examen,absences,taux_devoirs\n"


def csv(*lignes: str) -> bytes:
    return (ENTETE + "\n".join(lignes) + "\n").encode()


# ------------------------------------------------------------------ validation
def test_ligne_valide_et_note_finale():
    valides, rejets = valider(lire_csv(csv("ETU-0001,G1,S1,Maths,12,14,2,0.9")))
    assert rejets == []
    assert valides[0]["note_finale"] == pytest.approx(0.4 * 12 + 0.6 * 14)


@pytest.mark.parametrize("ligne, attendu", [
    ("ETU-0001,G1,S1,Maths,21,10,0,0.5", "hors échelle"),
    ("ETU-0001,G1,S1,Maths,-0.5,10,0,0.5", "hors échelle"),
    ("ETU-0001,G1,S1,Maths,,10,0,0.5", "manquante"),
    ("ETU-0001,G1,S1,Maths,abc,10,0,0.5", "n'est pas un nombre"),
    ("ETU-0001,G1,S1,Maths,10,10,2.5,0.5", "entier"),
    ("ETU-0001,G1,S1,Maths,10,10,0,1.5", "hors échelle"),
    ("1234,G1,S1,Maths,10,10,0,0.5", "etudiant_id"),
    ("ETU-0001,Groupe1,S1,Maths,10,10,0,0.5", "groupe"),
    ("ETU-0001,G1,S8,Maths,10,10,0,0.5", "semestre"),
])
def test_rejets(ligne, attendu):
    valides, rejets = valider(lire_csv(csv(ligne)))
    assert valides == []
    assert any(attendu in e for e in rejets[0]["erreurs"])


def test_doublon_dans_fichier_et_en_base():
    df = lire_csv(csv("ETU-0001,G1,S1,Maths,10,10,0,0.5", "ETU-0001,G1,S1,Maths,11,11,0,0.5",
                      "ETU-0002,G1,S1,Maths,10,10,0,0.5"))
    valides, rejets = valider(df, cles_existantes={("ETU-0002", "S1", "Maths")})
    assert len(valides) == 1
    assert rejets[0]["ligne"] == 3 and "doublon dans le fichier" in rejets[0]["erreurs"][0]
    assert "déjà enregistrée" in rejets[1]["erreurs"][0]


def test_virgule_decimale_acceptee():
    valides, _ = valider(lire_csv(csv('ETU-0001,G1,S1,Maths,"12,5",10,0,"0,8"')))
    assert valides[0]["note_cc"] == 12.5 and valides[0]["taux_devoirs"] == 0.8


@pytest.mark.parametrize("contenu, message", [
    (b"", "vide"),
    (b"etudiant_id,groupe\nETU-0001,G1\n", "Colonnes manquantes"),
    (ENTETE.encode(), "aucune ligne"),
    ("é".encode("latin-1") + b"\n", "UTF-8"),
])
def test_fichier_invalide(contenu, message):
    with pytest.raises(FichierInvalide) as exc:
        lire_csv(contenu)
    assert message in exc.value.message


# ------------------------------------------------------------------ indicateurs (jeu connu)
@pytest.fixture
def jeu_connu():
    return pd.DataFrame({
        "etudiant_id": ["ETU-0001", "ETU-0002", "ETU-0003", "ETU-0004"],
        "groupe": ["G1", "G1", "G2", "G2"],
        "semestre": ["S1"] * 4,
        "matiere": ["Maths"] * 4,
        "note_cc": [0] * 4, "note_examen": [0] * 4,
        "note_finale": [8.0, 12.0, 14.0, 20.0],
        "absences": [4, 2, 0, 2],
        "taux_devoirs": [0.5, 1, 1, 1],
    })


def test_indicateurs_exacts(jeu_connu):
    ind = stats.indicateurs(jeu_connu)
    assert ind["moyenne"] == 13.5
    assert ind["mediane"] == 13.0
    assert ind["min"] == 8.0 and ind["max"] == 20.0
    assert ind["taux_validation"] == 75.0
    assert ind["absences_moyennes"] == 2.0
    assert ind["ecart_type"] == pytest.approx(4.33, abs=0.01)


def test_distribution_inclut_20(jeu_connu):
    dist = stats.distribution(jeu_connu)
    assert sum(d["effectif"] for d in dist) == 4
    assert dist[-1] == {"intervalle": "[18;20]", "effectif": 1}
    assert dist[4]["effectif"] == 1  # [8;10[


def test_masquage_petits_effectifs(jeu_connu):
    res = stats.comparaison(jeu_connu, "groupe", min_effectif=5)
    assert all(r["masque"] for r in res)
    res = stats.comparaison(jeu_connu, "groupe", min_effectif=2)
    assert {r["groupe"]: r["moyenne"] for r in res} == {"G1": 10.0, "G2": 17.0}


def test_indicateurs_vides():
    assert stats.indicateurs(pd.DataFrame(columns=["note_finale"]))["moyenne"] is None


# ------------------------------------------------------------------ features
def test_features_et_cible():
    notes = pd.DataFrame({
        "etudiant_id": ["ETU-0001"] * 4, "groupe": ["G1"] * 4,
        "semestre": ["S1", "S1", "S2", "S2"],
        "note_finale": [12, 8, 9, 7], "absences": [1, 3, 5, 5], "taux_devoirs": [1, 0.5, 0.5, 0.5],
    })
    agg = agreger_semestres(notes)
    s1, s2 = agg.iloc[0], agg.iloc[1]
    assert s1["moyenne"] == 10 and s1["nb_echecs"] == 1 and s1["absences_total"] == 4
    assert s1["evolution"] == 0 and s2["evolution"] == -2
    ds = construire_dataset(notes)
    assert len(ds) == 1 and ds.iloc[0]["risque"] == 1   # moyenne S2 = 8 < 10


def test_moyenne_ponderee_par_coefficient():
    notes = pd.DataFrame({
        "etudiant_id": ["ETU-0001"] * 2, "groupe": ["G1"] * 2, "semestre": ["S1"] * 2,
        "note_finale": [8.0, 14.0], "absences": [0, 0], "taux_devoirs": [1, 1], "coefficient": [3, 1],
    })
    assert agreger_semestres(notes).iloc[0]["moyenne"] == pytest.approx((8 * 3 + 14) / 4)


def test_abandon_compte_comme_risque():
    notes = pd.DataFrame({
        "etudiant_id": ["ETU-0001", "ETU-0002", "ETU-0002"], "groupe": ["G1"] * 3,
        "semestre": ["S1", "S1", "S2"], "note_finale": [15, 12, 13],
        "absences": [0, 0, 0], "taux_devoirs": [1, 1, 1],
    })
    ds = construire_dataset(notes).set_index("etudiant_id")
    assert ds.loc["ETU-0001", "risque"] == 1 and ds.loc["ETU-0001", "abandon"]
    assert ds.loc["ETU-0002", "risque"] == 0
