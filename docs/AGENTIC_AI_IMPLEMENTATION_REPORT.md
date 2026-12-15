# Rapport d'implémentation Agentic AI — Smart Factory

## Architecture finale

```mermaid
flowchart LR
    S["Instantané industriel"] --> G["Workflow LangGraph"]
    S --> M["MCP en lecture seule"]
    G --> P["Protection simulée immédiate"]
    G --> C["Coordinateur Gemini ou réactif"]
    C --> M
    G --> A["Agents Python locaux ou A2A JSON-RPC"]
    A --> N["Négociation bornée et arbitrage"]
    N --> H["Interruption pour approbation"]
    G --> D["Checkpoints mémoire ou SQLite"]
    H --> D
    H --> E["Réservation unique pour le simulateur"]
```

La supervision publie le signal protecteur simulé avant les appels externes. Gemini fournit une analyse consultative. MCP transporte les lectures industrielles et la révision de contexte. A2A transporte des enveloppes métier et des résultats structurés, avec validation de la carte, de la compétence, de l'identifiant JSON-RPC et des références métier.

Le graphe collecte ensuite les propositions via le service de communication. Après validation métier par l'agent ressources, l'arbitre filtre les incompatibilités avant de comparer délai, charge et capacité. Les contraintes de calendrier sont évaluées à partir des affectations fournies. Le coordinateur conserve les protections et associe la proposition retenue à une décision PENDING. La validation humaine est distincte du message ACCEPT d'arbitrage.

SQLite conserve les étapes et l'historique. Le checkpoint utilise une liste explicite de types métier et le secret d'approbation est injecté en mémoire. À la reprise, la preuve signée est vérifiée et toute optimisation est réévaluée à partir d'un contexte frais. La réservation SQLite assure l'unicité du transfert autorisé vers la frontière du simulateur. Le simulateur reste responsable de la réalisation et de sa confirmation.

## Statut par phase

| Phase | Statut | Résultat |
|---|---|---|
| 0, A, B | COMPLETED AND TESTED | Audit, appels asynchrones, sessions MCP et source de contexte commune. |
| 1 à 6, dont 5 bis | COMPLETED AND TESTED | Socle Python, contrats, coordinateur réactif, Gemini simulé, outils, MCP et mocks. |
| 7 et 8 | COMPLETED AND TESTED | Graphe asynchrone et validation des messages avec historique. |
| 8 bis | COMPLETED AND TESTED | Adaptateurs A2A côté coordinateur vérifiés en intégration locale avec les mocks. |
| 9 | COMPLETED AND TESTED | Contre-propositions bornées, sélection déterministe et repli prudent. |
| 10 | COMPLETED AND TESTED | Checkpoints typés, isolation, gestion d'erreur et reprise après réouverture SQLite. |
| 11 | COMPLETED AND TESTED | Approbation signée, refus, expiration, revalidation et réservation unique côté coordinateur. |
| 12 | BLOCKED BY EXTERNAL DEPENDENCY | Le point d'assemblage est testé avec les mocks. L'intégration métier réelle attend les composants des coéquipiers. |
| 12 bis | COMPLETED AND TESTED | Tests HTTP locaux et E2E avec mocks, contrôle Gemini facultatif. |

## Structure et dépendances

- `integrations/a2a/` contient le client officiel 0.3 et les adaptateurs des trois rôles. `integrations/mcp/` conserve les outils, le serveur local et le client avec sessions.
- `negotiation/arbitration.py` filtre et classe des propositions. `communication/service.py` enregistre les réponses corrélées, y compris les contre-propositions.
- `orchestration/{graph,nodes,state}.py` raccorde les étapes. `persistence.py` ouvre les checkpoints, `approval.py` contrôle les preuves et réservations, et `runtime.py` assemble les stratégies locales ou A2A.
- `examples/agentic_demo.py` montre le workflow de démonstration et `tests/` couvre les dépendances réelles locales et les doubles des agents.
- `pyproject.toml` déclare `a2a-sdk`, `aiosqlite`, `langgraph-checkpoint` et `langgraph-checkpoint-sqlite`. Les structures et interfaces partagées restent celles de l'équipe.

## Vérification finale

**154 tests réussis, aucun échec et deux tests ignorés sous Python 3.11.** Les tests ignorés sont le scénario avec les agents métier réels et le contrôle Gemini en direct. Ruff, `pip check` et la démonstration critique avec réservation SQLite réussissent. Voir le [journal de progression](IMPLEMENTATION_PROGRESS.md).

```powershell
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m examples.agentic_demo --database demo-workflow.sqlite3 --response approve
```

## Historique Git

| Phase | Commit | PR vers develop |
|---|---|---|
| 8 bis | `c8a56fd` | [#14](https://github.com/sabrihiba/smart-factory/pull/14) |
| 9 | `fe26634` | [#15](https://github.com/sabrihiba/smart-factory/pull/15) |
| 10 | `93a6f90` | [#16](https://github.com/sabrihiba/smart-factory/pull/16) |
| 11 | `65adef4` | [#17](https://github.com/sabrihiba/smart-factory/pull/17) |
| 12 | `fda86b8` | [#18](https://github.com/sabrihiba/smart-factory/pull/18) |
| 12 bis | Commit de `feature/agentic-ai-integration-tests` | Branche et vérification finale consignées dans le journal |

## Intégrations et limites

- Houssam fournit la supervision réelle, la source de mesures et de contexte, ainsi que l'interface du simulateur.
- Zakaria fournit le planning, les ressources et l'interface backend avec une identité authentifiée. Les formats et compétences A2A attendus sont décrits dans le [contrat d'intégration](learning/12_REAL_AGENT_INTEGRATION.md).
- La signature HMAC présuppose une frontière de confiance et un secret privé partagé entre les reprises. La base locale et les identités de service doivent être protégées. Le test SQLite couvre une reprise de processus et la réservation unique couvre le fichier partagé. Un service distribué nécessitera une politique d'identité et de reprise coordonnée.
- Le projet vise une simulation industrielle. Les routes, l'authentification distante, l'exécution du simulateur et les composants métier sont des dépendances d'équipe.

Pour la soutenance, suivre le [parcours d'apprentissage](learning/LEARNING_ROADMAP.md), puis démontrer les différences entre acceptation d'une proposition, approbation humaine et réservation unique. Les prérequis DevOps sont un contrat d'intégration métier stabilisé, des identités de service et une politique de rétention et de sauvegarde. Les phases d'infrastructure restent hors de ce rapport.
