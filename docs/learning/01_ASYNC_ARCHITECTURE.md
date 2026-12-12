# Phase A — Architecture asynchrone du coordinateur

## Objectif

Le coordinateur peut attendre des réponses de Gemini et du serveur MCP depuis
la boucle d'événements d'une application. La décision initiale reste calculée
par les règles déterministes. Le modèle apporte une analyse consultative et son
texte est ajouté à l'explication uniquement si l'action recommandée correspond
à celles que les règles ont déjà proposées.

## De la coroutine au coordinateur

Appeler une fonction définie avec `async def` crée une coroutine. `await` permet
de l'exécuter et de suspendre la tâche quand elle attend une opération asynchrone.
Dans l'exemple suivant, deux tâches partagent la même boucle événementielle.
Pendant que la première attend, la seconde peut commencer son attente.

```python
import asyncio


async def wait_for_data(label: str) -> str:
    await asyncio.sleep(0.1)
    return label


async def main() -> None:
    async with asyncio.TaskGroup() as tasks:
        status = tasks.create_task(wait_for_data("status"))
        schedule = tasks.create_task(wait_for_data("schedule"))
    print(status.result(), schedule.result())


asyncio.run(main())
```

Les tâches avancent pendant les périodes d'attente. C'est de la concurrence.
Le parallélisme désigne des instructions exécutées simultanément, par exemple
sur plusieurs cœurs. Dans le coordinateur, l'intérêt de l'asynchrone vient des
attentes de Gemini et MCP. Les recherches courtes dans des listes Python et la
validation Pydantic continuent à s'exécuter localement.

## Architecture avant et après

Avant, le coordinateur appelait `invoke()` pour attendre Gemini. Le client MCP
contenait déjà des coroutines. Les appels du coordinateur passaient par
`list_tools_sync()` et `call_tool_sync()`, qui ouvraient leur propre boucle.

Aujourd'hui, le point d'entrée `ahandle_alert()` partage la boucle de
l'application. L'analyse Gemini, la découverte et les appels MCP sont attendus
dans cette même boucle. Le graphe synchrone existant reste un appelant de
`handle_alert()`. La phase 7 migrera le graphe vers des nœuds adaptés à
`ainvoke()` et `astream()`.

```mermaid
flowchart TD
    A["Appelant asynchrone"] --> B["ahandle_alert : décision réactive"]
    B --> C{"Gravité NORMAL ?"}
    C -- Oui --> D["Retourner la décision réactive"]
    C -- "WARNING ou CRITICAL" --> E["aanalyze_alert : délai et place disponible"]
    E --> F["Analyse Gemini et outils selon le coordinateur"]
    F --> G["Validation de CoordinatorAnalysis par Pydantic"]
    G --> H["Vérification des actions autorisées par la décision"]
    F -- "Panne ou délai" --> D
    G -- "Réponse invalide" --> D
    H --> I["Retourner la décision et son explication"]
```

## Entrées, sorties et limites

| Point d'entrée | Usage et résultat |
|---|---|
| `ahandle_alert(alert)` | Reçoit une `AnomalyAlert` et retourne une `Decision`. `NORMAL` évite Gemini et MCP. En cas d'échec ou de délai dépassé, retourne la décision déterministe. |
| `aanalyze_alert(alert)` | Retourne une `CoordinatorAnalysis` validée. Quand l'appelant demande l'analyse seule, les erreurs de l'analyse et le `TimeoutError` lui remontent. |
| `adiscover_tools()` | Retourne les définitions MCP qui figurent sur la liste d'autorisation, pour un appelant qui souhaite inspecter les outils. |
| `handle_alert(alert)` et `analyze_alert(alert)` | Interfaces synchrones pour le graphe actuel et les scripts existants. Dans une boucle déjà active, utiliser leurs équivalents asynchrones. |
| `async with agent` ou `await agent.aclose()` | Termine l'utilisation du modèle créé par le coordinateur sur la boucle utilisée pour ses requêtes. Le code qui injecte son propre modèle gère sa fermeture. |

`analysis_timeout` est le budget global d'une analyse asynchrone en secondes.
Il vaut 120 par défaut et comprend l'attente d'une place, Gemini et les outils.
`max_concurrent_analyses` limite le nombre d'analyses simultanées d'une instance
à 4 par défaut. La découverte explicite utilise le même budget et la même
limite. `LLM_TIMEOUT` et `LLM_MAX_RETRIES` conservent leur rôle dans la
configuration du client Gemini. `max_tool_rounds` borne les tours de collecte
pour les deux coordinateurs à outils. À l'intérieur d'un tour, les réponses
sont ajoutées dans l'ordre des appels émis par le modèle.

```python
async with MCPCoordinatorAgent(
    analysis_timeout=45,
    max_concurrent_analyses=2,
) as agent:
    decision = await agent.ahandle_alert(alert)
```

Dans un service, crée l'instance au démarrage, réutilise-la sur cette boucle,
puis ferme-la après la fin de ses requêtes. Le même gestionnaire de contexte
sert aussi pour un script qui exécute un seul scénario. La fermeture explicite
s'appuie sur `aclose()` lorsque la version du modèle expose cette méthode,
comme dans l'environnement de validation.

## Délais, annulation et opérations synchrones

`asyncio.timeout()` impose le budget à l'aide de l'annulation de la tâche.
À la sortie de son contexte, une expiration devient `TimeoutError`.
`ahandle_alert()` applique alors le repli. Une annulation demandée par
l'appelant traverse le coordinateur comme `CancelledError`. Les blocs
`finally` et les gestionnaires de contexte exécutent leur nettoyage pendant
cette propagation.

