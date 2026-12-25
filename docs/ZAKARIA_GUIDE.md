# Guide technique — périmètre Zakaria

## Objectif

Ce guide décrit les moteurs d'optimisation, l'API FastAPI, la persistance PostgreSQL/SQLite, le frontend React/TypeScript et le monitoring du lot Zakaria dans Smart Factory.

Les scénarios de planification opèrent sur des **données fictives ou simulées**. Le système ne pilote aucune machine industrielle réelle.

## Sources de données du projet

- **UCI Hydraulic Systems** (Houssam) : mesures physiques réelles externes destinées à la supervision ML. Les fichiers bruts (`TS1.txt`, `PS1.txt`, `VS1.txt`, `profile.txt`) ne sont **pas** inclus dans le dépôt Git. Le modèle XGBoost entraîné (`models/artifacts/cooler_raw_xgboost.json`) est fourni. Ce dataset ne contient pas les ordres ni les opérations nécessaires à CP-SAT.
- **Contexte MCP / LangGraph** (`integrations/mcp/demo_context.py`, Hiba) : scénario fictif en mémoire (`M1`–`M4`, 1 ordre `ORD-001`, 1 opération `OP-001`).
- **Scénario autonome Zakaria** (`examples/zakaria_demo_seed.py`) : données de production fictives (4 machines `DEMO-M1`–`DEMO-M4`, 3 ordres, 9 opérations), exécutées par un **véritable moteur OR-Tools CP-SAT** et persistées dans **PostgreSQL / SQLite**.

## OR-Tools CP-SAT (`optimization/scheduler.py`)

- Variables entières : heure de début, affectation machine, retard par commande.
- Contraintes dures : compatibilité opération-machine bidirectionnelle, statut `AVAILABLE` et `speed_factor == 1.0`, affectation unique, non-chevauchement (`AddNoOverlap`), précédence par `sequence`, échéances.
- Objectif actuel : `Minimize(sum(delays))` (priorités non pondérées tant que la règle métier n'est pas validée).
- Identifiants uniques : `SCHEDULE-OPT-{uuid4()}`.
- Gestion explicite des statuts : `OPTIMAL`, `FEASIBLE`, `INFEASIBLE` (`InfeasibleScheduleError`), `MODEL_INVALID` (`ScheduleSolverError`), `UNKNOWN` (`ScheduleSolverLimitError`, sans présumer systématiquement d'un timeout).
- Validation indépendante post-résolution via `validate_allocation(...)`.

## Allocation & agents locaux

- `optimization/resource_allocator.py` : `validate_allocation` et `reallocate_operation` (réaffectation locale déterministe sans déplacer les horaires).
- `agents/planning/__init__.py` (`PlanningAgent`) : conforme à `PlanningAgentInterface`, retourne un `Proposal` déterministe et valide le planning produit.
- `agents/resources/__init__.py` (`ResourceAgent`) : conforme à `ResourceAgentInterface`. `validate_proposal` accepte `AgentType.PLANNING` et `AgentType.RESOURCES` lorsque `feasible=True`, `proposed_schedule is not None` et `validate_allocation(...) == []`.

## Replanification dynamique (`optimization/dynamic_replanner.py`)

- Conserve les opérations terminées (`end_time <= now` ou dans `completed_operation_ids`).
- Refuse les opérations en cours (`start_time < now` et non terminées) jusqu'à validation d'une politique métier.
- Exclut temporairement la machine incidente via une copie en mémoire (`UNAVAILABLE`) **sans modifier son état réel en base** et **sans créer d'`AnomalyAlert`**.
- Identifiant borné : `SCHEDULE-REPLAN-{uuid4()}` (remplace l'ancien suffixe cumulatif `-REPLANNED`).
- Journal d'audit enrichi lors de l'appel API : `parent_schedule_id`, `incident_machine_id`, `incident_time_utc`, `completed_operation_ids`, `simulated: true`, `reassigned_operations_count`, `rescheduled_operations_count`, `version`, `total_delay_minutes`.

## Backend, persistance PostgreSQL & Alembic

- `backend/config.py` : `DATABASE_URL` (défaut `sqlite:///./smart_factory.db`), `DATABASE_SCHEMA` (optionnel), `BACKEND_PORT` (`8000`), `CORS_ORIGINS` (`http://localhost:5173`).
- `backend/database.py` : 9 tables propres au lot Zakaria (`machines`, `production_orders`, `production_operations`, `production_schedules`, `negotiation_requests`, `anomaly_alerts`, `proposals`, `decisions`, `audit_entries`). Driver `psycopg[binary]>=3.2,<4` déclaré dans `pyproject.toml`.
- `backend/services.py` : `SQLAlchemyFactoryStore` (transactions, rollback, audit) et `FactoryStore` en mémoire (tests unitaires).
- `alembic/` : migration initiale `0001_initial_backend_tables` ciblant uniquement `backend.database.Base.metadata`.
- WebSocket `/ws/events` : diffuse uniquement après persistance réussie (`machine_updated`, `order_created`, `operation_created`, `schedule_updated`, `replanning_triggered`, etc.).

## Frontend React / TypeScript & Gantt dynamique

- `frontend/src/api.ts` : client centralisé gérant les erreurs FastAPI `detail` (chaîne ou tableau `422`), non-JSON, réseau et `5xx` génériques.
- `frontend/src/useFactorySocket.ts` : hook WebSocket unique avec reconnexion propre et nettoyage au démontage.
- `frontend/src/App.tsx` : saisie `datetime-local` convertie en UTC ISO 8601, validation avant envoi, avertissement si l'instant de replanification précède le début du planning courant, et mention explicite du caractère simulé des pannes locales.
- `frontend/src/components/GanttChart.tsx` : **3 catégories visuelles** avec légende et normalisation des dates (`Date.parse`) :
  - **bleu** : opération inchangée ;
  - **bleu clair pointillé** : horaire modifié uniquement ;
  - **orange** : machine réaffectée.

## Monitoring Prometheus & Grafana

- `/metrics` expose : `smart_factory_api_requests_total`, `smart_factory_http_request_duration_seconds`, `smart_factory_api_errors_total` (comptabilise aussi les `422` FastAPI sans double comptage, labels bornés), `smart_factory_optimization_seconds`, `smart_factory_optimizations_total`, `smart_factory_replannings_total`, `smart_factory_anomalies_total`, `smart_factory_ws_active_connections`.
- Dashboard Grafana provisionné dans `monitoring/grafana/provisioning/dashboards/smart_factory_backend.json`.

## Commandes de test et de lancement

```powershell
# Python & tests (base de test isolée automatiquement via tests/conftest.py)
.\.venv\Scripts\python.exe -m pip install -e ".[dev,supervision]"
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check

# Frontend
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend test -- --run
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend audit

# Peuplement volontaire du scénario de démonstration (optionnel, sans doublons)
.\.venv\Scripts\python.exe -m examples.zakaria_demo_seed --base-url http://127.0.0.1:8000

# Docker Compose (SQLite persistant ou PostgreSQL isolé sur le port 5433)
docker compose up --build
$env:POSTGRES_PORT = "5433"
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build
```
