# Phase B — Sessions MCP et contexte industriel

## Pourquoi réutiliser une session

Imagine une bibliothèque où tu dois t'inscrire pour chaque livre emprunté.
Une inscription suffit si tu peux ensuite faire plusieurs demandes pendant
la même visite. Dans MCP, cette inscription correspond à l'initialisation de
la session. Le client et le serveur négocient une version du protocole et
annoncent leurs capacités. Le client peut ensuite découvrir et appeler
plusieurs outils durant cette session.

Dans Smart Factory, `stdio` transmet les messages au serveur par les flux
d'un processus local. Streamable HTTP passe par un point d'accès HTTP,
`/mcp`, sur lequel le serveur peut reconnaître une session au moyen de son
identifiant. Une requête HTTP supplémentaire n'implique pas une nouvelle
session MCP. [Spécification MCP des transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

Avant la phase B, une analyse ouvrait un processus et une session pour la
découverte, puis de nouveau pour chacun des appels. Le serveur lisait aussi
un scénario distinct de celui du graphe. Désormais, la découverte et les
lectures d'une analyse passent par la même session. Le serveur et la
démonstration LangGraph lisent le même scénario industriel versionné.

```mermaid
sequenceDiagram
    participant G as Graphe de démonstration
    participant A as Coordinateur MCP
    participant S as Serveur MCP
    participant P as Fournisseur de contexte
    G->>P: Lire l'instantané
    G->>A: Analyser avec la révision attendue
    A->>S: Initialiser la session
    A->>S: Découvrir les outils autorisés
    A->>S: Lire le statut de M2
    S->>P: Lire un instantané
    S-->>A: Statut et métadonnées de contexte
    A->>S: Lire le planning sur la même session
    S-->>A: Planning et métadonnées de contexte
    A->>S: Fermer la session
    A-->>G: Décision et explication
```

## Cycle de vie et reconnexion

```python
client = IndustrialMCPClient(
    url="http://127.0.0.1:8002/mcp",
    request_timeout=10,
)
async with client.session() as session:
    tools = await session.list_tools()
    status = await session.call_tool("get_machine_status", {"machine_id": "M2"})
    schedule = await session.call_tool("get_current_schedule", {})
```

- `session()` crée une portée asynchrone. La connexion s'ouvre à la première
  opération valide. Les opérations d'une portée s'exécutent dans la tâche qui
  l'a ouverte, ce qui permet de fermer correctement les contextes du SDK.
- `list_tools()` retourne une liste de définitions MCP et suit les pages
  si le serveur en renvoie plusieurs. `call_tool()` prend le nom et les
  arguments d'un outil, puis retourne un `CallToolResult` validé.
- En Streamable HTTP, le SDK envoie une demande de terminaison à la fermeture
  de la session. En `stdio`, le SDK ferme les flux et le processus qu'il a lancé.
- `request_timeout` borne l'attente d'une tentative, initialisation incluse
  lorsqu'elle est nécessaire. La fermeture du transport a son propre temps
  de nettoyage. Le budget `analysis_timeout` de la phase A s'applique à
  l'analyse asynchrone complète.
- Une session coupée ou expirée donne lieu à une nouvelle initialisation et
  à une seule nouvelle tentative de la lecture. Un dépassement de délai ferme
  la session et remonte à l'appelant. Une opération ultérieure peut établir une
  nouvelle session. Les arguments invalides et les erreurs métier ne sont
  pas rejoués.

La portée a été placée au niveau de l'analyse. Elle évite de partager une
session entre des tâches concurrentes et libère les ressources avant la
réponse Gemini finale. Une session globale partagée aurait nécessité un
gestionnaire de concurrence et de durée de vie supplémentaire. Les méthodes
directes du client restent utiles aux appelants historiques qui ont une
seule opération à exécuter.

## Cohérence des données

Un instantané rassemble les machines, les mesures, les ordres, les
opérations et le planning tels que le fournisseur les présente ensemble.
`IndustrialSnapshot.stamp` expose deux informations.

| Champ | Rôle |
|---|---|
| `revision` | Empreinte du contenu industriel. Une modification d'une machine ou d'une affectation produit une autre révision. Le même scénario peut être recréé dans deux processus avec la même révision. |
| `captured_at` | Date UTC à laquelle le fournisseur a capturé l'instantané. Elle sert à vérifier la fraîcheur indépendamment du contenu. |

La date du scénario de démonstration est fixe. Elle figure dans les mesures
et le planning. La date de capture correspond à l'ouverture du fournisseur
de démonstration et figure sur le résultat MCP sous
`_meta.smart_factory_context` dans l'enveloppe du protocole.

Le graphe fixe sa révision attendue dans `expected_context`. Dans une
analyse autonome, le coordinateur adopte la révision de la première réponse
valide. Il compare les réponses suivantes à cette révision et applique
`max_context_age` (300 secondes par défaut). Une métadonnée absente, une
révision incompatible ou une capture périmée écarte l'analyse Gemini et
ramène la décision déterministe déjà calculée.

Le fournisseur en mémoire renvoie des copies indépendantes. Une modification
locale dans une démonstration ne contamine donc pas les lectures du serveur.
Le prochain fournisseur réel devra publier atomiquement le contexte cohérent
et conserver les identifiants de production. Le serveur de démonstration
charge un instantané à son démarrage. Pour reprendre une analyse avec ce
serveur après l'expiration de la fenêtre de fraîcheur, relance le serveur
avec le scénario voulu.

## Contrats des outils et compatibilité

La liste d'autorisation contient les cinq outils en lecture seule. La
découverte sélectionne les noms annoncés par le serveur. Les descriptions et
les schémas transmis à Gemini viennent des contrats du projet. Les arguments
sont vérifiés avant l'envoi, et les résultats passent par les schémas métier
Pydantic. Le coordinateur transmet les champs validés au modèle et vérifie
l'identifiant de machine pour le statut et les mesures. Les descriptions
reçues du serveur, les blocs de texte supplémentaires et les métadonnées
restent à la frontière de l'adaptateur.

Le SDK MCP 1.30.0 gère les deux transports. La couche de conversion manuelle
vers LangChain a été conservée pour contrôler la portée de la session, les
outils autorisés et la fraîcheur. L'adaptateur LangChain officiel apporte
la découverte et la conversion, ainsi qu'une dépendance supplémentaire.
Le test hors ligne confirme que les définitions locales sont acceptées par
le client Gemini installé. L'environnement disposait déjà de `httpx`.
La dépendance est déclarée explicitement car le client la configure
directement pour les délais HTTP. [SDK MCP 1.30.0](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0) · [Intégration MCP de LangChain](https://docs.langchain.com/oss/python/langchain/mcp)

## Lecture des fichiers

| Fichier | Ce qu'il faut comprendre |
|---|---|
| `integrations/mcp/client.py` | `IndustrialMCPClient` choisit le transport. `IndustrialMCPSession` initialise et ferme les ressources et gère une reconnexion ciblée. |
| `integrations/mcp/server.py` | `create_mcp_server()` enregistre les cinq outils sur un serveur FastMCP. Chaque appel exécute la logique existante sur un instantané du fournisseur et annote son résultat. |
| `integrations/mcp/tool_contracts.py` | Contrats locaux pour la découverte, les arguments, les résultats et leurs métadonnées. |
| `agents/coordinator/industrial_context.py` | `IndustrialSnapshot`, `ContextStamp`, contrat du fournisseur et implémentation en mémoire. |
| `integrations/mcp/demo_context.py` | Source du scénario local et de ses identifiants de production. |
| `agents/coordinator/mcp_agent.py` | Sélection des outils, réutilisation d'une session pendant l'analyse et contrôle de version. |
| `examples/langgraph_demo.py` | Conversion de l'instantané en `IndustrialState` du prototype. |
| `examples/mcp_client_demo.py` et `examples/mcp_agent_demo.py` | Appels via le transport sélectionné et par l'API asynchrone. |
| `tests/test_mcp_sessions.py` et `tests/test_mcp_agent.py` | Sessions HTTP locales, réutilisation `stdio`, fermeture, reconnexion, délais, validation et cohérence. |

## Exécuter les démonstrations

Pour `stdio`, lance directement le client depuis la racine du projet.

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo
```

Pour Streamable HTTP, garde le serveur actif dans un premier terminal.

```powershell
.\.venv\Scripts\python.exe -m integrations.mcp.server --transport streamable-http --severity critical
```

Dans un deuxième terminal, connecte le client au serveur local.

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo --url http://127.0.0.1:8002/mcp
```

La démonstration doit lister cinq outils. Pour le scénario critique,
`M2` est indisponible et `M3` et `M4` sont compatibles avec l'usinage.
Les deux lectures portent la même révision. Le port 8002 est configurable
avec `--port` côté serveur et l'URL correspondante côté client. Le serveur HTTP
est destiné au développement sur localhost.

Le graphe local sans Gemini se lance avec `python -m examples.langgraph_demo
--severity critical` depuis l'environnement du projet. Pour la variante
avec Gemini et MCP, configure Gemini, puis ajoute `--mcp` pour `stdio` ou
`--mcp-url http://127.0.0.1:8002/mcp` pour HTTP. Utilise la même gravité côté
serveur et côté graphe.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_mcp_sessions.py tests/test_mcp_agent.py
```

Ces tests démarrent un vrai serveur HTTP local et un processus `stdio`.
Les appels directs à Gemini et les données des agents métier réels dépendent
des services externes et des composants de l'équipe.

## Exercices et soutenance

1. Dans le test de réutilisation HTTP, explique pourquoi plusieurs requêtes
   `POST` possèdent le même identifiant de session.
2. Compare la révision des réponses des scénarios `critical` et `warning`.
   Repère les champs métier qui ont changé, puis explique la différence entre
   l'heure des mesures simulées et l'heure de capture.
3. Suis le test qui termine la session HTTP avant un appel d'outil et repère
   le moment où une nouvelle initialisation apparaît.
4. Explique pourquoi l'autorisation d'un nom d'outil doit être vérifiée avant
   l'appel et pourquoi la structure et la révision de la réponse doivent être
   vérifiées après l'appel.
