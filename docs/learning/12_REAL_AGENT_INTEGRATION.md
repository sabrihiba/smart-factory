# Phase 12 — Intégration des agents métier

**BLOCKED BY EXTERNAL DEPENDENCY pour les agents réels.** Les répertoires de supervision, planning, ressources, simulation, inférence et backend accessibles contiennent des fichiers d'initialisation vides. Aucun endpoint A2A métier ni fournisseur industriel faisant autorité ne figure dans la configuration du dépôt. Le point d'assemblage du coordinateur est testé avec les mocks existants.

`open_runtime` lit un instantané via `IndustrialContextProvider.snapshot()`, vérifie sa fraîcheur et lit la dernière mesure de la machine. Il assemble les agents Python injectés ou leurs adaptateurs distants. Le client MCP utilise la même révision attendue. Le serveur MCP local peut être construit avec `create_mcp_server(provider)` en lui passant cette même source. La politique d'approbation reçoit également ce fournisseur pour revalider la proposition au moment de la reprise.

- Houssam fournit une implémentation de `analyze(SensorReading) -> AnomalyAlert` ou le skill A2A `analyze-reading`. Le fournisseur doit publier des instantanés cohérents avec leurs identifiants, des dates UTC et une heure de capture réelle. Le simulateur conserve son interface et sa responsabilité d'exécuter une éventuelle réservation.
- Zakaria fournit `propose(...)` pour planning et ressources et `validate_proposal(...)` pour ressources. Les skills attendus sont `propose-adaptation` et `validate-proposal`. L'interface d'approbation consomme une identité provenant de son backend authentifié.
- Les paramètres facultatifs `A2A_SUPERVISION_URL`, `A2A_PLANNING_URL` et `A2A_RESOURCES_URL` désignent les origines A2A. Une URL explicite sélectionne l'adaptateur distant. Sinon, l'agent local doit être fourni par injection. Voir le [contrat A2A](08_BIS_A2A.md).

Démonstration locale explicite avec les trois mocks et SQLite.

```powershell
.\.venv\Scripts\python.exe -m examples.agentic_demo --database demo-workflow.sqlite3 --response approve
```

Le scénario affiche une décision en attente, l'approbation simulée et une réservation. Pour la soutenance, remplace une dépendance locale par un adaptateur A2A dans un test et repère les modèles métier réutilisés.
