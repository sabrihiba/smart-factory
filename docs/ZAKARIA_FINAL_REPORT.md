# Rapport final de finalisation — Lot Zakaria (Smart Factory)

Date : 2026-12-25
Branche : `feature/smart-factory-finalization` (Scénario B : architecture minimale, évolutive et configurable)
Aucun commit/push/changement de branche effectué. Aucun code de Hiba ou Houssam modifié.

---

## 1. Résultats des vérifications réellement exécutées

| Vérification | Statut | Détail |
|---|---|---|
| `pip install -e ".[dev,supervision]"` | **DONE** | Toutes les dépendances installées dans `.venv` (Python 3.11), y compris `langgraph`, `langchain-core`, `mcp`, `a2a-sdk`, `aiosqlite`, `scikit-learn`, `simpy`, `xgboost`. |
| `pip check` | **DONE** | `No broken requirements found.` |
| `pytest -q -ra` (suite complète) | **DONE** | **`205 passed, 2 skipped, 0 failed`** (`75.85s`). Les 2 ignorés sont `tests/test_distributed_e2e.py:361` (agents réels/endpoints d'équipe en attente) et `tests/test_live_gemini.py:17` (smoke test Gemini opt-in). |
| `ruff check .` | **DONE** | `All checks passed!` |
| Persistance SQLAlchemy + rollback | **DONE** | Validé dans `tests/test_local_database.py` (machines, ordres, opérations, FK, historique & version courante, persistance après réouverture, rollback sur doublon `schedule_id`). |
| Migrations Alembic | **DONE** | Validé sur SQLite temporaire (`upgrade head` → 9 tables vérifiées → `downgrade base`). |
| WebSocket temps réel | **DONE** | Validé dans `tests/test_backend_api.py` (multi-clients, diffusion après succès, aucune diffusion sur échec) et `tests/test_zakaria_e2e.py`. |
| Scénario E2E local | **DONE** | `tests/test_zakaria_e2e.py` : machines → ordres/opérations → CP-SAT → validation `PlanningAgent`→`ResourceAgent` → panne simulée `M1` → replanification (préservation `OP1` terminée, bascule `OP2` sur `M2`) → WebSocket → métriques Prometheus → persistance après redémarrage. |
| `docker compose config` | **DONE** | Validé pour `docker-compose.yml` et `docker-compose.yml` + `docker-compose.postgres.yml`. |
| `docker compose build` / démarrage Docker | **NOT TESTED** | Non exécuté dans cette session (pas de modification destructive, volumes préservés). |
| Tests / build / audit Frontend (`npm`) | **BLOCKED** | `node.exe` / `npm` absents du `PATH` Windows et de `C:\Program Files\nodejs\` dans cet environnement. Les tests Vitest (`frontend/src/App.test.tsx`) et le code React/TS sont prêts. |
| PostgreSQL réel (live) | **NOT TESTED** | Configuration prête (`docker-compose.postgres.yml`, `DATABASE_URL`, `DATABASE_SCHEMA` optionnel), non démarré ici. |

---

## 2. Fonctionnalités corrigées et ajoutées

### Phase 1 — Agents & Optimisation CP-SAT
- **`agents/resources/__init__.py`** : correction du bug `validate_proposal` qui rejetait `AgentType.PLANNING` (accepte désormais `{AgentType.PLANNING, AgentType.RESOURCES}` tout en exigeant `feasible=True`, `proposed_schedule is not None` et `validate_allocation(...) == []`).
- **`optimization/scheduler.py`** : identifiant unique `SCHEDULE-OPT-<UUID complet>`, distinction explicite `MODEL_INVALID` (`ScheduleSolverError`) vs `INFEASIBLE` (`InfeasibleScheduleError`) vs `UNKNOWN` (`ScheduleSolverLimitError`, sans présumer systématiquement d'un timeout), validation post-résolution indépendante via `validate_allocation(...)`.
- **`agents/planning/__init__.py`** : capture de `ScheduleSolverError` et validation indépendante du planning produit.
- **Note réel vs mock** : `MockPlanningAgent` renvoie `proposed_schedule=None` (actions abstraites uniquement), alors que `ResourceAgent.validate_proposal` exige un `proposed_schedule` complet.

### Phase 2A — Persistance SQLAlchemy configurable (`backend/`)
- **`backend/config.py`** (nouveau) : `BackendSettings.from_env()` pour `DATABASE_URL` (défaut SQLite local), `DATABASE_SCHEMA` (optionnel, vide par défaut — `mes_erp` non imposé), `BACKEND_PORT` et `CORS_ORIGINS`.
- **`backend/database.py`** : 9 tables propres au périmètre Zakaria (`machines`, `production_orders`, `production_operations`, `production_schedules` avec `version`/`reason`, `negotiation_requests`, `anomaly_alerts`, `proposals`, `decisions`, `audit_entries`), moteur unique réutilisable (`create_db_engine`, `pool_pre_ping=True` pour PostgreSQL), fermeture propre (`engine.dispose()`).
- **`backend/services.py`** : `SQLAlchemyFactoryStore` et `FactoryStore` (mémoire, conservé pour les tests unitaires rapides) partagent la même interface, avec exceptions dédiées (`ScheduleNotFoundError`, `EntityNotFoundError`, `StoreIntegrityError`), transactions explicites, rollback et audit.
- **`backend/app.py`** : schémas Pydantic stricts (`OptimizeScheduleRequest`, `ReplanScheduleRequest` avec validation de fuseau horaire et d'IDs non vides), mapping HTTP (`400`, `404`, `409`, `422`, `500` générique avec logs serveur, `504`), routes ajoutées : `GET /api/machines/{machine_id}`, `GET /api/schedules/current`, `GET /api/negotiations/requests`, `GET /api/audit`.

### Phase 2B — Alembic
- **`alembic.ini`**, **`alembic/env.py`**, **`alembic/script.py.mako`**, **`alembic/versions/0001_initial_backend_tables.py`** (nouveaux) : scoped uniquement à `backend.database.Base.metadata`, compatible SQLite et PostgreSQL (avec `DATABASE_SCHEMA` optionnel). N'inclut aucune table de Hiba ni Houssam.

### Phase 2C — WebSocket temps réel
- `ConnectionManager.broadcast(...)` réellement branché sur toutes les mutations persistées réussies (`machine_updated`, `order_created`, `operation_created`, `schedule_updated`, `replanning_triggered`, `negotiation_requested`, `anomaly_created`, `proposal_created`, `decision_created`). Aucune diffusion en cas d'échec.

### Phase 3 — Frontend React / TypeScript
- **`frontend/src/api.ts`** : client API centralisé typé sur les schémas Pydantic réels.
- **`frontend/src/useFactorySocket.ts`** (nouveau) : hook WebSocket unique avec gestion propre de la reconnexion, du nettoyage des timers et du démontage.
- **`frontend/src/components/GanttChart.tsx`** (nouveau) : **Gantt dynamique** alimenté par les affectations réelles (regroupement par machine, durées, mise en évidence des opérations déplacées après replanification).
- **`frontend/src/App.tsx`** et **`frontend/src/styles.css`** : dashboard complet (KPI, actions d'optimisation et de replanification simulée, machines, ordres, opérations, anomalies, propositions/décisions, états `loading`/`error`/`empty`/`success`).
- **`frontend/src/App.test.tsx`** (nouveau) : tests Vitest pour `GanttChart` (état vide, rendu des barres, mise en évidence post-replanification).

### Phase 5 & 6 — Docker, Prometheus & Grafana
- **`docker-compose.yml`** : ports/URLs configurables, volume persistant `backend_data`, `healthcheck` sur `backend`, `depends_on: condition: service_healthy`.
- **`docker-compose.postgres.yml`** (nouveau) : overlay optionnel pour PostgreSQL 16 local isolé (volume `postgres_data` + `healthcheck`).
- **Prometheus** (`/metrics`) : métriques ajoutées à faible cardinalité (`smart_factory_http_request_duration_seconds`, `smart_factory_api_errors_total`, `smart_factory_optimizations_total`, `smart_factory_replannings_total`, `smart_factory_anomalies_total`, `smart_factory_ws_active_connections`).
- **Grafana** : `monitoring/grafana/provisioning/dashboards/dashboards.yml` et `smart_factory_backend.json` provisionnés sur les vraies métriques.

---

## 3. Instructions de lancement (Windows)

```powershell
# Installer les dépendances Python
.\.venv\Scripts\python.exe -m pip install -e ".[dev,supervision]"

# Lancer les tests Python et lint
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\python.exe -m ruff check .

# Migrations Alembic (base locale SQLite)
.\.venv\Scripts\python.exe -m alembic upgrade head

# Lancer le backend FastAPI
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --reload --port 8000

# Lancer avec Docker Compose (SQLite persistant)
docker compose up --build

# Lancer avec Docker Compose + PostgreSQL local isolé
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build
```

---

## 4. Limitations, dépendances et décisions collectives restantes

- **Node.js / npm** : introuvable dans le `PATH` de cette session Windows — `npm ci`, `npm test`, `npm run build` et `npm audit` doivent être exécutés depuis un terminal où Node 24 est installé (ou via `docker compose build frontend`).
- **Conflits de ports à arbitrer en équipe** :
  - Port `8000` partagé par `backend/app.py` et `ml_service/app.py` (`docs/COOLER_SUPERVISION.md`), alors que la proposition d'intégration l'attribue à l'API Gateway de Hiba.
  - Port `8002` utilisé par le serveur MCP de Hiba, alors que la proposition l'attribue à l'Agent Service de Houssam.
- **Décisions métier toujours ouvertes (non inventées)** : statuts `BUSY` / `DEGRADED`, formule industrielle de `speed_factor != 1.0`, traitement des opérations en cours lors d'une replanification, pondération des priorités CP-SAT, nom définitif du schéma PostgreSQL (`mes_erp` ou autre), authentification des approbations humaines et éventuel bus Kafka.
- **Note Git** : le fichier local `smart_factory.db` a été généré à la racine lors de l'import de `backend/app.py` pendant les tests API (désormais ignoré via `*.db` dans `.gitignore`).

---

## 5. Correction ciblée Docker PostgreSQL (`psycopg`) — 2026-12-25

### Cause racine
- `pyproject.toml` déclarait `sqlalchemy>=2.0,<3` et `alembic>=1.14,<2` sans driver PostgreSQL DBAPI.
- SQLAlchemy 2.1 charge `psycopg` (Psycopg 3) par défaut pour PostgreSQL, provoquant `ModuleNotFoundError: No module named 'psycopg'` au démarrage du conteneur `backend`.
- De plus, `frontend/.dockerignore` était absent (d'où le contexte de build frontend de ~70 Mo), `.dockerignore` racine n'excluait pas `.env*`/`*.db`/`*.sqlite*`/`*.log`/`smart_factory.egg-info`, `.gitignore` n'excluait pas `*.db`, et `docker-compose.postgres.yml` exposait PostgreSQL sur `0.0.0.0` au lieu de `127.0.0.1`.

### Corrections appliquées
| Fichier | Modification | Justification |
|---|---|---|
| `pyproject.toml` | Ajout de `psycopg[binary]>=3.2,<4` dans `dependencies` | Source unique de vérité pour `.venv`, Docker et Alembic (sans duplication ni fallback silencieux). |
| `docker-compose.postgres.yml` | URL explicite `postgresql+psycopg://...` et bind `127.0.0.1:${POSTGRES_PORT:-5432}:5432` | Driver explicite et exposition locale uniquement. |
| `.dockerignore` | Exclusion de `.env`, `.env.*`, `*.db`, `*.sqlite*`, `*.log`, `smart_factory.egg-info`, `**/__pycache__` | Hygiène du contexte Docker backend (contexte réduit à **13,76 Ko**). |
| `frontend/.dockerignore` (nouveau) | Exclusion de `node_modules`, `dist`, `.git`, `.env*`, `*.log`, `*.local` | Réduit fortement le contexte Docker frontend (évite l'envoi des ~70 Mo de `node_modules`). |
| `.gitignore` | Ajout de `*.db` | Empêche le versionnement accidentel de `smart_factory.db`. |

### Résultats des validations exécutées
| Vérification | Statut | Détail |
|---|---|---|
| `pip install -e ".[dev,supervision]"` | **PASS** | `psycopg-3.3.11` et `psycopg-binary-3.3.11` installés dans `.venv`. |
| `pip check` (local `.venv`) | **PASS** | `No broken requirements found.` |
| `ruff check .` | **PASS** | `All checks passed!` |
| `pytest -q -ra` (suite complète) | **PASS** | **`205 passed, 2 skipped, 0 failed`** (`111.59s`). |
| Build Docker `backend` (`smart-factory-validation`) | **PASS** | Contexte `13.76kB`, `psycopg-3.3.11` et `psycopg-binary-3.3.11` installés dans l'image. |
| `import psycopg` + `pip check` dans l'image | **PASS** | `psycopg: 3.3.11` / `No broken requirements found.` |
| Stack Compose isolée (`POSTGRES_PORT=5433`) | **PASS** | `postgres` (healthy, `127.0.0.1:5433->5432`), `backend` (healthy, aucun traceback), `frontend` (up), `prometheus` (up, scrape `/metrics` en `200 OK`), `grafana` (up). |
| Endpoints `/health`, `/docs`, `/metrics` | **PASS** | `/health` → `200 OK` (`{"status":"ok","mode":"local","storage":"sqlalchemy"}`), `/docs` → `200 OK`, `/metrics` expose les métriques Prometheus attendues. |
| Lecture/écriture réelle PostgreSQL 16 | **PASS** | `POST /api/machines` (`PG-CHECK-1`) → `GET /api/machines/PG-CHECK-1` → `psql SELECT` confirme **1 ligne** persistée dans `machines`. |
| Alembic `upgrade head` sur base PG vierge | **PASS** | Exécuté sur base dédiée `smart_factory_alembic_test` : `PostgresqlImpl`, migration `0001_initial_backend_tables` appliquée, 10 tables créées (`alembic_version` + 9 tables métier Zakaria). |
| Build Docker `frontend` après ajout `frontend/.dockerignore` | **NOT TESTED** | Non relancé (demande ciblée sur la reconstruction `backend`). |
| `git diff --check` | **PASS** | 0 erreur de formatage. |

### Stratégie d'initialisation DB & Alembic
- Au démarrage, `SQLAlchemyFactoryStore` exécute `Base.metadata.create_all(self.engine)` (pratique en dev local/SQLite et idempotent si les tables existent déjà).
- Pour une base PostgreSQL vierge gérée par migrations, `alembic upgrade head` crée proprement l'ensemble des 9 tables + `alembic_version` (sans `stamp head`).
- Aucun volume existant n'a été supprimé, PostgreSQL 18 Windows (port `5432`) et les autres projets Docker n'ont pas été touchés.

---

## 6. Corrections finales Lot 1 après démonstration locale — 2026-12-25

### Améliorations réalisées
| Sujet | Fichiers | Détail |
|---|---|---|
| Journal d'audit enrichi | `backend/services.py`, `backend/app.py` | Paramètre optionnel `audit_context` dans `set_current_schedule` (mémoire & SQLAlchemy, sans migration de schéma). Lors d'un `replan`, l'audit enregistre `parent_schedule_id`, `incident_machine_id`, `incident_time_utc`, `completed_operation_ids`, `simulated: true`, `reassigned_operations_count`, `rescheduled_operations_count`, `version` et `total_delay_minutes`. |
| Métriques Prometheus `4xx`/`5xx` | `backend/app.py` | Comptabilisation centralisée dans `track_http_metrics` (y compris `422` FastAPI), sans double comptage et avec labels bornés (`route.path` ou `"unmatched"`). |
| Identifiants bornés de replanification | `optimization/dynamic_replanner.py` | Remplacement du suffixe cumulatif `-REPLANNED` par `SCHEDULE-REPLAN-{uuid4()}`. |
| Isolation des bases de test | `tests/conftest.py` (nouveau) | `DATABASE_URL` redirigé vers un SQLite temporaire dédié avant import de `backend.app`, libéré dans `pytest_sessionfinish`. |
| Script de démonstration reproductible | `examples/zakaria_demo_seed.py` (nouveau) | Script volontaire et idempotent (4 machines `DEMO-M1..M4`, 3 ordres, 9 opérations) via les routes REST existantes. |
| Frontend erreurs / dates / Gantt / simulation | `frontend/src/api.ts`, `frontend/src/components/GanttChart.tsx`, `frontend/src/App.tsx`, `frontend/src/styles.css` | Extraction lisible des erreurs FastAPI (chaîne, tableau `422`, non-JSON, réseau, `5xx` générique), saisie `datetime-local` UTC validée (sans dates codées en dur), avertissement si `now` précède le début du planning, mention explicite du caractère simulé, et Gantt 3 couleurs (inchangée / horaire modifié / réaffectée) avec légende et normalisation des dates. |

### Validations exécutées
| Vérification | Statut | Détail |
|---|---|---|
| `npm.cmd --prefix frontend test -- --run` | **PASS** | **`5 passed (5)`** (Gantt 3 états, normalisation dates, erreurs FastAPI `422`/`500`, conversion `toUtcIso`). |
| `npm.cmd --prefix frontend run build` | **PASS** | `tsc -b && vite build` réussi en `3.06s`. |
| `npm.cmd --prefix frontend audit` & `--omit=dev` | **PASS** | **`0 vulnerabilities`**. |
| `ruff check .` | **PASS** | `All checks passed!` |
| `pip check` | **PASS** | `No broken requirements found.` |
| `docker compose config` (standard & overlay PG) | **PASS** | `COMPOSE_CONFIG_OK` (aucun redémarrage des conteneurs de démo). |
| `pytest -q -ra` (suite complète finale) | **PASS** | **`208 passed, 2 skipped, 0 failed`** (`136.31s`). Ignorés : `tests/test_distributed_e2e.py:361` et `tests/test_live_gemini.py:17`. |

### Commandes PowerShell de déploiement manuel (à exécuter après votre validation)
```powershell
$env:POSTGRES_PORT = "5433"
docker compose -p smart-factory-validation -f docker-compose.yml -f docker-compose.postgres.yml build backend frontend
docker compose -p smart-factory-validation -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
```
