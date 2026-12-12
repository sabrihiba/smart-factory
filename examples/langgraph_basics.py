from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class SimpleState(TypedDict):
    number: int


def add_two(state: SimpleState):
    return {"number": state["number"] + 2}


def multiply_by_three(state: SimpleState):
    return {"number": state["number"] * 3}


builder = StateGraph(SimpleState)

builder.add_node("add_two", add_two)

builder.add_node(
    "multiply_by_three",
    multiply_by_three,
)

builder.add_edge(START, "add_two")

builder.add_edge(
    "add_two",
    "multiply_by_three",
)

builder.add_edge("multiply_by_three", END)

graph = builder.compile()


if __name__ == "__main__":
    result = graph.invoke({"number": 5})

    print(result)
