"""Script volontaire de peuplement d'un scénario de démonstration locale.

Ce script utilise uniquement les routes REST existantes et évite les doublons.
Il n'est jamais exécuté automatiquement et ne supprime aucune donnée existante.

Exemple d'utilisation :
    .\.venv\Scripts\python.exe -m examples.zakaria_demo_seed \
        --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

import httpx


def build_demo_scenario(base_time: datetime) -> dict[str, list[dict]]:
    start = base_time.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    machines = [
        {
            "machine_id": "DEMO-M1",
            "name": "Découpe laser 1",
            "station": "Découpe",
            "status": "available",
            "compatible_operations": ["cutting"],
            "capacity": 100,
            "speed_factor": 1.0,
            "workload": 0,
        },
        {
            "machine_id": "DEMO-M2",
            "name": "CNC secours",
            "station": "Usinage",
            "status": "available",
            "compatible_operations": ["machining"],
            "capacity": 100,
            "speed_factor": 1.0,
            "workload": 0,
        },
        {
            "machine_id": "DEMO-M3",
            "name": "Assemblage final",
            "station": "Assemblage",
            "status": "available",
            "compatible_operations": ["assembly"],
            "capacity": 100,
            "speed_factor": 1.0,
            "workload": 0,
        },
        {
            "machine_id": "DEMO-M4",
            "name": "CNC principale",
            "station": "Usinage",
            "status": "available",
            "compatible_operations": ["machining"],
            "capacity": 100,
            "speed_factor": 1.0,
            "workload": 0,
        },
    ]
    orders = [
        {
            "order_id": "DEMO-O1",
            "product_type": "Châssis A",
            "quantity": 5,
            "deadline": (start + timedelta(hours=5)).isoformat(),
            "priority": "urgent",
        },
        {
            "order_id": "DEMO-O2",
            "product_type": "Support B",
            "quantity": 8,
            "deadline": (start + timedelta(hours=6)).isoformat(),
            "priority": "high",
        },
        {
            "order_id": "DEMO-O3",
            "product_type": "Capot C",
            "quantity": 10,
            "deadline": (start + timedelta(hours=7)).isoformat(),
            "priority": "normal",
        },
    ]
    operations = [
        # Ordre 1
        {
            "operation_id": "DEMO-OP1",
            "order_id": "DEMO-O1",
            "operation_type": "cutting",
            "sequence": 1,
            "duration_minutes": 25,
            "compatible_machine_ids": ["DEMO-M1"],
        },
        {
            "operation_id": "DEMO-OP2",
            "order_id": "DEMO-O1",
            "operation_type": "machining",
            "sequence": 2,
            "duration_minutes": 40,
            "compatible_machine_ids": ["DEMO-M4", "DEMO-M2"],
        },
        {
            "operation_id": "DEMO-OP3",
            "order_id": "DEMO-O1",
            "operation_type": "assembly",
            "sequence": 3,
            "duration_minutes": 30,
            "compatible_machine_ids": ["DEMO-M3"],
        },
        # Ordre 2
        {
            "operation_id": "DEMO-OP4",
            "order_id": "DEMO-O2",
            "operation_type": "cutting",
            "sequence": 1,
            "duration_minutes": 20,
            "compatible_machine_ids": ["DEMO-M1"],
        },
        {
            "operation_id": "DEMO-OP5",
            "order_id": "DEMO-O2",
            "operation_type": "machining",
            "sequence": 2,
            "duration_minutes": 35,
            "compatible_machine_ids": ["DEMO-M4", "DEMO-M2"],
        },
        {
            "operation_id": "DEMO-OP6",
            "order_id": "DEMO-O2",
            "operation_type": "assembly",
            "sequence": 3,
            "duration_minutes": 25,
            "compatible_machine_ids": ["DEMO-M3"],
        },
        # Ordre 3
        {
            "operation_id": "DEMO-OP7",
            "order_id": "DEMO-O3",
            "operation_type": "cutting",
            "sequence": 1,
            "duration_minutes": 30,
            "compatible_machine_ids": ["DEMO-M1"],
        },
        {
            "operation_id": "DEMO-OP8",
            "order_id": "DEMO-O3",
            "operation_type": "machining",
            "sequence": 2,
            "duration_minutes": 45,
            "compatible_machine_ids": ["DEMO-M4", "DEMO-M2"],
        },
        {
            "operation_id": "DEMO-OP9",
            "order_id": "DEMO-O3",
            "operation_type": "assembly",
            "sequence": 3,
            "duration_minutes": 20,
            "compatible_machine_ids": ["DEMO-M3"],
        },
    ]
    return {"machines": machines, "orders": orders, "operations": operations}


def seed_demo(base_url: str) -> dict[str, int]:
    """Peuple la base cible via l'API REST sans écraser les éléments existants."""
    scenario = build_demo_scenario(datetime.now(timezone.utc))
    created = {"machines": 0, "orders": 0, "operations": 0}
    url = base_url.rstrip("/")

    with httpx.Client(timeout=15.0) as client:
        existing_machines = {
            m["machine_id"]
            for m in client.get(f"{url}/api/machines").raise_for_status().json()
        }
        for machine in scenario["machines"]:
            if machine["machine_id"] not in existing_machines:
                client.post(f"{url}/api/machines", json=machine).raise_for_status()
                created["machines"] += 1

        existing_orders = {
            o["order_id"]
            for o in client.get(f"{url}/api/orders").raise_for_status().json()
        }
        for order in scenario["orders"]:
            if order["order_id"] not in existing_orders:
                client.post(f"{url}/api/orders", json=order).raise_for_status()
                created["orders"] += 1

        existing_ops = {
            op["operation_id"]
            for op in client.get(f"{url}/api/operations").raise_for_status().json()
        }
        for op in scenario["operations"]:
            if op["operation_id"] not in existing_ops:
                client.post(f"{url}/api/operations", json=op).raise_for_status()
                created["operations"] += 1

    return created


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Peuple un scénario de démonstration Smart Factory (sans doublons)."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="URL du backend FastAPI (par défaut: http://127.0.0.1:8000)",
    )
    args = parser.parse_args()
    result = seed_demo(args.base_url)
    print(f"Scénario de démonstration appliqué sur {args.base_url} : {result}")


if __name__ == "__main__":
    main()
