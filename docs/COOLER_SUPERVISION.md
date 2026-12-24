# Supervision du refroidisseur

L’agent `CoolerSupervisionAgent` implémente `analyze(SensorReading) -> AnomalyAlert`.
Le coordinateur l’injecte via `LocalAgents(supervision=...)`. Le simulateur ou le fournisseur de mesures doit associer chaque lecture à son cycle complet en utilisant l’identifiant de la machine et l’horodatage. La lecture résumée et l’alerte utilisent les schémas partagés existants.

## Installer et utiliser le modèle

```powershell
python -m pip install -e ".[dev,supervision]"
python -m uvicorn ml_service.app:app --host 127.0.0.1 --port 8000
```

Le modèle entraîné `models/artifacts/cooler_raw_xgboost.json` est inclus dans le dépôt. Le service et l’agent local peuvent faire des prédictions après un simple `pull` et l’installation des dépendances. La prédiction s’exécute sur CPU. Chaque prédiction nécessite les trois séries complètes d’un cycle : `ts1` (60 valeurs), `ps1` (6 000 valeurs) et `vs1` (60 valeurs). Une température isolée ne suffit pas à ce modèle.

## Reproduire la préparation, l’entraînement et la simulation

Télécharger [Condition Monitoring of Hydraulic Systems](https://doi.org/10.24432/C5CW21), publié par Helwig, Pignanelli et Schütze sous licence CC BY 4.0. Placer `TS1.txt`, `PS1.txt`, `VS1.txt` et `profile.txt` dans `data/raw/`. Ces fichiers volumineux ne sont pas inclus dans Git.

```powershell
python -m models.cooler_dataset
python -m models.train_cooler_raw
python -m simulation.supervision_demo --cycle 304
```

La préparation génère `data/processed/cooler_features.csv`. L’entraînement nécessite CUDA et remplace `models/artifacts/cooler_raw_xgboost.json` localement. Il n’est pas nécessaire pour utiliser le modèle déjà fourni. La simulation, elle, utilise les fichiers de données téléchargés.

La simulation FIFO rejoue un cycle réservé au test et transmet l’alerte au coordinateur réactif. Les cycles `304`, `1036` et `1768` illustrent respectivement les états critique, d’avertissement et normal. Les décisions affichées servent à vérifier l’échange entre les composants.

## API pour le front

L’API documente ses entrées à `http://127.0.0.1:8000/docs`. Les séries d’un cycle sont `ts1` (60 valeurs en °C), `ps1` (6 000 valeurs en bar) et `vs1` (60 valeurs en mm/s), enregistrées dans l’ordre d’acquisition. `POST /predict` reçoit la machine et les séries, puis renvoie la sévérité et les scores. `POST /analyze` reçoit un `SensorReading` et les mêmes séries, puis renvoie l’`AnomalyAlert` du projet. `GET /health` fournit l’état du service et la version du modèle.
