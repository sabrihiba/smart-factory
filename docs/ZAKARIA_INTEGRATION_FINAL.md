# Intégration du lot Zakaria — validation finale locale

Date : 26 décembre 2026. Branche locale `develop`, HEAD `409bcf328b5a210b008a4bc8924ca7477e2d572a`. La PR #21 est déjà fusionnée dans ce commit. Aucun commit, push, merge, reset ou changement de branche n'a été effectué. Les modifications locales préexistantes ont été conservées. Aucun fichier `AGENTS.md` applicable n'a été trouvé. La base de démonstration existante n'a pas été modifiée.

## Résumé

Le backend peut publier une proposition de planning extraite d'un checkpoint LangGraph approuvé. La requête HTTP ne contient aucun planning : le pont lit le planning sélectionné auprès du `WorkflowRunner` fiable. La publication vérifie la preuve HMAC, sa validité temporelle, l'identité de la décision et de la proposition, la révision du contexte industriel et la version courante en base. Le planning, la décision et l'audit sont enregistrés dans une transaction. Le même `decision_id` sert de clé d'idempotence. L'événement WebSocket `schedule_updated` est envoyé après la transaction réussie.

Cette capacité est validée localement, y compris sur une base PostgreSQL temporaire isolée. L'assemblage de production avec le flux de Hiba, la source industrielle commune de Houssam et une approbation humaine authentifiée reste à réaliser par l'équipe. Les données UCI ne sont pas présentes localement.

## Fichiers modifiés ou créés

| Fichier | Changement dans le lot |
| --- | --- |
| `backend/approved.py` | Pont vers le checkpoint approuvé : preuve, contexte, références et validation du planning complet, avec rejet des affectations ou opérations dupliquées. |
| `backend/app.py` | `POST /api/schedules/approved` et `GET /api/schedules/current/version`; refus si pont absent; événement WebSocket seulement après création réussie. Les routes de simulation restent disponibles. |
| `backend/services.py` | Publication transactionnelle, version attendue, idempotence et verrouillage des écritures de planning sur PostgreSQL et SQLite, y compris les écritures par la route existante. |
| `tests/test_approved_publication.py` | Tests des refus, du rollback, de la concurrence, de l'idempotence, du WebSocket, du parcours LangGraph réel avec Planning et Resources, du modèle XGBoost avec cycle synthétique et de PostgreSQL isolé sur activation explicite. |
| `docs/ZAKARIA_INTEGRATION_FINAL.md` | Présent bilan. |

`docs/INTEGRATION_AUDIT.md` était déjà non suivi au début de l'intervention et a été préservé. Le nouveau dossier `venv/` est ignoré par Git et contient l'environnement Python 3.11 de validation.

## Contrat de publication et contrôles

La requête `PublishApprovedRequest` porte `thread_id`, `approval_request`, `approval_proof`, `expected_schedule_id` et `expected_version` (`backend/approved.py`). Elle interdit les champs supplémentaires. Le client ne choisit ni les affectations, ni les machines, ni l'identifiant de la proposition. `ApprovedWorkflowBridge.candidate` lit le checkpoint final, exige une décision `APPROVED`, retrouve la proposition sélectionnée et vérifie la preuve par `ApprovalPolicy.verify`. Cette politique exige un signataire autorisé, un HMAC valide et une preuve non expirée (`orchestration/approval.py`). Le pont compare l'audit d'approbation, l'approbateur, les références de décision et d'alerte, la proposition et la révision du contexte encore frais. Si le pont n'est pas injecté, la route retourne 503.

Le planning candidat doit contenir exactement une affectation par opération, avec les mêmes opérations que la base. Les affectations terminées restent identiques. Les opérations en cours au moment de l'incident sont refusées faute de règle partagée. Aucune opération restante ne peut rester sur la machine incidente ni commencer avant l'incident. `validate_allocation` vérifie les contraintes de durée, précédence, compatibilité, état des machines et non-chevauchement pour les opérations restantes. Le contrat conserve les règles actuelles sur `AVAILABLE` et `speed_factor == 1.0`. Il ne présume pas la signification de `BUSY`, `DEGRADED` ou `severity=None`.

