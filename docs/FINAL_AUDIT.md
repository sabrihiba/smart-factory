# Rapport d'audit technique final — Smart Factory

Date : 2026-12-25
Branche : `feature/smart-factory-finalization` (HEAD `46043e0`, arbre de travail propre)
Périmètre audité : Planning Agent, Resource Agent, optimisation OR-Tools, replanification dynamique, Backend FastAPI, persistance SQLAlchemy/PostgreSQL, WebSocket, Frontend React/TypeScript, A2A/MCP, Prometheus/Grafana, Docker, tests.

---

## 1. Résumé exécutif

Le dépôt est un projet collaboratif avancé regroupant trois lots :
- **Hiba (Coordinator / LangGraph / MCP / A2A)** : implémenté et testé selon la doc (PR #13–#19), non modifiable sans problème d'intégration avéré.
- **Houssam (Supervision / Cooler XGBoost / ML service)** : implémenté dans `agents/supervision/cooler.py`, `models/`, `ml_service/app.py`, `simulation/`.
- **Zakaria (Planning / Resource / Optimisation / Backend / Frontend / Monitoring / Infra)** : les moteurs OR-Tools CP-SAT, l'allocateur et la replanification sont solides et testés localement (**56/56 tests passent**), mais plusieurs écarts critiques empêchent la finalisation bout-en-bout (bug dans `ResourceAgent.validate_proposal`, Backend 100% en mémoire, WebSocket silencieux, Frontend minimal avec Gantt statique fictif, PostgreSQL et dashboards Grafana absents, dépendances de `.venv` désynchronisées avec `pyproject.toml`).

### Vérifications exécutées

| Commande | Résultat | Détail |
|---|---|---|
| `pytest -q -ra` (suite complète) | **FAIL (collection)** | 17 erreurs d'import dans `.venv` (`langgraph`, `langchain_core`, `mcp`, `a2a-sdk`, `aiosqlite` absents de `.venv` malgré leur présence dans `pyproject.toml`) + 1 skipped (`xgboost` absent). |
| `pytest` (périmètre Zakaria, 9 fichiers) | **PASS** | `56 passed, 1 warning in 4.81s` (`test_scheduler`, `test_resource_allocator`, `test_dynamic_replanner`, `test_planning_resource_agents`, `test_backend_api`, `test_local_database`, `test_contracts`, `test_config`, `test_mock_agents`). |
| `ruff check .` | **PASS** | `All checks passed!` |
| `pip check` | **PASS** | `No broken requirements found.` |
| `npm --prefix frontend run build` | **BLOCKED** | `npm` introuvable dans le `PATH` du shell courant. |

---

## 2. Documents consultés

| Document | Présence | Constat |
|---|---|---|
| `README.md` | Présent | Cohérent globalement ; indique `.venv` + Docker Compose. |
| `docs/ZAKARIA_PROGRESS.md` | Présent | Honnête sur les limites (in-memory, SQLite local, mocks), mais antérieur à l'audit détaillé du bug `validate_proposal` et de la non-diffusion WebSocket. |
| `docs/ZAKARIA_GUIDE.md` | Présent | Cohérent avec l'implémentation actuelle. |
| `docs/ZAKARIA_INTEGRATION.md` | Présent | Rappelle la séparation des périmètres Zakaria / Hiba / Houssam. |
| `docs/IMPLEMENTATION_PROGRESS.md` | Présent | État des phases 8 bis à 12 bis (Hiba). |
| `docs/AGENTIC_AI_IMPLEMENTATION_REPORT.md` | Présent | Détaille le flux LangGraph + MCP + A2A + approbation humaine. |
| `docs/ARCHITECTURE.md` | Présent | Architecture globale et principes de sécurité. |
| `docs/CONTRACTS.md` | Présent | Contrats partagés (`shared/schemas/`, `shared/interfaces.py`). |
| `docs/COOLER_SUPERVISION.md` | Présent | Note importante : `ml_service/app.py` utilise le port `8000` par défaut (même port que `backend/app.py`). |
| `docs/learning/12_REAL_AGENT_INTEGRATION.md` | Présent | Spécifie les skills A2A attendus par Hiba : `propose-adaptation` et `validate-proposal`. |

---

## 3. Matrice d'audit détaillée

Statuts utilisés : `DONE`, `PARTIAL`, `MISSING`, `BLOCKED`, `NEEDS VALIDATION`.

| # | Fonctionnalité | Fichiers concernés | Statut | Problème constaté / Écart vs doc | Risque | Action recommandée | Priorité |
|---|---|---|---|---|---|---|---|
| 1 | **Bug de validation croisée dans `ResourceAgent.validate_proposal`** | `agents/resources/__init__.py` (L108) | **PARTIAL** | `if proposal.agent != AgentType.RESOURCES or not proposal.feasible: return False` rejette **toutes** les propositions du `PlanningAgent` (`AgentType.PLANNING`). Or l'orchestration LangGraph appelle `validate_proposal` sur les propositions des deux agents. | **Bloquant pour l'intégration multi-agents** | Retirer la restriction `proposal.agent != AgentType.RESOURCES` (ou accepter `PLANNING` et `RESOURCES`) et vérifier aussi la cohérence de `proposed_schedule` / `actions`. Ajouter un test unitaire dédié. | **Critique (P0)** |
| 2 | **Environnement Python `.venv` désynchronisé** | `pyproject.toml`, `.venv/` | **BLOCKED** | Les dépendances ajoutées par Hiba (`langgraph`, `langchain-core`, `mcp`, `a2a-sdk`, `aiosqlite`, etc.) ne sont pas installées dans `.venv`. `xgboost` (extra `supervision`) est également absent. | Impossible d'exécuter la suite complète des tests (`pytest`). | Réinstaller `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"` (et confirmer si `[supervision]` est souhaité). | **Critique (P0)** |
| 3 | **Persistance Backend in-memory uniquement** | `backend/app.py`, `backend/services.py`, `backend/database.py` | **PARTIAL** | `backend/app.py` utilise `store = FactoryStore()` (dictionnaires Python en mémoire). `backend/database.py` (SQLAlchemy) n'est **jamais importé ni appelé** par l'API. Les données sont perdues à chaque redémarrage. | Perte totale des données ; incohérent avec `DATABASE_URL` dans `docker-compose.yml`. | Brancher un repository SQLAlchemy (`DATABASE_URL`, SQLite par défaut en local/test, PostgreSQL en Compose) sur `FactoryStore` / services métier, en ajoutant les tables manquantes (`negotiation_requests`, `alerts`, `proposals`, `decisions`). | **Critique (P0)** |
| 4 | **Gestion des erreurs & validation HTTP dans FastAPI** | `backend/app.py` | **PARTIAL** | `/api/schedules/optimize` et `/api/incidents/replan` acceptent `dict[str, Any]` brut (pas de schémas Pydantic). Aucun gestionnaire d'exceptions pour `ValueError`, `KeyError`, `InfeasibleScheduleError`, `ScheduleSolverLimitError` → erreurs HTTP `500` brutes au lieu de `400`/`404`/`409`/`422`/`504`. | Erreurs opaques et fragilité de l'API. | Définir des schémas Pydantic d'entrée (`OptimizeScheduleRequest`, `ReplanRequest`) et des `HTTPException` / exception handlers explicites. Ajouter `GET /api/schedules/current`, `GET /api/machines/{machine_id}`, `GET /api/negotiations/requests`. | **Critique (P0)** |
| 5 | **Diffusion WebSocket inactive** | `backend/app.py` (L63–86, L209–216) | **PARTIAL** | `connections.broadcast(...)` n'est **jamais appelé** dans aucune route de mutation. Le client `/ws/events` se connecte mais ne reçoit aucun événement métier. | Le temps réel ne fonctionne pas malgré la présence de `ConnectionManager`. | Diffuser des événements structurés (`machine_updated`, `order_created`, `operation_created`, `schedule_updated`, `anomaly_created`, `proposal_created`, `decision_created`, `replanning_triggered`) lors des mutations. | **Élevée (P1)** |
| 6 | **Moteur OR-Tools CP-SAT (`create_schedule`)** | `optimization/scheduler.py` | **DONE** (avec améliorations mineures) | Utilise réellement OR-Tools CP-SAT avec compatibilité machine/type, disponibilité (`AVAILABLE` et `speed_factor == 1.0`), affectation unique, `AddNoOverlap`, précédence par séquence, calcul des retards et objectif `Minimize(sum(delays))`. **Points à améliorer** : `schedule_id="SCHEDULE-OPT-001"` codé en dur ; `MODEL_INVALID`/`UNKNOWN` regroupés dans `ScheduleSolverLimitError` avec un message trompeur de limite de temps ; pas de validation indépendante après résolution. | Faible à moyen (collisions d'IDs en persistance DB !). | Générer un `schedule_id` unique (ex. UUID/horodatage), distinguer `MODEL_INVALID`/`UNKNOWN` de `TIME_LIMIT`, appeler `validate_allocation(...)` avant de retourner le planning, ajouter un test de `TIME_LIMIT`. | **Élevée (P1)** |
| 7 | **Allocateur de ressources (`validate_allocation`, `reallocate_operation`)** | `optimization/resource_allocator.py` | **DONE** | Vérifie IDs dupliqués, existence machine/opération, cohérence commande, disponibilité, vitesse `1.0`, compatibilité bidirectionnelle, durée exacte, unicité d'affectation, chevauchements et précédence. Testé. | Faible. | Compléter les cas limites (`ResourceAgent` sur machine inexistante, conflit temporel, données invalides). | **Moyenne (P2)** |
| 8 | **PlanningAgent** | `agents/planning/__init__.py` | **PARTIAL** | Conforme à `PlanningAgentInterface` mais : (1) ignore `request.machine_id` et `current_schedule` (ne réplanifie pas autour de la machine incidente) ; (2) ne valide pas indépendamment le planning généré via `validate_allocation`. | Propositions potentiellement incohérentes lors d'un incident sur `request.machine_id`. | Valider le planning produit avec `validate_allocation` et clarifier la politique d'utilisation de `request.machine_id` (ex. exclusion de la machine incidente via `replan_after_incident` ou règle métier documentée). | **Élevée (P1)** |
| 9 | **Replanification dynamique** | `optimization/dynamic_replanner.py` | **DONE** (versioning à compléter) | Conserve les opérations terminées, refuse les opérations en cours (politique prudente v1), marque la machine incidente `UNAVAILABLE` sans muter les objets d'origine, recalcule les restantes avec CP-SAT, valide le résultat et la fusion globale (conflits, précédence, retards). | Moyen : `schedule_id` devient `...-REPLANNED-REPLANNED` à chaque itération et ne trace pas l'événement déclencheur ni la raison. | Introduire un versioning propre (ex. identifiant unique / version incrémentale et traçabilité de l'incident en base lors de l'appel API). | **Élevée (P1)** |
| 10 | **Migrations Alembic** | `pyproject.toml`, racine du projet | **MISSING** | `alembic` est déclaré dans `pyproject.toml`, mais aucun `alembic.ini` ni dossier `alembic/` n'existe dans le dépôt. | Pas de migrations reproductibles pour PostgreSQL. | Initialiser Alembic connecté à `backend.database.Base.metadata` avec une migration initiale. | **Élevée (P1)** |
| 11 | **Frontend React / TypeScript (API, Dashboard, Gantt, WS)** | `frontend/src/api.ts`, `frontend/src/App.tsx`, `frontend/src/styles.css` | **PARTIAL** | L'app ne consomme **que** `GET /api/machines`. Le Gantt est un bloc **HTML statique fictif** (`OP locale fictive`). Le callback WebSocket est `() => undefined` et `onclose` recrée la socket même après démontage (fuite). Aucune vue pour ordres, opérations, planning réel, anomalies, propositions, décisions ou replanification. | Ne répond pas aux objectifs fonctionnels du dashboard. | Étendre `api.ts` (tous les endpoints + types alignés sur les schémas Pydantic), construire un vrai Gantt dynamique basé sur `/api/schedules`, ajouter les sections ordres/opérations/anomalies/propositions/décisions/actions d'optimisation et replanification, corriger le hook WebSocket avec reconnexion propre et nettoyage. | **Élevée (P1)** |
| 12 | **Adaptateurs / serveurs A2A & MCP pour Zakaria** | `agents/planning/`, `agents/resources/`, `integrations/a2a/`, `integrations/mcp/` | **PARTIAL** | Côté Hiba, les clients/adaptateurs A2A (`propose-adaptation`, `validate-proposal`) et le serveur MCP existent déjà. Côté Zakaria, les agents exposent uniquement les interfaces Python locales (`PlanningAgent`, `ResourceAgent`) ; aucun serveur/endpoint A2A exposant les vrais agents n'est branché. | `orchestration/runtime.py` ne peut pas contacter Zakaria en mode distant A2A sans adaptateur serveur. | Préparer des tests contractuels vérifiant la compatibilité entre `PlanningAgent` / `ResourceAgent` et `RemotePlanningAgent` / `RemoteResourceAgent` (sans modifier le code de Hiba). | **Moyenne (P2)** |
| 13 | **Monitoring Prometheus** | `backend/app.py`, `monitoring/prometheus.yml` | **PARTIAL** | `/metrics` expose uniquement `smart_factory_api_requests_total` et `smart_factory_optimization_seconds`. Manquent des métriques utiles et réellement mesurables : durée/statuts HTTP, erreurs d'optimisation, nombre de replanifications, nombre d'anomalies. | Visibilité partielle sur la santé et l'optimisation. | Ajouter des compteurs Prometheus mesurables (erreurs d'optimisation, replanifications, anomalies créées) sans inventer de métriques fictives. | **Moyenne (P2)** |
| 14 | **Grafana (dashboards)** | `monitoring/grafana/provisioning/` | **MISSING** | Seule la datasource Prometheus est provisionnée (`datasource.yml`). Aucun dashboard JSON ni `dashboards.yml` n'est présent. | Grafana démarre vide sans tableau de bord. | Ajouter le provisioning `dashboards.yml` et un dashboard JSON simple connecté aux métriques réelles de `/metrics`. | **Moyenne (P2)** |
| 15 | **Docker Compose & PostgreSQL** | `docker-compose.yml`, `Dockerfile`, `frontend/Dockerfile` | **MISSING / PARTIAL** | `docker-compose.yml` ne définit **pas de service PostgreSQL**, pas de `volumes` nommés, pas de `healthcheck`s. `backend` pointe vers `sqlite:///./smart_factory.db`. Conflit potentiel de port documenté entre `backend/app.py` (`8000`) et `ml_service/app.py` (`8000`). | Pas de persistance PostgreSQL réelle en conteneur ; démarrage sans vérification de santé. | Ajouter un service `postgres` (volume persistant, healthcheck), `healthcheck` sur `backend`, `depends_on: condition: service_healthy`, documenter les ports séparés (`backend:8000`, `ml_service:8001` recommandé). Ne pas supprimer de volumes existants. | **Élevée (P1)** |
| 16 | **Tests Frontend & E2E** | `frontend/package.json`, `tests/` | **PARTIAL** | `vitest` est installé dans `frontend/package.json` mais aucun fichier de test frontend n'est présent. `npm` n'est pas dans le `PATH` du shell actuel. `tests/test_backend_api.py` ne couvre que `/health`, `/metrics` et `GET/POST /api/machines`. | Faible couverture API (optimize, replan, erreurs, WS, persistance). | Enrichir `tests/test_backend_api.py` (CRUD complet, optimize, replan, erreurs HTTP, WebSocket), `tests/test_planning_resource_agents.py`, `tests/test_scheduler.py`, et ajouter des tests de contrats A2A/persistance. | **Moyenne (P2)** |

---

## 4. Points à valider avec l'équipe (décisions métier non documentées)

Ne seront **pas** inventés sans validation :
1. Politique d'utilisation des machines en statut `BUSY` ou `DEGRADED`.
2. Formule industrielle du `speed_factor != 1.0` sur les durées d'opérations.
3. Politique d'interruption ou de transfert des opérations déjà en cours lors d'une replanification.
4. Pondération des priorités de commandes (`LOW`, `NORMAL`, `HIGH`, `CRITICAL`) dans la fonction objectif CP-SAT.
5. Convention de port entre `backend/app.py` (port `8000`) et `ml_service/app.py` (port `8000` dans `docs/COOLER_SUPERVISION.md`).
6. Authentification / identité de service pour l'approbation humaine consommée par le coordinateur (Hiba).

---

## 5. Plan d'action priorisé recommandé (attente de validation)

1. **P0 — Corrections critiques** :
   - Corriger le bug `ResourceAgent.validate_proposal` (`agents/resources/__init__.py`).
   - Corriger `optimization/scheduler.py` (`schedule_id` unique, distinction `MODEL_INVALID`/`UNKNOWN`/`TIME_LIMIT`, validation indépendante) et `PlanningAgent`.
   - Réinstaller les dépendances manquantes dans `.venv` (`pip install -e ".[dev]"`).
2. **P0/P1 — Backend, persistance SQLAlchemy/PostgreSQL, Alembic et WebSocket** :
   - Remplacer le stockage mémoire par une couche repository SQLAlchemy (`DATABASE_URL`, SQLite pour tests/local, PostgreSQL pour Docker).
   - Ajouter les schémas Pydantic de requête et les gestionnaires d'erreurs HTTP explicites.
   - Diffuser les événements métier réels via `ConnectionManager.broadcast`.
   - Initialiser Alembic avec une migration initiale.
3. **P1 — Frontend React / TypeScript** :
   - Compléter `api.ts` et aligner les types avec `shared/schemas/`.
   - Construire le dashboard complet avec un **vrai Gantt dynamique**, suivi machines/ordres/opérations/anomalies/propositions/décisions, formulaires de génération de planning et replanification, et WebSocket temps réel propre.
4. **P1/P2 — Infrastructure & Monitoring** :
   - Ajouter PostgreSQL (volume persistant + healthchecks) dans `docker-compose.yml`.
   - Enrichir les métriques Prometheus réelles et provisionner un dashboard Grafana.
5. **P2 — Tests & Documentation** :
   - Compléter les tests unitaires, API, WebSocket, persistance et contrats A2A (sans modifier le code de Hiba ni Houssam).
   - Mettre à jour `docs/ZAKARIA_PROGRESS.md` et `README.md` après vérification effective.
