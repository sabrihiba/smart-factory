# Points d'intégration — périmètre Zakaria

## Contrats partagés

Les modules Zakaria doivent réutiliser les Pydantic des dossiers
`shared/schemas/` et les enums de `shared/enums.py`. Les signatures de
`PlanningAgentInterface` et `ResourceAgentInterface` ne doivent pas être
modifiées sans validation des equipes.

## Hiba

- Aucun coordinateur LangGraph n'est à reimplementer dans le périmètre
  Zakaria.
- Les propositions restent des objets `Proposal` deterministes.
- Les décisions critiques nécessitent une approbation humaine.
- Les adapteurs A2A devront rester séparés des moteurs CP-SAT.

## Houssam

- Les machines, opérations et incidents sont à fournir par les mocks,
  fixtures ou adaptateurs validés avec la simulation.
- Les statuts `BUSY` et `DEGRADED`, ainsi que `speed_factor`, nécessitent
  une règle métier confirmée.
- Aucun résultat réel ou modèle de dérive ne doit être simulé comme une
  mesure industrielle réelle.
