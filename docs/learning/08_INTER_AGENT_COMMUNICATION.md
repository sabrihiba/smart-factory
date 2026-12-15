# Phase 8 — Communication entre agents

## Pourquoi une enveloppe

Quand un agent planning renvoie une proposition, le coordinateur doit savoir à
quelle demande elle répond. Un identifiant de message distingue l'envoi, un
identifiant de corrélation regroupe la conversation et une référence au message
parent relie la réponse à sa question. Les modèles métier contiennent en plus
les identifiants de l'alerte, de la demande et de la négociation.

Avant cette phase, les nœuds LangGraph appelaient directement les agents Python.
Ils conservaient les propositions et les incidents dans l'état. La phase 8
encadre les mêmes appels avec `AgentMessage` et ajoute un historique qui
permet de reconstituer l'origine de chaque proposition.

## Lire les identifiants

| Champ | Où il se trouve | Ce qu'il identifie |
|---|---|---|
| `message_id` | Enveloppe | Un seul message, par exemple le premier envoi au planning. |
| `correlation_id` | Enveloppe et état du graphe | Tous les messages d'une exécution LangGraph. |
| `reply_to` | Enveloppe de réponse | Le `message_id` du parent, par exemple la demande envoyée au planning. |
| `alert_id` | Alerte, décision et demande | L'alerte industrielle à l'origine du traitement. |
| `request_id` | Demande, proposition ou erreur associée | La demande métier de l'agent destinataire. |
| `negotiation_id` et `round_number` | Demande, proposition et réponses associées | La négociation et le tour dans lequel cette demande s'inscrit. |
| `proposal_id` | Proposition et messages qui s'y réfèrent | Une proposition individuelle, utile pour distinguer planification et ressources. |

Par exemple, une demande peut avoir `message_id=m1` et `request_id=r1`.
Sa proposition a son propre `message_id=m2`, le même `correlation_id`,
`reply_to=m1` et `request_id=r1`. Ces deux liens permettent de vérifier
l'enveloppe puis le contenu métier.

## Architecture et exécution

```mermaid
sequenceDiagram
    participant G as LangGraph
    participant S as CommunicationService
    participant P as Agent planning local
    G->>S: REQUEST avec identifiants et payload métier
    S->>S: Valider et enregistrer la demande
    S->>P: Fournir le NegotiationRequest typé
    alt Proposition reçue
        P-->>S: Proposal
        S->>S: Valider l'enveloppe, la demande et le tour
        S-->>G: Proposition et historique mis à jour
    else Agent indisponible ou réponse invalide
        S->>S: Enregistrer un ERROR lié à la demande
        S-->>G: Erreur structurée et historique mis à jour
    end
```

1. La supervision attribue un `correlation_id` neuf à chaque exécution.
   En cas de succès, elle enregistre un `ALERT`. En cas d'échec, elle
   enregistre un `ERROR` et le graphe conserve une décision vide.
2. Le coordinateur enregistre une `DECISION` dont le parent est l'alerte.
   L'enveloppe représente l'échange métier dans l'historique local.
3. La planification et les ressources construisent chacune un `REQUEST`.
   Le service valide et enregistre cette enveloppe avant l'appel Python.
   Le nœud fournit les machines, opérations et autres données de travail à
   l'agent par les paramètres existants.
4. Le service attend la réponse, puis valide le `PROPOSAL` et son lien à la
   demande. Une panne, un délai dépassé ou une réponse invalide donne un
   `ERROR` relié par `reply_to` à la demande. L'adaptateur local produit
   cette erreur à partir de l'appel échoué.
5. La validation de faisabilité continue à relever de l'agent ressources.
   Une erreur de validation identifie la proposition concernée. Une
   proposition validée reste une candidate à l'arbitrage.

Les pannes sont décrites par un code et un type d'erreur. Les codes de la
phase sont `agent_failure`, `timeout` et `invalid_reply`. Les détails privés
d'une exception locale restent hors de l'historique. Annuler une tâche
interrompt la livraison et laisse l'annulation remonter à l'appelant.

