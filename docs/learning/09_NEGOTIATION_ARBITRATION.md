# Phase 9 — Négociation et arbitrage

Une demande sollicite un candidat pour l'anomalie. Les agents métier proposent leurs alternatives et l'agent ressources en valide la faisabilité. En cas de désaccord sur les allocations, le graphe demande des contre-propositions dans une limite de tours et de temps.

`NegotiationPolicy` configure les limites et les poids. `rank_proposals` élimine d'abord les incompatibilités, les cibles indisponibles, les échéances dépassées et les chevauchements. Il compare ensuite délai, charge et capacité effective des propositions admissibles. Le graphe conserve les actions protectrices, exige une approbation et enrichit la décision avec la proposition choisie. Les messages ACCEPT et REJECT documentent l'arbitrage métier.

L'activation se fait par `create_industrial_graph(..., negotiation_policy=NegotiationPolicy())`. Lance `python -m pytest -v tests/test_negotiation.py` pour observer les deux propositions concurrentes et le repli quand aucune cible n'est disponible. Pour la soutenance, explique pourquoi une bonne capacité ne compense pas un calendrier incompatible.
