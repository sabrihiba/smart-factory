# Phase 7 — Orchestration LangGraph asynchrone

## Objectif

LangGraph donne au workflow un ordre d'exécution visible. Un **nœud** lit
l'état et retourne les champs qu'il met à jour. Une **arête** indique l'étape
suivante. L'**état** transporte les données dont les autres nœuds ont besoin,
par exemple l'alerte de supervision ou les propositions déjà recueillies.

Avant la phase 7, le graphe appelait cinq nœuds synchrones. Le coordinateur
pouvait déjà attendre Gemini et MCP depuis une boucle d'événements grâce aux
phases A et B, mais le graphe utilisait encore son point d'entrée synchrone.
Le workflow peut désormais attendre directement ce coordinateur et afficher
ses mises à jour pendant l'exécution.

## Architecture

```mermaid
flowchart LR
    A([Début]) --> B["Supervision"]
    B --> C["Coordination"]
    C --> D["Planification"]
    D --> E["Ressources"]
    E --> F["Validation"]
    F --> G([Fin])
```

Le parcours reste séquentiel. Les nœuds de planification et de ressources
lisent `consult_specialists` et retournent une mise à jour vide lorsqu'aucune
consultation n'est nécessaire. Cette condition locale suffit. Une arête
conditionnelle aurait modifié le parcours du graphe pour remplacer la même
décision. Ici, la forme fixe facilite aussi la lecture du diagramme et des
événements de streaming.

## Suivre les données d'un nœud à l'autre

| Étape | Entrée principale | Mise à jour |
|---|---|---|
| Supervision | `SensorReading` | Réinitialise les résultats d'une exécution précédente, attend l'agent et conserve l'alerte si elle correspond à la machine. |
| Coordination | `AnomalyAlert` et planning | Construit la décision déterministe, attend éventuellement le coordinateur, décide des consultations et fournit un identifiant de négociation. |
| Planification | Alerte, ordres, opérations, machines et planning | Envoie une demande liée à l'alerte et ajoute la proposition si elle correspond à la demande. |
| Ressources | Alerte, machines, opérations et planning | Envoie une autre demande dans la même négociation et ajoute la proposition correspondante. |
| Validation | Propositions et contexte | Demande à l'agent ressources de valider les propositions déclarées faisables et remplit `valid_proposals`. |

`IndustrialState` est un `TypedDict` qui réutilise les modèles métier
Pydantic. `issues` contient des `WorkflowIssue` avec le nœud, le type
d'erreur et, lorsque disponibles, les identifiants de demande et de
proposition. En cas d'échec de supervision, l'alerte, la décision et
l'identifiant de négociation restent à `None`. Cela empêche la réutilisation
accidentelle d'une ancienne décision si un état déjà exécuté est fourni en
entrée.

L'identifiant de l'alerte relie la décision initiale aux demandes
spécialisées. L'identifiant de négociation relie les deux demandes et les
propositions à la décision lorsque les agents sont consultés. Le nœud
vérifie aussi l'identifiant de demande, l'agent destinataire et le numéro
du tour avant d'ajouter une proposition.

## Règles de consultation et traitement des erreurs

- En `NORMAL`, le graphe produit la décision réactive et ne consulte ni
  Gemini, ni MCP, ni les agents spécialisés.
- En `WARNING`, la réduction de vitesse reste proposée. Le graphe consulte
  les agents si la machine touchée a une affectation dans le planning.
- En `CRITICAL`, le graphe établit d'abord les propositions d'arrêt et de
  replanification, puis demande des alternatives aux deux agents.

Le coordinateur Gemini peut enrichir l'explication de la décision. La
politique initiale conserve les actions déterministes, l'exigence
d'approbation et l'état `PENDING`. Une décision incohérente ou un échec du
coordinateur laisse la décision réactive en place. Les préférences de
consultation calculées par Gemini restent consultatives.

Un incident de planification ou de ressources est enregistré et les autres
étapes utiles avancent. Une validation en échec exclut la proposition
concernée de `valid_proposals`. Les autres propositions continuent d'être
vérifiées. Une annulation externe se propage à l'appelant.

## Deux voies d'exécution avec la même logique

