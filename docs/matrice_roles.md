# Matrice rôles / permissions

| Endpoint | Admin | Responsable | Enseignant |
|---|:-:|:-:|:-:|
| `POST /auth/login`, `GET /auth/me` | ✅ | ✅ | ✅ |
| `POST /auth/utilisateurs` | ✅ | ❌ 403 | ❌ 403 |
| `POST /imports/notes`, `GET /imports` | ✅ | ❌ 403 | ❌ 403 |
| `GET /etudiants`, `GET /etudiants/{id}/resultats` | ✅ tous | ✅ tous | ✅ ses groupes, sinon 403 |
| `GET /statistiques`, `/statistiques/comparaison`, `/referentiel` | ✅ tous | ✅ tous | ✅ ses groupes |
| `POST /evaluation-risque`, `GET /risques` | ✅ | ✅ | ✅ ses groupes |
| `GET /modele/evaluation` | ✅ | ✅ | ✅ |
| `GET /rapports/semestre` (agrégé, sans identifiant) | ✅ | ✅ | ✅ ses groupes |
| `GET /audit` | ✅ | ❌ 403 | ❌ 403 |
| `GET /health` | public | public | public |

Toutes les vérifications sont faites **côté serveur** (dépendances FastAPI `require_roles` et
`verifier_acces_groupe`). Sans jeton ou avec un jeton invalide/expiré : **401**.
