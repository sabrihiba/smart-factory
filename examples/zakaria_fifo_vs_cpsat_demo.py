"""Comparaison pédagogique entre FIFO fictif et CP-SAT."""

from datetime import datetime, timedelta, timezone

from optimization.scheduler import create_schedule
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
)

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)

machines = [
    Machine(
        machine_id="M1",
        name="Machine fictive 1",
        station="A",
        compatible_operations=["assembly"],
        capacity=100,
    ),
    Machine(
        machine_id="M2",
        name="Machine fictive 2",
        station="B",
        compatible_operations=["testing"],
        capacity=100,
    ),
]

orders = [
    ProductionOrder(
        order_id="C1",
        product_type="fictive-A",
        quantity=1,
        deadline=START + timedelta(minutes=45),
    ),
    ProductionOrder(
        order_id="C2",
        product_type="fictive-B",
        quantity=1,
        deadline=START + timedelta(minutes=30),
    ),
]

operations = [
    ProductionOperation(
        operation_id="O1",
        order_id="C1",
        operation_type="assembly",
        sequence=1,
        duration_minutes=20,
        compatible_machine_ids=["M1"],
    ),
    ProductionOperation(
        operation_id="O2",
        order_id="C1",
        operation_type="testing",
        sequence=2,
        duration_minutes=10,
        compatible_machine_ids=["M2"],
    ),
    ProductionOperation(
        operation_id="O3",
        order_id="C2",
        operation_type="assembly",
        sequence=1,
        duration_minutes=15,
        compatible_machine_ids=["M1"],
    ),
]

# FIFO fictif : C1 avant C2, puis sa seconde operation.
fifo_completion = {
    "C1": START + timedelta(minutes=45),
    "C2": START + timedelta(minutes=35),
}

fifo_delay = sum(
    max(
        0,
        (fifo_completion[order.order_id] - order.deadline)
        .total_seconds()
        / 60,
    )
    for order in orders
)

optimized = create_schedule(
    orders=orders,
    operations=operations,
    machines=machines,
    start_time=START,
)

print("Strategie FIFO fictive")
print(f"Retard total cumule : {fifo_delay:.0f} minutes")

print("\nStrategie CP-SAT")
print(f"Retard total optimise : {optimized.total_delay_minutes:.0f} minutes")
print("Aucune donnée réelle d'usine n'est utilisée.")
