# Phase 10 — Checkpoints et reprise

L'état LangGraph contient l'alerte, les échanges, la négociation et la décision. Un checkpoint ajoute la position d'exécution à ces valeurs. Les enregistrements métier durables d'un futur backend constituent un autre niveau de stockage.

`sqlite_checkpointer` ouvre le stockage local pendant la vie du graphe. `WorkflowRunner.start`, `resume`, `snapshot` et `history` utilisent un UUID de thread. L'appelant doit conserver cet identifiant. Un démarrage avec un thread existant est refusé et seules les étapes en attente peuvent reprendre. Un verrou sérialise les commandes via le même runner. Utilise un runner par processus local et une base dédiée à ce processus.

Les checkpoints désérialisent les modèles et enums partagés via une liste explicite. Les clients et secrets restent hors de l'état. Conserve le fichier SQLite dans un dossier privé. La rétention est manuelle après sauvegarde et arrêt du runner, selon les règles de l'équipe. Une nouvelle base démarre un historique distinct.

SQLite permet de valider le redémarrage sans dépendre du backend. PostgreSQL reste une option d'intégration si un stockage partagé devient nécessaire.

Exécute `python -m pytest -v tests/test_persistence.py`. Observe l'interruption avant planning, la réouverture du fichier et la conservation des identifiants. Pour la soutenance, distingue l'historique de messages d'un checkpoint de reprise.
