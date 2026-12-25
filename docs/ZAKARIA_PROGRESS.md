# État du lot Zakaria

Dernière mise à jour : `2026-12-25` (branche `feature/smart-factory-finalization`).

## Matrice de réalisation

| Fonctionnalité | Statut | Détail / limite | Test associé |
|---|---|---|---|
| OR-Tools CP-SAT (`scheduler.py`) | **DONE** | UUID complet `SCHEDULE-OPT-<uuid>`, statuts `OPTIMAL`/`FEASIBLE`/`INFEASIBLE`/`MODEL_INVALID`/`UNKNOWN`, validation post-résolution | `tests/test_scheduler.py` |
| Allocateur (`resource_allocator.py`) | **DONE** | Disponibilité `AVAILABLE`, vitesse `1.0`, compatibilité bidirectionnelle, non-chevauchement, précédence | `tests/test_resource_allocator.py` |
| Replanification dynamique (`dynamic_replanner.py`) | **DONE** | Opérations terminées conservées, opérations en cours refusées (v1), ID borné `SCHEDULE-REPLAN-<uuid>`, simulation sans mutation réelle de machine | `tests/test_dynamic_replanner.py`, `tests/test_backend_api.py` |
| `PlanningAgent` & `ResourceAgent` | **DONE** | Validation croisée `PLANNING`/`RESOURCES` corrigée ; exige `proposed_schedule is not None` | `tests/test_planning_resource_agents.py` |
| Backend FastAPI + erreurs HTTP | **DONE** | Schémas Pydantic stricts, `400`/`404`/`409`/`422`/`500` générique loggué/`504`, audit enrichi (`simulated: true`, `parent_schedule_id`, compteurs) | `tests/test_backend_api.py` |
| Persistance SQLAlchemy + PostgreSQL + Alembic | **DONE** | `SQLAlchemyFactoryStore`, `psycopg[binary]>=3.2,<4`, migration `0001_initial_backend_tables` validée sur SQLite & PostgreSQL 16 (`smart_factory_alembic_test`), isolation test via `tests/conftest.py` | `tests/test_local_database.py` |
| WebSocket temps réel | **DONE** | Broadcast effectif uniquement après persistance réussie, multi-clients | `tests/test_backend_api.py`, `tests/test_zakaria_e2e.py` |
| Frontend React/TS + Gantt 3 couleurs | **DONE (vérifié en local)** | Erreurs FastAPI `422` lisibles, saisie `datetime-local` UTC, mention explicite de simulation, Gantt 3 états avec légende et normalisation des dates, `5/5` tests Vitest, build Vite OK, `0` vulnérabilité npm | `frontend/src/App.test.tsx` |
| Prometheus & Grafana | **DONE** | Métriques HTTP (dont `422` sans double comptage), latence, optimisations, replanifications, WS actives + dashboard Grafana provisionné | `tests/test_backend_api.py`, `/metrics` |
| Docker Compose + PostgreSQL isolé | **DONE (config & backend validés)** | `smart-factory-validation` validé (`POSTGRES_PORT=5433`, `127.0.0.1`), lecture/écriture PG réelle confirmée ; redéploiement des dernières modifications Lot 1 en attente d'autorisation | `docker-compose.yml`, `docker-compose.postgres.yml` |
| Intégration distribuée A2A/MCP réelle | **BLOCKED** | Dépend de la décision d'équipe (`IndustrialContextProvider` commun, IDs machines, ports) | `tests/test_distributed_e2e.py` (skipped) |
| Priorités, `BUSY`, `DEGRADED`, `speed_factor`, `workload`, opérations en cours | **BLOCKED** | Décisions métier collectives non documentées | À valider avec Hiba / Houssam |

## Validations réellement exécutées

- `.\.venv\Scripts\python.exe -m pytest -q -ra` : **`208 passed, 2 skipped, 0 failed`** (`136.31s`).
  - Ignorés : `tests/test_distributed_e2e.py:361` (agents/endpoints distribués en attente) et `tests/test_live_gemini.py:17` (smoke test Gemini opt-in).
- `.\.venv\Scripts\python.exe -m ruff check .` : **`All checks passed!`**
- `.\.venv\Scripts\python.exe -m pip check` : **`No broken requirements found.`**
- `npm.cmd --prefix frontend test -- --run` : **`5 passed (5)`**.
- `npm.cmd --prefix frontend run build` : **réussi** (`3.06s`).
- `npm.cmd --prefix frontend audit` & `--omit=dev` : **`0 vulnerabilities`**.
- `docker compose config` (standard & overlay PostgreSQL) : **`COMPOSE_CONFIG_OK`**.