`create_industrial_graph()` reçoit les quatre agents par injection. Elle
enregistre chaque nœud avec une paire d'entrées LangChain et compile le
`StateGraph`. `ainvoke()` retourne l'état final. `astream()` laisse
l'appelant observer les mises à jour. Les anciens appelants synchrones
peuvent utiliser `invoke()` avec leurs agents et coordinateurs synchrones.
[Guide LangGraph de l'API du graphe](https://docs.langchain.com/oss/python/langgraph/graph-api) · [Guide LangGraph du streaming](https://docs.langchain.com/oss/python/langgraph/streaming)

Sur la voie asynchrone, les méthodes déclarées avec `async def` sont
attendues directement. L'adaptateur de la phase A exécute les agents
synchrones dans un thread et sérialise les appels du graphe à chaque
dépendance. Les arguments métier mutables sont copiés avant d'être transmis.
Une opération synchrone déjà lancée peut continuer après un délai dépassé
ou une annulation. L'adaptateur maintient la place occupée jusqu'à ce que
cette opération se termine. Réutilise une instance du graphe asynchrone
sur la même boucle. Les calculs locaux de corrélation et de politique
restent de simples opérations Python.

- `agent_timeout` limite l'attente de chaque opération de supervision,
  planification, ressources ou validation. Par défaut, 30 secondes.
- `coordinator_timeout` limite l'attente du coordinateur à 150 secondes
  par défaut. Le délai d'analyse Gemini/MCP de la phase A s'applique également.
- Pour les coordinateurs qui possèdent des ressources réseau, ferme
  l'instance sur la boucle qui l'a utilisée. La démonstration le fait avec
  `AsyncExitStack`.

```python
result = await graph.ainvoke(initial_state)
print(result["decision"])

# Autre mode d'exécution, pour suivre les étapes au fil de l'eau.
async for update in graph.astream(initial_state, stream_mode="updates"):
    print(update)
```

Exécuter les deux appels ci-dessus lance deux workflows. La démonstration
en streaming demande les modes `updates` et `values` dans **un seul appel**
afin d'afficher les étapes et retenir l'état final de la même exécution.

## Fichiers à lire

| Fichier | Rôle |
|---|---|
| `orchestration/state.py` | Champs d'entrée et résultats d'exécution, types d'erreur. |
| `orchestration/graph.py` | Déclaration des arêtes, injection, configuration des délais et compilation. |
| `orchestration/nodes.py` | Appels des agents, politique de consultation, corrélation et traitement des échecs. |
| `examples/langgraph_demo.py` | Instantané de la phase B, construction, diagramme Mermaid, `ainvoke()` et variante `--stream`. |
| `tests/test_async_orchestration.py` | Scénarios asynchrones, annulation, vérification des propositions et serveur MCP local avec Gemini simulé. |
| `README.md`, `docs/ARCHITECTURE.md`, guides des phases A et B et `LEARNING_ROADMAP.md` | Modes de lancement et liens entre les phases. |

## Démonstrations et exercices

```powershell
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity normal
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity warning --stream
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical --stream
.\.venv\Scripts\python.exe -m pytest -v tests/test_orchestration.py tests/test_async_orchestration.py
```

Les exemples sans option MCP utilisent la décision réactive et les agents
simulés. Le scénario normal affiche zéro proposition. Dans le scénario
critique de démonstration, les cinq nœuds terminent et deux propositions
passent la validation du mock ressources. Pour utiliser Gemini avec MCP,
configure Gemini et ajoute `--mcp` pour `stdio` ou
`--mcp-url http://127.0.0.1:8002/mcp` pour un serveur HTTP sur le même scénario.

1. Retire l'affectation de `M2` dans un test `WARNING` et observe l'effet sur
   `consult_specialists` et sur la décision.
2. Provoque une erreur de planification. Retrouve la demande en échec dans
   `issues`, puis explique pourquoi la proposition ressources peut être validée.
3. Compare les événements renvoyés par `updates` et l'état final renvoyé par
   `values`. Explique pourquoi ils peuvent être observés sur une seule exécution.
4. Pour la soutenance, distingue une proposition faisable, une proposition
   validée par les ressources et une décision autorisée. L'arbitrage, la
   persistance et la reprise après approbation sont prévus dans les phases
   suivantes. Le workflow actuel retourne une décision et des candidats.
