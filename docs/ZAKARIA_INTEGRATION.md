# Points d'intégration collective — périmètre Zakaria

## Contrats partagés

Les modules Zakaria réutilisent les schémas Pydantic de `shared/schemas/`, les enums de `shared/enums.py` et les protocoles de `shared/interfaces.py` (`PlanningAgentInterface`, `ResourceAgentInterface`). Aucun contrat partagé n'est modifié unilatéralement.

## Différences d'identifiants de machines entre les trois lots

| Source | Identifiants | Rôles actuels | Nature |
|---|---|---|---|
| `integrations/mcp/demo_context.py` (Hiba) | `M1`, `M2`, `M3`, `M4` | `M1` cutting, `M2`–`M4` machining (`M2` en panne en mode `CRITICAL`) | Fictif en mémoire |
| `simulation/supervision_demo.py` (Houssam) | `M1` | Rejeu SimPy + `CoolerSupervisionAgent` | Simulé (cycle UCI externe) |
| `examples/zakaria_demo_seed.py` (Zakaria) | `DEMO-M1`, `DEMO-M2`, `DEMO-M3`, `DEMO-M4` | `DEMO-M1` découpe, `DEMO-M2` CNC secours, `DEMO-M3` assemblage, `DEMO-M4` CNC principale | Fictif (scénario autonome multi-ordres) |

Ces identifiants ne doivent **pas** être renommés unilatéralement avant une décision d'équipe.

## Architecture d'intégration prévue (sans réécriture)

1. **`SupervisionAgent` (Houssam)** : classe les cycles capteurs via `analyze(SensorReading) -> AnomalyAlert`.
2. **`CoordinatorAgent` (Hiba)** : orchestre le workflow LangGraph, consomme `IndustrialContextProvider`, appelle `PlanningAgent` et `ResourceAgent` (locaux ou A2A JSON-RPC : skills `propose-adaptation` et `validate-proposal`), gère la négociation et l'approbation humaine.
3. **`PlanningAgent` & `ResourceAgent` (Zakaria)** : produisent et valident les propositions déterministes `Proposal` contenant un `ProductionSchedule` vérifié.
4. **Persistance** : seul le planning validé (ou une simulation explicitement marquée `simulated: true` dans l'audit local) est enregistré dans la base du backend Zakaria. Les bases SQLite de checkpoints/approbations de Hiba (`orchestration/persistence.py`, `orchestration/approval.py`) restent strictement séparées.

## Décisions collectives en attente

- Harmonisation des identifiants machines (`M1`–`M4` vs `DEMO-M1`–`DEMO-M4`) et source de vérité `IndustrialContextProvider` commune.
- Attribution définitive des ports (`8000` partagé actuellement par `backend/app.py` et `ml_service/app.py` ; `8002` utilisé par MCP vs proposition Agent Service).
- Nom définitif du schéma PostgreSQL (`mes_erp` ou autre).
- Règles métier pour `BUSY`, `DEGRADED`, `speed_factor != 1.0`, opérations en cours, définition de `workload` et pondération des priorités (`urgent`/`high`/`normal`) dans CP-SAT.
- Authentification des approbations humaines et éventuel bus Kafka.