## Responsabilités dans le code

| Fichier | Rôle |
|---|---|
| `communication/factory.py` | `MessageFactory.create()` construit une enveloppe indépendante à partir d'un modèle Pydantic ou d'un dictionnaire. `reply()` inverse les participants, hérite de la corrélation et renseigne le parent. |
| `communication/validator.py` | `MessageValidator.validate()` vérifie la route et retourne le contenu métier typé. `validate_reply()` vérifie les participants, le parent, le type de réponse et les identifiants propres à l'échange. |
| `communication/service.py` | `CommunicationService.record()` ajoute un message validé à une nouvelle liste. `exchange()` livre la demande locale et retourne un `ExchangeResult` avec l'historique et la proposition ou l'erreur. |
| `communication/payloads.py` | `ErrorPayload` décrit les échecs et `ProposalDisposition` identifie une proposition acceptée ou rejetée. Les autres contenus réutilisent les modèles partagés. |
| `orchestration/{graph,nodes,state}.py` | Le graphe injecte le service, les nœuds l'utilisent, l'état conserve `message_history` et `correlation_id`. |
| `examples/langgraph_demo.py` | Affiche la conversation d'une exécution et chaque lien `reply_to`. |
| `tests/test_communication.py` | Couvre la création, les échanges asynchrones, les erreurs, les doublons et l'intégration avec le graphe. |
| `pyproject.toml` | Déclare le paquet `communication` auprès de setuptools. |

`ALERT`, `REQUEST`, `PROPOSAL`, `DECISION` et `ERROR` circulent dans
l'exécution locale. Le validateur sait également relier un
`COUNTER_PROPOSAL` à une demande et un `ACCEPT` ou `REJECT` à une proposition.
Le graphe émettra ces messages quand la logique de négociation et d'arbitrage
sera introduite.

## Choix et limites

La validation est placée à la frontière de l'échange. Une proposition peut
être bien formée tout en répondant à la mauvaise demande. Le service vérifie
donc le contenu **et** sa relation à l'historique. Un identifiant de message
répété, un identifiant métier rejoué sous une nouvelle enveloppe ou une
seconde réponse au même parent sont refusés dans un même historique.

Chaque exécution LangGraph détient sa propre liste de messages. Le service
reçoit cet historique et retourne une nouvelle liste, ce qui évite un registre
global partagé entre workflows. Les nœuds actuels ajoutent les messages dans
l'ordre du graphe. Un futur appelant qui livre plusieurs messages pour le même
workflow devra appliquer les mises à jour de l'historique de manière
sérialisée. La détection de doublons couvre la durée de cet historique en
mémoire. La persistance, la déduplication après redémarrage et l'identité
des agents distants appartiennent aux étapes suivantes.

## Exécuter et s'entraîner

```powershell
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical --stream
.\.venv\Scripts\python.exe -m pytest -v tests/test_communication.py
```

Le scénario critique réussi affiche six messages dans cet ordre.
`ALERT`, `DECISION`, `REQUEST`, `PROPOSAL`, `REQUEST`, `PROPOSAL`.
En `NORMAL`, seuls l'alerte et la décision apparaissent.

1. Suis les deux demandes d'un scénario critique. Pour chacune, retrouve la
   réponse qui cite son `message_id` et vérifie son `request_id` métier.
2. Change le numéro du tour dans une proposition de test. Vérifie qu'elle
   est refusée alors que son schéma reste valide.
3. Dans le test de panne planning, retrouve le `ERROR` et la proposition
   ressources. Explique comment ils appartiennent au même workflow sans
   répondre à la même demande.
4. Pour la soutenance, explique ce qu'apporte une enveloppe si les agents
   emploient déjà Pydantic, et pourquoi un `ACCEPT` relève d'une décision
   d'arbitrage distincte de la faisabilité technique.
