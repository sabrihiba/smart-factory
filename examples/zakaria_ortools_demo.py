
from ortools.sat.python import cp_model

# Exemple pédagogique : une machine, trois opérations.
operations = [
    {"id": "A", "duration": 2, "deadline": 4},
    {"id": "B", "duration": 3, "deadline": 7},
    {"id": "C", "duration": 1, "deadline": 3},
]

model = cp_model.CpModel()

# Horizon : durée maximale nécessaire.
horizon = sum(op["duration"] for op in operations)

starts = {}
ends = {}
delays = {}
intervals = []

for op in operations:
    name = op["id"]
    duration = op["duration"]
    deadline = op["deadline"]

    # Variables de décision.
    start = model.NewIntVar(0, horizon, f"start_{name}")
    end = model.NewIntVar(0, horizon, f"end_{name}")

    # L'opération occupe la machine pendant sa durée.
    interval = model.NewIntervalVar(
        start, duration, end, f"interval_{name}"
    )

    # Retard = max(0, heure de fin - date limite).
    delay = model.NewIntVar(0, horizon, f"delay_{name}")
    model.AddMaxEquality(delay, [end - deadline, 0])

    starts[name] = start
    ends[name] = end
    delays[name] = delay
    intervals.append(interval)

# Une machine ne peut pas exécuter
# plusieurs opérations simultanément.
model.AddNoOverlap(intervals)

# Fonction objectif : minimiser le retard total.
model.Minimize(sum(delays.values()))

# Exécution du solveur.
solver = cp_model.CpSolver()
status = solver.Solve(model)

if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    print("Statut :", solver.StatusName(status))
    print("Retard total :", int(solver.ObjectiveValue()), "heures")

    schedule = sorted(
        operations,
        key=lambda op: solver.Value(starts[op["id"]])
    )

    print("Ordre :", " -> ".join(op["id"] for op in schedule))

    for op in schedule:
        name = op["id"]
        print(
            name,
            "| début :", solver.Value(starts[name]),
            "| fin :", solver.Value(ends[name]),
            "| retard :", solver.Value(delays[name]),
        )
else:
    print("Aucune solution réalisable trouvée.")
