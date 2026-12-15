# Phase 11 — Garde-fous et approbation humaine

La supervision publie l'arrêt protecteur simulé d'une machine critique dans `protective_actions`, avant Gemini, MCP, A2A et l'arbitrage. Les actions d'optimisation restent dans une décision PENDING.

`authorized_candidate` vérifie la décision, la politique réactive et la proposition avant de préparer une demande. Le graphe interrompt ensuite le workflow. Un serveur de confiance peut appeler `ApprovalPolicy.attest` avec un principal déjà authentifié et autorisé. La preuve HMAC lie identité, décision, demande, réponse et heure. Le secret est injecté depuis une source privée, hors des checkpoints. Une requête utilisateur ou un modèle ne doit jamais pouvoir appeler librement cette méthode au nom d'un tiers.

À la reprise, une preuve invalide maintient l'interruption. Le refus ou l'expiration clôt la décision en REJECTED. Une réponse favorable revalide les propositions d'optimisation sur un instantané récent et auprès des ressources. L'audit enregistre la décision, l'identité, les dates et le résultat.

Le simulateur pourra réclamer une décision via `ExecutionGate.claim`. Une contrainte d'unicité SQLite refuse les réservations répétées et la réservation vérifie le statut, l'expiration et la révision du contexte. Le simulateur reste responsable de l'exécution et de sa confirmation. Une réservation consommée sans confirmation nécessite une réconciliation humaine.

`python -m pytest -v tests/test_approval.py` démontre le redémarrage, la falsification d'une preuve, le refus, l'expiration, la revalidation et l'unicité de réservation. Pour la soutenance, explique la séparation entre une action protectrice immédiate et l'optimisation soumise à approbation. L'authentification externe appartient au futur point d'intégration du backend.
