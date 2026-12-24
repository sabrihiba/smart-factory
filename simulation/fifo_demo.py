import simpy


def process_order(env, machine, name, arrival, duration, results):
    yield env.timeout(arrival)
    print(f"Minute {env.now:2} | Commande {name} : arrivée")

    with machine.request() as request:
        yield request
        start = env.now
        print(f"Minute {start:2} | Commande {name} : début de fabrication")

        yield env.timeout(duration)
        print(f"Minute {env.now:2} | Commande {name} : fin de fabrication")
        results[name] = {"arrival": arrival, "start": start, "end": env.now}


def run_simulation():
    env = simpy.Environment()
    machine = simpy.Resource(env, capacity=1)
    results = {}

    env.process(
        process_order(env, machine, "A", arrival=0, duration=5, results=results)
    )
    env.process(
        process_order(env, machine, "B", arrival=2, duration=5, results=results)
    )
    env.run()

    return results


if __name__ == "__main__":
    run_simulation()