`SQLAlchemyFactoryStore.apply_approved_schedule` verrouille les écritures, vérifie l'identifiant et la version du planning courant dans la transaction, et insère le planning, la décision et l'audit corrélant `alert_id`, `decision_id`, `proposal_id` et `parent_schedule_id`. PostgreSQL utilise `pg_advisory_xact_lock`; SQLite utilise `BEGIN IMMEDIATE`. Une répétition de la même décision et du même contenu ne crée aucune nouvelle version ni notification. Une décision réutilisée pour un autre contenu ou une version périmée est refusée. Une défaillance d'audit ou de persistance annule la transaction. Aucune migration supplémentaire n'a été requise.

## Résultats des vérifications

Les commandes Python ci-dessous utilisent explicitement `.\venv\Scripts\python.exe`, créé avec Python 3.11.9 et `-e '.[dev,supervision]'`. L'appel sans élévation à ce lanceur peut échouer dans le bac à sable de l'outil avec « No Python at ... »; les validations Python ont été effectuées avec l'accès nécessaire à l'interpréteur installé. `py -3.11` et l'installation Python 3.11 ont été recherchés; le lanceur de base fonctionne avec cet accès.

| Vérification exécutée | Résultat |
| --- | --- |
| `.\venv\Scripts\python.exe -m pytest tests/test_approved_publication.py -q -ra` | 10 réussis, 1 ignoré. L'ignoré exige `SMART_FACTORY_TEST_POSTGRES_URL`. |
| `.\venv\Scripts\python.exe -m pytest -q -ra` | 218 réussis, 3 ignorés en 116,99 s. Raisons détaillées ci-dessous. |
| `.\venv\Scripts\python.exe -m ruff check .` | Réussi après les dernières retouches : `All checks passed!` |
| `.\venv\Scripts\python.exe -m pip check` | Réussi : `No broken requirements found.` |
| `npm.cmd --prefix frontend test` | 5 tests réussis. |
| `npm.cmd --prefix frontend run build` | Réussi : TypeScript et Vite. |
| `npm.cmd --prefix frontend audit` | Réussi : 0 vulnérabilité signalée. |
| `docker compose config --quiet` | Code de sortie 0. |
| `docker compose -f docker-compose.yml -f docker-compose.postgres.yml config --quiet` | Code de sortie 0. |
| `git diff --check` | Réussi. |

La suite Python standard ignore le test PostgreSQL lorsque l'URL de base isolée n'est pas fournie, le scénario distribué avec des agents/services distants encore indisponibles et le scénario Gemini soumis à une option explicite. Les résultats historiques de la PR #21 (`208 passed, 2 skipped`) ne sont pas présentés comme résultats de cette validation.

### PostgreSQL et Alembic isolés

Docker Engine était accessible avec l'autorisation nécessaire. Le port 5433 était libre. Un projet Compose distinct `sf-zakaria-0008b966` a lancé uniquement le service `postgres`, avec un volume créé pour cette validation. Deux bases dédiées distinctes ont servi aux essais SQL et à Alembic; une troisième base dédiée a servi à la dernière exécution des tests PostgreSQL. `alembic upgrade head` a réussi, et la version obtenue est `0001_initial_backend_tables`. Les tests PostgreSQL opt-in ont donné **9 réussis en 8,04 s** sur cette troisième base. Ils couvrent publication, preuve refusée, version périmée, nouvelle tentative idempotente, WebSocket et réouverture du store avec planning et version persistés. Le projet et son volume de validation ont été laissés en place; aucune base ou aucun volume préexistant n'a été supprimé ou modifié.

Ces essais utilisent une base de validation et le client ASGI; ils ne constituent pas un essai navigateur avec conteneur backend redémarré. La persistance a été contrôlée par fermeture et réouverture de `SQLAlchemyFactoryStore`, pas par redémarrage d'un processus backend. Le rafraîchissement visuel du Gantt sur navigateur avec un planning réellement approuvé reste à vérifier collectivement.

## Agents, planning et interface

Un test local exécute le graphe avec les vrais `PlanningAgent` et `ResourceAgent`, un `ReactiveCoordinatorAgent` et un `MockSupervisionAgent`; il confirme la création des deux propositions et la sélection de `REALLOCATE`. Un autre test utilise le vrai `WorkflowRunner`, `ApprovalPolicy`, le checkpoint LangGraph et ces deux agents Zakaria, puis publie via l'API après une attestation émise par la politique de test pour une identité autorisée. Ce test démontre le contrat technique local; il ne se substitue pas à une approbation humaine de production. Un cycle entièrement synthétique de zéros teste le vrai `CoolerPredictor` XGBoost et `CoolerSupervisionAgent`. Il ne représente pas une mesure UCI réelle.

