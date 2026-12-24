# Smart Factory

## Périmètre d'optimisation Zakaria

Le workspace contient les moteurs CP-SAT de planning, d'allocation et de
replanification.

```powershell
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\python.exe -m ruff check .
```

Les fonctionnalites sont limitées aux environnements simulés et aux
données fictives. Les actions physiques ne sont pas exécutées.

## Backend local

```powershell
& .\.venv\Scripts\python.exe -m uvicorn backend.app:app --reload --port 8000
```

Endpoints utiles : `/health`, `/metrics`, `/api/machines`, `/api/orders`,
`/api/operations`, `/api/schedules`, `/api/anomalies`, `/api/proposals`
et `/api/decisions`.

## Frontend local

```powershell
Set-Location frontend
npm install
npm run dev
```

## Docker Compose local

```powershell
docker compose config
docker compose up --build
```

Documentation :

- [Guide Zakaria](docs/ZAKARIA_GUIDE.md)
- [Progression Zakaria](docs/ZAKARIA_PROGRESS.md)
- [Integration Zakaria](docs/ZAKARIA_INTEGRATION.md)
