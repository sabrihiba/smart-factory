
from itertools import permutations

operations = [
    {"id": "A", "duration": 2, "deadline": 4},
    {"id": "B", "duration": 3, "deadline": 7},
    {"id": "C", "duration": 1, "deadline": 3},
]


def evaluate_schedule(order):
    current_time = 0
    total_delay = 0
    details = []

    for operation in order:
        start = current_time
        end = start + operation["duration"]
        delay = max(0, end - operation["deadline"])

        details.append({
            "operation": operation["id"],
            "start": start,
            "end": end,
            "delay": delay,
        })

        current_time = end
        total_delay += delay

    return total_delay, details


best_order = None
best_delay = float("inf")
best_details = []

for order in permutations(operations):
    delay, details = evaluate_schedule(order)

    if delay < best_delay:
        best_order = order
        best_delay = delay
        best_details = details

print("Meilleur ordre :", " -> ".join(op["id"] for op in best_order))
print("Retard total :", best_delay, "heures")

for item in best_details:
    print(item)
