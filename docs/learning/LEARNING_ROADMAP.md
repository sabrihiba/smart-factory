# Parcours d'apprentissage Smart Factory

| Ordre | À lire | À pratiquer |
|---|---|---|
| 1. Contrats | `shared/enums.py`, `shared/schemas/alerts.py`, `shared/schemas/decisions.py`, puis `shared/interfaces.py` | Suivre un `SensorReading` jusqu'à une `Decision` et retrouver les identifiants. |
| 2. Politique de décision | `agents/coordinator/reactive_agent.py` et `tests/test_reactive_agent.py` | Comparer les trois scénarios et les exigences d'approbation. |
| 3. Analyse et outils | `llm_client.py`, `prompts.py`, `schemas.py`, puis `tools.py` dans `agents/coordinator/` | Repérer les actions filtrées et tester une requête d'outil avec des arguments invalides. |
| 4. Phase A | [Architecture asynchrone](01_ASYNC_ARCHITECTURE.md), puis `llm_agent.py`, `tool_agent.py`, `mcp_agent.py` et `async_compat.py` | Exécuter `tests/test_async_coordinator.py` et suivre un dépassement de délai. |
| 5. Phase B | [Sessions MCP et contexte](02_MCP_REFACTORING.md), puis `integrations/mcp/client.py` et `tool_contracts.py` | Lancer `stdio` et Streamable HTTP, puis comparer les révisions du scénario et compter les initialisations dans les tests. |
| 6. Phase 7 | [Orchestration LangGraph](07_LANGGRAPH.md), puis `orchestration/state.py`, `graph.py` et `nodes.py` | Comparer `ainvoke()` à `astream()`, puis suivre une proposition de sa demande à sa validation. |
| 7. Phase 8 | [Communication entre agents](08_INTER_AGENT_COMMUNICATION.md), puis `communication/factory.py`, `validator.py` et `service.py` | Suivre le fil d'une demande avec `correlation_id`, `reply_to` et `request_id`. Provoquer une réponse invalide et observer l'erreur dans l'historique. |
| 8. Phase 8 bis | [A2A](08_BIS_A2A.md) | Suivre une tâche jusqu'à son artefact et comparer ses identifiants à ceux de la demande métier. |
| 9. Phase 9 | [Négociation et arbitrage](09_NEGOTIATION_ARBITRATION.md) | Comparer une contrainte éliminatoire et un critère de score. |
| 10. Phase 10 | [Persistance](10_MEMORY_PERSISTENCE.md) | Fermer et rouvrir SQLite puis reprendre le même thread. |
| 11. Phase 11 | [Garde-fous et approbation](11_GUARDRAILS_HUMAN_IN_THE_LOOP.md) | Tester un refus, une expiration et une réservation répétée. |
| 12. Phase 12 | [Intégration métier](12_REAL_AGENT_INTEGRATION.md) | Identifier la source de contexte et les trois points d'injection. |
| 13. Phase 12 bis | [Tests d'intégration](12_BIS_INTEGRATION_TESTS.md) | Suivre un scénario complet puis provoquer une défaillance A2A ou MCP. |
