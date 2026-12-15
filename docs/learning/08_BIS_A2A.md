# Phase 8 bis — A2A

La couche de phase 8 vérifie les identifiants métier. L'adaptateur A2A ajoute la découverte HTTP et le transport JSON-RPC 0.3 via le SDK officiel. Chaque carte annonce une compétence et un point d'accès de même origine. Le client attend une réponse directe ou interroge une tâche jusqu'à son état terminal, sous un délai global.

Les paramètres `base_url`, `timeout` et `poll_interval` configurent le client injecté dans le graphe. HTTP est réservé à localhost. Les déploiements distants nécessitent HTTPS et une politique d'authentification d'équipe.

| Agent | Compétence | Entrée `input` | Sortie `output` |
|---|---|---|---|
| Supervision | `analyze-reading` | `reading` au format SensorReading | AnomalyAlert |
| Planning et ressources | `propose-adaptation` | `message` AgentMessage et `context` du workflow | AgentMessage PROPOSAL corrélé |
| Ressources | `validate-proposal` | Proposition, machines, opérations et planning | Objet `accepted` booléen |

Un DataPart contient `skill` et `input`. Un DataPart de réponse, directement ou dans un artefact de tâche terminée, contient `reply_to` égal au message A2A envoyé et `output`. La proposition préserve aussi les identifiants de négociation, demande et tour. Le service existant refuse les réponses mal corrélées et les doublons.

Démonstration et exercice `python -m pytest -v tests/test_a2a.py`. Observe la différence entre l'identifiant de tâche A2A et l'identifiant métier d'une demande. Les tests emploient un transport HTTP simulé et les composants métier de démonstration.

[Spécification A2A 0.3](https://a2a-protocol.org/v0.3.0/specification/) · [SDK Python officiel](https://github.com/a2aproject/a2a-python)