Pour une dépendance bloquante, `BlockingCallAdapter.call()` déplace l'appel
dans un thread avec `asyncio.to_thread()`. Crée un adaptateur par dépendance
à sérialiser. L'adaptateur accepte une fonction et ses arguments, puis retourne
son résultat. Il garde sa place occupée jusqu'à la fin réelle de l'opération,
même quand l'appelant annule son attente. Cela évite de démarrer un second
appel au même composant pendant que le premier tourne encore.

```python
adapter = BlockingCallAdapter()
proposal = await adapter.call(planning_agent.propose, **proposal_inputs)
```

Cette compatibilité convient aux anciens clients MCP injectés qui exposent
uniquement les méthodes synchrones. Elle est aussi disponible pour les
futurs adaptateurs d'agents spécialisés. Une annulation ne peut pas arrêter
de force un thread en cours. La dépendance doit gérer ses propres délais,
et doit accepter l'exécution depuis un autre thread. Un agent qui exige un
thread précis ou qui partage un état avec d'autres appelants peut nécessiter
une stratégie propre. Pour le coordinateur réactif, le faible coût des
règles permet de l'appeler directement.

## Lecture du code

| Fichier | Rôle dans la phase A |
|---|---|
| `agents/coordinator/llm_agent.py` | `LLMCoordinatorAgent` porte la limite de concurrence, le délai, la fermeture et le traitement commun. `_structured_analysis()` valide la sortie. `_collect_tool_results()` associe chaque réponse d'outil à son appel. |
| `agents/coordinator/tool_agent.py` | `ToolCoordinatorAgent` lie les cinq outils locaux au modèle. `_execute_tool()` reste synchrone et traite la recherche en mémoire ou l'erreur de validation d'arguments. |
| `agents/coordinator/mcp_agent.py` | `MCPCoordinatorAgent` attend la découverte et les appels MCP. `_client_operation()` sélectionne la coroutine du client ou l'adaptateur bloquant. Les outils autorisés sont vérifiés à la découverte et avant l'exécution. |
| `agents/coordinator/async_compat.py` | Frontière pour les appelants synchrones et adaptateur de dépendance bloquante. Le garde de `run_sync()` détecte une boucle existante avant de créer une coroutine. |
| `examples/llm_demo.py` | Lit progressivement les fragments renvoyés par `astream()`. |
| `examples/llm_agent_demo.py`, `examples/tool_calling_demo.py`, `examples/mcp_agent_demo.py` | Attendent l'entrée asynchrone du coordinateur. Les sorties montrent une décision et son explication. |
| `examples/mcp_client_demo.py` | Attend directement la découverte et deux appels sur le serveur local. |
| `tests/test_async_coordinator.py`, `tests/test_mcp_agent.py` | Exercices automatisés de la voie asynchrone et régressions ciblées de la compatibilité. |

L'injection permet d'exécuter le même code avec Gemini ou avec un modèle de
test. La boucle commune des outils conserve l'ordre des messages et les
identifiants de corrélation. Deux chemins complètement indépendants auraient
dupliqué ces règles. Exécuter tout le coordinateur dans un thread aurait gardé
le modèle synchrone et rendu l'annulation des appels réseau moins directe.
Le point d'entrée hérité continue à utiliser l'invocation synchrone du modèle.
La voie asynchrone utilise le transport asynchrone du modèle sur la boucle
de l'application.

## Vérifier et expérimenter

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_async_coordinator.py
.\.venv\Scripts\python.exe -m examples.mcp_client_demo
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical
```

Les tests utilisent des réponses Gemini simulées. Ils vérifient notamment le
chemin `NORMAL`, les deux chemins d'outils, l'annulation, le délai pendant
l'attente d'une place, le comportement d'un appel en thread et la propriété
du modèle. L'un des tests lance le serveur MCP local. La démonstration affiche
les cinq outils, le statut critique de `M2` et la disponibilité de `M3` pour
l'usinage. Le graphe existant affiche les propositions des mocks.

Avec les valeurs Gemini configurées dans le `.env` local, exécute
`python -m examples.llm_agent_demo`, `python -m examples.tool_calling_demo`
ou `python -m examples.mcp_agent_demo` avec le Python du projet. Pour observer
les fragments de la réponse Gemini, lance `python -m examples.llm_demo`.

Les sessions MCP restent ouvertes pour une opération à la fois.
Le transport Streamable HTTP, la réutilisation des sessions et le contexte
industriel partagé relèvent de la phase B.

## Exercices et questions de soutenance

1. Lance le premier exemple avec deux tâches, puis attends l'une avant de
   créer l'autre. Mesure le temps des deux versions et explique l'écart.
2. Réduis `analysis_timeout` dans un test avec un Gemini simulé lent. Compare
   le résultat de `ahandle_alert()` à l'exception de `aanalyze_alert()`.
3. Dans le test de concurrence, passe de 1 à 2 places et observe quand le
   second appel peut commencer. Explique pourquoi le temps en file compte
   dans le budget.
4. Explique pourquoi l'annulation d'une tâche permet de libérer rapidement une
   session asynchrone, et pourquoi elle ne permet pas de tuer un thread.
5. Dans `_build_safe_decision()`, identifie ce que Gemini peut modifier dans la
   décision et ce qu'il faudrait vérifier séparément avant une exécution simulée.