Le `PlanningAgent` émet `RESCHEDULE` et le `ResourceAgent` émet `REALLOCATE`. L'arbitre actuel n'accepte dans son classement que `REALLOCATE` (`negotiation/arbitration.py:73`), donc le vrai planning CP-SAT ne peut pas encore être sélectionné par ce parcours. `ResourceAgent` ne déplace actuellement qu'une opération; le pont de publication rejette un planning incomplet ou contradictoire. La route de replanification dynamique existante préserve les opérations terminées et refuse les opérations en cours; la publication impose le même refus prudent. Les tests existants du Gantt vérifient les catégories inchangée, décalée et réaffectée. `frontend/src/App.tsx` lit les plannings et réagit à `schedule_updated`; le nouveau endpoint publie ce même événement après commit.

`data/raw/` et `data/processed/` ne contiennent pas les fichiers UCI requis. Le rejeu SimPy à partir des mesures physiques réelles, l'association entre une machine hydraulique UCI et une machine de production, et le scénario industriel complet n'ont donc pas été exécutés. Les ordres, opérations, dates et machines des tests locaux sont des données fictives.

## Tâches restantes et décisions collectives

| Responsable | Tâche | Critère d'acceptation |
| --- | --- | --- |
| Hiba | Injecter le `WorkflowRunner` et l'`ApprovalPolicy` fiables dans `ApprovedWorkflowBridge`, puis appeler la publication après reprise approuvée. Définir l'authentification de l'appel et la réaction si l'écriture échoue après `ExecutionGate.claim`. | Un scénario réel approuvé enregistre une seule version; un refus ou une preuve expirée n'écrit rien. |
| Hiba et Zakaria | Décider du contrat `RESCHEDULE` dans l'arbitre et de la validation des plannings complets, puis couvrir l'arbitrage avec les deux vrais agents. | Une proposition CP-SAT valide peut être choisie sans contourner les contrôles de décision. |
| Houssam | Fournir les cycles UCI autorisés, le lien entre capteurs et identifiants de machines de production et l'instantané de contexte frais correspondant. | Une alerte dérivée d'un vrai cycle est reliée à un ordre, des opérations et un planning de même révision. |
| Équipe | Définir les règles `BUSY`, `DEGRADED`, `severity=None`, `speed_factor`, opérations en cours, priorités CP-SAT et source de vérité du contexte. | Les règles sont documentées et testées sur plusieurs opérations. |
| Zakaria avec l'équipe | Faire l'essai navigateur sur une pile intégrée avec PostgreSQL, WebSocket et les trois catégories du Gantt, puis un essai après redémarrage réel du backend. | Le planning approuvé persiste et apparaît dans le Gantt sans rechargement manuel; le refus ne change pas l'écran ni la base. |

## Démonstration proposée

1. Démarrer une pile de démonstration sur une base dédiée, appliquer `alembic upgrade head` et créer un planning initial. Garder le serveur backend, le navigateur et le WebSocket ouverts.
2. Injecter un `IndustrialContextProvider` partagé, le vrai `WorkflowRunner` et `ApprovalPolicy` dans `ApprovedWorkflowBridge`. Relever `schedule_id` et `version` avec `GET /api/schedules/current/version`.
3. Rejouer un cycle UCI autorisé avec SimPy, produire l'alerte XGBoost, obtenir des propositions des vrais agents, arbitrer puis demander l'approbation à un acteur authentifié.
4. Après la reprise approuvée, appeler `POST /api/schedules/approved` avec le `thread_id`, la demande, la preuve et la version relevée. Vérifier audit, version suivante, événement `schedule_updated` et les catégories du Gantt.
5. Répéter l'appel, puis essayer preuve invalide et version périmée. Confirmer l'absence de doublon et d'écriture refusée. Redémarrer le backend et vérifier que le planning approuvé reste courant.

La procédure complète ci-dessus est **préparée, pas exécutée** : le raccordement de production et les données UCI manquent encore. Une interruption entre commit SQL et diffusion WebSocket peut perdre l'événement; le client peut alors retrouver l'état en rechargeant les plannings. Un outbox durable demanderait une décision d'architecture collective.
    