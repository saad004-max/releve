# Mini-projet 10 — Tableau de bord intelligent d'analyse des performances académiques

EMSI Rabat · 5IIR-IADATA1 · Développement d'applications intelligentes (Pr. Y. Rhazali)

Application de bout en bout : **interface Streamlit → API REST FastAPI → logique métier + modèle prédictif → SQLite**.
Elle calcule des indicateurs agrégés (moyennes, médianes, taux de validation, distributions), compare
matières / groupes / semestres et **estime un niveau de risque pédagogique** de façon explicable.

> ⚠️ Toutes les données sont **fictives** : 122 étudiants aux noms générés aléatoirement, 24 modules
> avec enseignants fictifs, 2 796 notes. Les noms ne s'affichent que dans les vues individuelles
> autorisées, jamais dans les statistiques, exports ou journaux. Une prédiction
> n'est **pas une décision académique** : elle aide l'équipe pédagogique, sans remplacer son jugement.

## Architecture

```
projet10/
├── backend/
│   ├── app/
│   │   ├── main.py            # application FastAPI, middleware de journalisation
│   │   ├── config.py          # configuration via variables d'environnement
│   │   ├── database.py        # schéma SQLite et connexions
│   │   ├── security.py        # JWT, bcrypt, RBAC, limitation de débit, anti-force brute, audit
│   │   ├── errors.py          # format JSON homogène + gestion des erreurs
│   │   ├── schemas.py         # validation Pydantic des entrées
│   │   ├── routes/            # auth, imports, etudiants, statistiques, risque, rapports
│   │   └── services/          # validation CSV, calcul des indicateurs
│   ├── ai/
│   │   ├── features.py        # construction des variables (autorisées uniquement)
│   │   ├── train.py           # entraînement, découpage temporel, baseline, métriques
│   │   ├── model.py           # inférence + explication + pistes de soutien
│   │   └── artifacts/         # model.joblib, evaluation.json
│   └── tests/                 # 57 tests pytest (unitaires, intégration, sécurité, IA, perf)
├── frontend/app.py            # interface Streamlit (pages, navigation)
├── frontend/theme.py          # identité visuelle : CSS, modèle Plotly, composants
├── .streamlit/config.toml     # thème Streamlit
├── data/                      # générateur + jeux synthétiques
├── docs/                      # OpenAPI, Postman, dictionnaire, matrice des rôles, tests
├── scripts/init_demo.py       # initialisation de la démo
├── .env.example               # variables attendues, sans secret
└── requirements.txt
```

## Installation

```bash
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # Windows : copy .env.example .env
# Éditer .env :
#   SECRET_KEY  -> python -c "import secrets; print(secrets.token_urlsafe(48))"
#   DEMO_ADMIN_PASSWORD, DEMO_RESPONSABLE_PASSWORD, DEMO_ENSEIGNANT_PASSWORD

python data/generate_data.py       # (optionnel) régénérer les données synthétiques
python -m scripts.init_demo --reset --retrain
```

## Lancement

```bash
# Terminal 1 — API (documentation interactive : http://127.0.0.1:8000/docs)
uvicorn backend.app.main:app --reload

# Terminal 2 — Interface
streamlit run frontend/app.py
```

Comptes de démonstration (mots de passe définis dans `.env`) :

| Compte | Rôle | Périmètre |
|---|---|---|
| `admin` | administrateur | tout + import + audit |
| `responsable` | responsable pédagogique | indicateurs de tous les groupes |
| `prof_a` | enseignant | groupes G1, G2 |
| `prof_b` | enseignant | groupes G3, G4 |

## Tests

```bash
python -m pytest backend/tests -v
```

## Endpoints principaux

| Méthode | Endpoint | Rôle |
|---|---|---|
| POST | `/api/v1/auth/login` | Obtenir un jeton JWT |
| POST | `/api/v1/imports/notes` | Importer un CSV (admin) — `?simulation=true` pour valider sans enregistrer |
| GET | `/api/v1/etudiants/{id}/resultats` | Résultats d'un étudiant selon les droits |
| GET | `/api/v1/statistiques` | Indicateurs agrégés filtrables (semestre, matière, groupe) |
| GET | `/api/v1/statistiques/comparaison` | Comparaison par matière / groupe / semestre |
| GET | `/api/v1/cours` | Catalogue des modules (coefficient, heures, enseignant) et leurs résultats |
| POST | `/api/v1/evaluation-risque` | Estimation du risque (par étudiant ou par indicateurs) |
| GET | `/api/v1/risques` | Vue d'ensemble des niveaux de risque d'un périmètre |
| GET | `/api/v1/modele/evaluation` | Rapport de validation du modèle |
| GET | `/api/v1/rapports/semestre` | Rapport agrégé JSON/CSV, sans identifiant |
| GET | `/api/v1/audit` | Journal d'audit (admin) |
| GET | `/api/v1/health` | État du service |

Détail complet : `docs/openapi.json` (ou `/docs`) et `docs/postman_collection.json`.

## Modèle

- Cible : l'étudiant n'atteint pas 10/20 de moyenne pondérée au **semestre suivant**, ou abandonne.
- Découpage **temporel** : entraînement S1→S2 et S2→S3, test S3→S4.
- Baseline statistique : « à risque si moyenne du semestre < 10 ».
- Modèle : régression logistique standardisée ; variables, C et seuil choisis sur une validation
  temporelle interne (critère F2) avec **contrainte de cohérence des signes** des coefficients.
- Résultats (test S3→S4) : voir `backend/ai/artifacts/evaluation.json`.
- Variables sensibles exclues : sexe, âge, origine, nationalité, situation sociale, bourse, handicap, adresse.

## Sécurité

JWT signé (HS256, expiration), mots de passe bcrypt, RBAC vérifié côté serveur sur chaque endpoint,
restriction des enseignants à leurs groupes, limitation de débit (429), blocage après 5 échecs de
connexion, contrôle des fichiers (extension, type, taille, encodage), masquage des agrégats de moins
de 5 étudiants, journal d'audit des consultations / prédictions / exports, aucun secret dans le code
ni dans les journaux. Le fichier `.env` est exclu du dépôt (`.gitignore`).

## Conservation des données

Prototype : données synthétiques uniquement. En production, les notes nominatives seraient
conservées selon la politique de l'établissement, les journaux d'audit 12 mois, et la suppression
d'un étudiant entraînerait celle de ses notes et prédictions.
----------
----------
--------
Demo accounts (passwords in .env):
    DEMO_ADMIN_PASSWORD=Admin-YyuUbFHm
    DEMO_RESPONSABLE_PASSWORD=Resp-HfRV0YeP
    DEMO_ENSEIGNANT_PASSWORD=Prof-IX-aPQN1