# Guide d'apprentissage — périmètre Zakaria

## Objectif

Ce guide décrit les moteurs d'optimisation du depot Smart Factory.
Les fonctionnalités sont applicables à des données fictives ou simulées ;
elles ne pilotent aucune machine réelle.

## OR-Tools CP-SAT

OR-Tools est utilisé pour résoudre des problèmes combinatoires avec des
variables entières. Le modèle actuel décide de :

- l'heure de debut de chaque operation ;
- la machine affectee ;
- le retard maximum et le retard total par commande.

Les contraintes dures actuelles sont la compatibilite operation-machine,
la disponibilité, l'affectation unique, le non-chevauchement, la
precedence et les échéances.

## Planning

`optimization/scheduler.py` fournit `create_schedule()`. Une durée non
entiere est refusée en version 1. Le statut CP-SAT peut être optimal ou
feasible. Une solution infaisable provoque `InfeasibleScheduleError`.
Toute autre absence de solution, notamment une limite de temps,
provoque `ScheduleSolverLimitError`.

La priorite des commandes n'est pas encore integrée. Tant que les règles
industrielles ne sont pas confirmees, toutes les commandes ont le même
poids dans l'objectif.

## Allocation

`optimization/resource_allocator.py` valide les affectations et peut
réaffecter une operation vers une machine compatible sans déplacer son
horaire. Cette stratégie est locale : elle ne garantit pas un replanning
global optimal.

## Replanification dynamique

`optimization/dynamic_replanner.py` conserve les operations déclarees
terminées, exclut la machine incidente et recalcule les operations
restantes avec le moteur CP-SAT. Les operations dont l'execution a déjà
commence sont refusees dans cette version ; l'arret ou le transfert
nécessite une politique et une validation humaine.

## PlanningAgent

`agents/planning/` fournit une implementation locale conforme au
contrat partagé `PlanningAgentInterface`. Elle utilise `create_schedule`
et retourne un objet `Proposal`. Elle ne modifie jamais directement le
planning ni une machine.

## ResourceAgent

`agents/resources/` fournit une implementation locale conforme à
`ResourceAgentInterface`. Elle recherche une autre machine compatible,
valide le planning candidat et peut retourner une proposition ou une
impossibilité argumentée. Elle ne contacte aucun coordinateur distant.

## Backend local

`backend/app.py` expose les machines, commandes, opérations, plannings,
anomalies, négociations, propositions et décisions en mémoire. Il fournit
également `/health`, `/metrics` et un WebSocket `/ws/events`. Ces données
sont locales et ne sont pas des mesures industrielles réelles.

## Persistance locale

`backend/database.py` utilise SQLAlchemy avec SQLite pour les tests et le
développement local. Un PostgreSQL réel peut être ajouté ultérieurement
via `DATABASE_URL`, sans modifier les moteurs métier.

## Frontend

`frontend/` est une application Vite, React et TypeScript. Elle lit
l'API locale, affiche les états loading, erreur et empty, et reconnecte
le WebSocket. Si l'API est indisponible, elle affiche explicitement des
données fictives locales.

## Hypothèses provisoires

- `AVAILABLE` seulement pour une machine admissible.
- `speed_factor == 1.0` seulement.
- Durées entières en minutes.
- Fuseaux horaires obligatoires et conversion UTC.
- Priorités sans pondération jusqu'a validation.

## Tests

Depuis la racine du projet :

```powershell
& .\.venv\Scripts\python.exe -m pytest tests/test_scheduler.py tests/test_resource_allocator.py tests/test_dynamic_replanner.py -q
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\python.exe -m ruff check .
```

Les tests utilisent uniquement des données fictives.
