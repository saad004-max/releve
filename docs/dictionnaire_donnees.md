# Dictionnaire des données

Toutes les données sont **fictives**, produites par `data/generate_data.py` (graine 42) :
122 étudiants en 4 groupes (29 à 32), 4 semestres, 6 modules par semestre, 2 796 notes,
10 abandons en cours de cursus. Les noms d'étudiants et d'enseignants sont tirés au hasard
dans des listes de prénoms et de noms courants : ils ne désignent personne.

## Étudiants (`data/etudiants.csv`, table `etudiants`)

| Colonne | Type | Description |
|---|---|---|
| `etudiant_id` | texte | Identifiant `ETU-0000`, clé de toutes les tables |
| `nom`, `prenom` | texte | Nom et prénom **fictifs** ; affichés seulement dans les vues individuelles autorisées |
| `groupe` | texte | Groupe pédagogique |
| `annee_entree` | entier | Promotion |

Les noms n'apparaissent jamais dans les statistiques, les rapports exportés ni le journal d'audit.

## Modules (`data/cours.csv`, table `cours`)

| Colonne | Type | Description |
|---|---|---|
| `code` | texte | Code du module (M101…) |
| `intitule` | texte | Intitulé, identique à la colonne `matiere` des notes |
| `semestre` | texte | Semestre du module |
| `coefficient` | décimal | Poids dans la moyenne du semestre |
| `volume_horaire` | entier | Heures de cours |
| `enseignant` | texte | Enseignant **fictif** |
| `domaine` | texte | maths, info, langues, humaines |

## Notes : fichier d'import CSV (`data/notes_demo.csv`)

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `etudiant_id` | texte | `ETU-0000` | Identifiant pseudonymisé |
| `groupe` | texte | `G1`…`G99` | Groupe pédagogique |
| `semestre` | texte | `S1`…`S6` | Semestre (ordonné) |
| `matiere` | texte | 1–60 caractères | Intitulé de la matière |
| `note_cc` | décimal | 0 ≤ x ≤ 20 | Note de contrôle continu |
| `note_examen` | décimal | 0 ≤ x ≤ 20 | Note d'examen |
| `absences` | entier | 0 ≤ x ≤ 200 | Nombre de séances manquées |
| `taux_devoirs` | décimal | 0 ≤ x ≤ 1 | Part des devoirs rendus |

Règles : clé unique (`etudiant_id`, `semestre`, `matiere`) ; virgule décimale acceptée ; UTF-8 ; 2 Mo max.
Calculée à l'import : `note_finale = 0,4 × note_cc + 0,6 × note_examen`.

## Tables SQLite

| Table | Rôle |
|---|---|
| `users` | Comptes (mot de passe haché bcrypt, rôle, actif) |
| `enseignant_groupes` | Groupes autorisés pour chaque enseignant |
| `etudiants` | Identité fictive des étudiants |
| `cours` | Catalogue des modules (coefficient, volume horaire, enseignant) |
| `notes` | Notes validées (contraintes CHECK sur les échelles, UNIQUE sur la clé) |
| `imports` | Historique des imports (fichier, auteur, lignes valides / rejetées) |
| `predictions` | Traçabilité des estimations (probabilité, niveau, version du modèle, auteur) |
| `audit_log` | Journal des opérations sensibles (connexion, import, consultation, prédiction, export) |

## Variables du modèle (par étudiant et par semestre)

| Variable | Définition | Sens attendu sur le risque |
|---|---|---|
| `moyenne` | Moyenne des notes finales du semestre, pondérée par les coefficients | ↓ |
| `note_min` | Note finale la plus basse | ↓ |
| `nb_echecs` | Nombre de matières < 10 | ↑ |
| `absences_total` | Somme des absences | ↑ |
| `taux_devoirs_moyen` | Moyenne du taux de devoirs rendus | ↓ |
| `evolution` | Moyenne(t) − moyenne(t−1), 0 au premier semestre | ↓ |

Cible : `risque = 1` si la moyenne pondérée du semestre t+1 est < 10, ou si l'étudiant a abandonné (absent au semestre t+1).

**Variables interdites** (jamais collectées ni utilisées) : sexe, âge, origine, nationalité,
situation sociale ou financière, bourse, handicap, adresse, photo.
