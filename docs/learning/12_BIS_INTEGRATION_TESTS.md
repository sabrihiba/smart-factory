# Phase 12 bis — Tests d'intégration du système agentique

## Pourquoi plusieurs niveaux

Un test unitaire situe une erreur dans le contrat, un calcul ou une politique. Un test d'intégration fait circuler un vrai message entre des composants. Un test de bout en bout suit le parcours complet depuis l'état initial jusqu'au statut de la décision.

| Niveau | Tests | Données et transports |
|---|---|---|
| Contrats et politiques | `test_communication.py`, `test_negotiation.py`, `test_approval.py` | Modèles partagés, politiques déterministes et mocks locaux. |
| Intégration MCP | `test_mcp_sessions.py`, `test_mcp_integration.py`, `test_mcp_agent.py` | Serveur local réel en stdio et Streamable HTTP, reconnexion, délais, refus d'outils et données incohérentes. |
| Intégration A2A | `test_a2a.py` et serveur de `test_distributed_e2e.py` | SDK 0.3.26, cartes et compétences, JSON-RPC, tâches et artefacts, corrélation, doublons et indisponibilité. |
| Orchestration et reprise | `test_async_orchestration.py` et `test_persistence.py` | Scénarios NORMAL, WARNING et CRITICAL, délais, repli, SQLite et restauration des threads. |
| Bout en bout | `test_distributed_e2e.py` | HTTP loopback pour les trois mocks A2A, serveur MCP local, modèle Gemini simulé, arbitrage, SQLite et reprise humaine. |
| Contrôle externe facultatif | `test_live_gemini.py` | Gemini réel avec configuration explicite. |
 
Le serveur A2A de test utilise un port éphémère, valide les requêtes via les modèles officiels et appelle les mocks existants. Il est arrêté en fin de test. Les tests de bout en bout démontrent l'approbation et le rejet après redémarrage, le repli avec un artefact non corrélé ou un Gemini en panne, et la conservation de la protection quand le serveur MCP est indisponible.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\python.exe -m pytest -v tests/test_distributed_e2e.py
```

Le test Gemini réel est désactivé par défaut. Pour l'exécuter avec ton environnement Gemini déjà configuré, utilise une session PowerShell dédiée.

```powershell
$env:SMART_FACTORY_LIVE_GEMINI = "1"
.\.venv\Scripts\python.exe -m pytest -v tests/test_live_gemini.py
```

Le scénario avec les agents réels reste explicitement ignoré en attendant les intégrations de l'équipe. Pour la soutenance, montre comment un artefact mal corrélé est refusé tout en laissant l'agent ressources fournir une proposition indépendante.
