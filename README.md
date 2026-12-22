# Gestion des accès

[![Tests](https://github.com/idrisshrs/gestion-acces-api/actions/workflows/ci.yml/badge.svg)](https://github.com/idrisshrs/gestion-acces-api/actions/workflows/ci.yml)

API backend pour répondre à une question simple : **qui a le droit de faire quoi, qui l'a accordé, et comment le prouver ?**

Un employé demande un droit, un manager répond, un administrateur peut le retirer, un auditeur contrôle. Les connexions, les décisions, les retraits et les refus de droit laissent une trace vérifiable.

![Page de démonstration](docs/demo.png)

**Technologies** : Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Docker, GitHub Actions.

## Les règles

| Règle | Où elle est appliquée |
|---|---|
| On ne valide jamais sa propre demande | `app/access.py` |
| Un droit sensible est validé par un administrateur | `app/access.py` |
| Un employé ne voit que ses demandes et ses accès | `app/main.py` |
| Un compte désactivé perd l'accès tout de suite, même avec un jeton valide | `app/security.py` |
| Deux décisions simultanées : une seule l'emporte | mise à jour conditionnelle en base |
| Une seule demande en attente par personne et par droit | index unique partiel en base |
| Toute modification au milieu du journal est détectée | empreintes chaînées, `app/audit.py` |

Chaque ligne de ce tableau a son test dans `tests/`.

## Essayer

**En ligne : [gestion-acces-api.vercel.app](https://gestion-acces-api.vercel.app/)**

Sans rien configurer, l'application démarre en démonstration : données d'exemple, quatre rôles prêts à l'emploi, une base par visiteur.

```bash
uv sync
uv run uvicorn app.main:app
```

Ouvrir http://127.0.0.1:8000. La documentation interactive est sur `/docs`.

## Lancer avec PostgreSQL

```bash
cp .env.example .env        # puis remplir les deux valeurs
docker compose up --build
docker compose exec api python -m app.create_user alice admin
```

Dès qu'une base est configurée, la démonstration disparaît et `SECRET_KEY` devient obligatoire.

## Tester

```bash
uv run pytest
TEST_DATABASE_URL=postgresql://... uv run pytest    # base de test vide, son contenu est effacé
```

GitHub Actions lance la même suite sur SQLite puis sur PostgreSQL, et vérifie que les migrations correspondent aux modèles.

## Choix techniques

- **Le rôle est relu en base à chaque requête**, il n'est pas écrit dans le jeton. Un changement de rôle s'applique immédiatement, au prix d'une lecture.
- **L'action et sa trace partagent la même transaction.** Il ne peut pas exister d'accès accordé sans ligne de journal.
- **Les conflits sont réglés par la base**, pas par une vérification préalable en Python, qui laisserait passer deux requêtes simultanées. Les tests de concurrence comptent surtout sur PostgreSQL : sur SQLite, les requêtes passent une par une.

## Limites

- Supprimer les toutes dernières lignes du journal ne se voit pas sans avoir noté la dernière empreinte ailleurs. `/audit/verify` la renvoie pour cela.
- Pas de limite au nombre de tentatives de connexion, et chaque échec sur un compte existant ajoute une ligne au journal. Limiteur à placer devant l'API avant un usage réel.
- S'il n'y a qu'un administrateur, personne ne peut valider sa demande de droit sensible. C'est voulu : il en faut deux.
- La démonstration en ligne tourne sur SQLite : chaque visiteur a sa propre base, effacée après une heure.

Projet personnel, développé avec l'aide d'un assistant de code. Licence MIT.
