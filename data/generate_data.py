"""Générateur de données académiques FICTIVES mais réalistes.

Aucune personne réelle : noms et prénoms sont tirés au hasard dans des listes de
prénoms et de noms courants, et combinés aléatoirement. Les enseignants sont aussi
fictifs. Aucune variable sensible (sexe, âge, origine, situation sociale) n'est générée.

Fichiers produits (dans data/) :
  - etudiants.csv      : etudiant_id, nom, prenom, groupe, annee_entree
  - cours.csv          : code, intitule, semestre, coefficient, volume_horaire, enseignant, domaine
  - notes_demo.csv     : une ligne par étudiant x semestre x module (format d'import de l'API)
  - notes_erreurs.csv  : petit fichier volontairement erroné (démonstration de la validation)

Réalisme simulé :
  - 4 groupes de tailles différentes (29 à 32 étudiants), promotion entrée en 2024 ;
  - cursus de 4 semestres, 6 modules par semestre, avec coefficients et volumes horaires ;
  - chaque étudiant a un niveau général et des points forts / faibles par domaine
    (mathématiques, informatique, langues, sciences humaines) ;
  - effet enseignant (certains notent plus sévèrement) ;
  - engagement qui évolue d'un semestre à l'autre ; absences comptées en séances ;
  - devoirs comptés sur le nombre réellement donnés (taux 0, 1/4, 2/4...) ;
  - notes arrondies au quart de point ; contrôle continu un peu plus généreux que l'examen ;
  - quelques abandons en cours de cursus (plus probables après un semestre raté).

Usage : python data/generate_data.py [--seed 42]
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

PRENOMS = [
    "Yassine", "Salma", "Amine", "Imane", "Hamza", "Kawtar", "Mehdi", "Hiba", "Othmane", "Zineb",
    "Anas", "Meryem", "Ayoub", "Fatima-Zahra", "Ilyas", "Chaimae", "Omar", "Nour", "Youssef", "Rania",
    "Achraf", "Hajar", "Badr", "Ghita", "Reda", "Douae", "Soufiane", "Aya", "Zakaria", "Sara",
    "Adam", "Lina", "Walid", "Asmae", "Karim", "Oumaima", "Nabil", "Yasmine", "Hicham", "Malak",
    "Ismail", "Basma", "Taha", "Khadija", "Marouane", "Houda", "Saad", "Nisrine", "Rayane", "Wiam",
    "Adil", "Siham", "Ali", "Manal", "Ilias", "Loubna", "Mohamed", "Safae", "Hatim", "Ikram",
]
NOMS = [
    "El Amrani", "Benali", "Bennani", "El Idrissi", "Alaoui", "Tazi", "Berrada", "Chraibi", "El Fassi",
    "Lahlou", "Benjelloun", "Ouazzani", "Kettani", "Sefrioui", "Bouzidi", "El Khatib", "Ziani",
    "Amrani", "Mansouri", "Naciri", "Hajji", "Belhaj", "Cherkaoui", "Filali", "Rahmouni", "Lamrani",
    "Bakkali", "Skalli", "Tahiri", "El Ouafi", "Moussaoui", "Haddad", "Kabbaj", "Sbai", "Belkadi",
    "Raji", "Jebari", "Ait Ali", "Ait Lahcen", "Ouali", "Bouchta", "Hamdaoui", "Mernissi", "Saidi",
    "Fikri", "Marzouki", "Essaadi", "El Hamdi", "Zerouali", "Daoudi",
]
ENSEIGNANTS = [
    "Pr. N. Bensaid", "Pr. K. El Ouardi", "Pr. S. Alami", "Pr. M. Chafik", "Pr. L. Berrahou",
    "Pr. A. Moutaouakil", "Pr. H. Lazrak", "Pr. R. Doukkali", "Pr. F. Squalli", "Pr. Y. Benkirane",
    "Pr. I. Zouhair", "Pr. O. Fadili",
]

# (code, intitulé, coefficient, volume horaire, domaine, index enseignant, difficulté)
CURSUS = {
    "S1": [("M101", "Analyse 1", 3, 56, "maths", 0, -1.4),
           ("M102", "Algèbre linéaire", 2, 42, "maths", 1, -0.8),
           ("M103", "Algorithmique et programmation C", 3, 56, "info", 2, -0.6),
           ("M104", "Architecture des ordinateurs", 2, 42, "info", 3, -0.3),
           ("M105", "Anglais 1", 1, 28, "langues", 4, 0.9),
           ("M106", "Techniques d'expression", 1, 28, "humaines", 5, 1.1)],
    "S2": [("M201", "Analyse 2", 3, 56, "maths", 0, -1.2),
           ("M202", "Probabilités et statistiques", 2, 42, "maths", 6, -0.7),
           ("M203", "Structures de données", 3, 56, "info", 2, -0.5),
           ("M204", "Systèmes d'exploitation", 2, 42, "info", 7, -0.2),
           ("M205", "Anglais 2", 1, 28, "langues", 4, 0.8),
           ("M206", "Gestion de projet", 1, 28, "humaines", 8, 0.9)],
    "S3": [("M301", "Bases de données", 3, 56, "info", 9, -0.2),
           ("M302", "Réseaux informatiques", 2, 42, "info", 7, -0.6),
           ("M303", "Programmation orientée objet", 3, 56, "info", 10, -0.4),
           ("M304", "Recherche opérationnelle", 2, 42, "maths", 6, -1.0),
           ("M305", "Anglais 3", 1, 28, "langues", 4, 0.7),
           ("M306", "Économie de l'entreprise", 1, 28, "humaines", 8, 0.6)],
    "S4": [("M401", "Développement web", 3, 56, "info", 11, 0.2),
           ("M402", "Génie logiciel", 2, 42, "info", 10, -0.3),
           ("M403", "Administration systèmes", 2, 42, "info", 7, -0.4),
           ("M404", "Introduction à l'apprentissage automatique", 3, 56, "maths", 1, -0.9),
           ("M405", "Anglais 4", 1, 28, "langues", 4, 0.7),
           ("M406", "Droit du numérique", 1, 28, "humaines", 5, 0.8)],
}
DOMAINES = ["maths", "info", "langues", "humaines"]
GROUPES = {"G1": 32, "G2": 30, "G3": 31, "G4": 29}
EFFET_GROUPE = {"G1": 0.3, "G2": 0.0, "G3": -0.25, "G4": 0.1}
DEVOIRS_PAR_MODULE = {56: 6, 42: 5, 28: 4}

COL_NOTES = ["etudiant_id", "groupe", "semestre", "matiere",
             "note_cc", "note_examen", "absences", "taux_devoirs"]


def quart(x: float) -> float:
    """Arrondi au quart de point, borné à [0 ; 20]."""
    return float(np.clip(round(x * 4) / 4, 0, 20))


def generer(seed: int = 42):
    rng = np.random.default_rng(seed)

    # Sévérité propre à chaque enseignant (points ajoutés / retirés en moyenne)
    severite = rng.normal(0, 0.5, len(ENSEIGNANTS))

    cours = []
    for sem, modules in CURSUS.items():
        for code, intitule, coef, vh, dom, ens, _ in modules:
            cours.append({"code": code, "intitule": intitule, "semestre": sem, "coefficient": coef,
                          "volume_horaire": vh, "enseignant": ENSEIGNANTS[ens], "domaine": dom})

    etudiants, notes = [], []
    deja = set()
    num = 1
    for groupe, effectif in GROUPES.items():
        for _ in range(effectif):
            while True:
                nom_complet = (rng.choice(NOMS), rng.choice(PRENOMS))
                if nom_complet not in deja:
                    deja.add(nom_complet)
                    break
            etu = f"ETU-{num:04d}"
            num += 1
            etudiants.append({"etudiant_id": etu, "nom": nom_complet[0], "prenom": nom_complet[1],
                              "groupe": groupe, "annee_entree": 2024})

            niveau = rng.normal(12.0 + EFFET_GROUPE[groupe], 2.2)
            profil = {d: rng.normal(0, 1.1) for d in DOMAINES}        # points forts / faibles
            engagement = rng.normal(0, 1)
            actif = True
            for s_idx, (sem, modules) in enumerate(CURSUS.items()):
                if not actif:
                    break
                engagement += rng.normal(0, 0.5)
                if s_idx == 0:
                    engagement -= 0.2                                 # adaptation au premier semestre
                niveau += 0.35 * engagement + rng.normal(0, 0.45)
                moyennes = []
                for code, intitule, coef, vh, dom, ens, diff in modules:
                    seances = vh // 2
                    p_abs = float(np.clip(0.07 - 0.04 * engagement, 0.005, 0.45))
                    absences = int(rng.binomial(seances, p_abs))
                    n_dev = DEVOIRS_PAR_MODULE[vh]
                    p_dev = float(np.clip(0.82 + 0.1 * engagement, 0.15, 0.99))
                    rendus = int(rng.binomial(n_dev, p_dev))
                    taux = round(rendus / n_dev, 2)
                    base = (niveau + profil[dom] + diff + severite[ens]
                            - 0.18 * absences + 2.2 * (taux - 0.8))
                    cc = quart(rng.normal(base + 0.9, 1.6))
                    ex = quart(rng.normal(base - 0.4, 2.3))
                    notes.append({"etudiant_id": etu, "groupe": groupe, "semestre": sem,
                                  "matiere": intitule, "note_cc": cc, "note_examen": ex,
                                  "absences": absences, "taux_devoirs": taux})
                    moyennes.append((0.4 * cc + 0.6 * ex, coef))
                moy = sum(m * c for m, c in moyennes) / sum(c for _, c in moyennes)
                # Abandon : rare, plus probable après un semestre raté et un faible engagement
                p_abandon = 0.01 + (0.10 if moy < 9 else 0) + (0.05 if engagement < -1.2 else 0)
                if s_idx < len(CURSUS) - 1 and rng.random() < p_abandon:
                    actif = False
    return etudiants, cours, notes


def ecrire(path: Path, lignes: list[dict], colonnes: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=colonnes)
        w.writeheader()
        w.writerows(lignes)


def fichier_erreurs() -> list[dict]:
    base = {"groupe": "G1", "semestre": "S1", "matiere": "Analyse 1",
            "absences": 2, "taux_devoirs": 0.83}
    return [
        {**base, "etudiant_id": "ETU-9001", "note_cc": 12.5, "note_examen": 11.0},   # valide
        {**base, "etudiant_id": "ETU-9002", "note_cc": 23.0, "note_examen": 11.0},   # hors échelle
        {**base, "etudiant_id": "ETU-9003", "note_cc": -1, "note_examen": 9.0},      # négative
        {**base, "etudiant_id": "9004", "note_cc": 10, "note_examen": 10},           # id invalide
        {**base, "etudiant_id": "ETU-9005", "note_cc": "", "note_examen": 10},       # manquante
        {**base, "etudiant_id": "ETU-9001", "note_cc": 14, "note_examen": 12},       # doublon
        {**base, "etudiant_id": "ETU-9006", "semestre": "S9", "note_cc": 10, "note_examen": 10},
        {**base, "etudiant_id": "ETU-9007", "taux_devoirs": 1.7, "note_cc": 10, "note_examen": 10},
    ]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    out = Path(__file__).resolve().parent
    etudiants, cours, notes = generer(args.seed)
    ecrire(out / "etudiants.csv", etudiants, ["etudiant_id", "nom", "prenom", "groupe", "annee_entree"])
    ecrire(out / "cours.csv", cours, ["code", "intitule", "semestre", "coefficient", "volume_horaire",
                                      "enseignant", "domaine"])
    ecrire(out / "notes_demo.csv", notes, COL_NOTES)
    ecrire(out / "notes_erreurs.csv", fichier_erreurs(), COL_NOTES)
    print(f"{len(etudiants)} étudiants, {len(cours)} modules, {len(notes)} notes -> {out}")
