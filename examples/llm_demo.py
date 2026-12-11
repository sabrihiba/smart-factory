from agents.coordinator.llm_client import create_llm


def main():
    llm = create_llm()

    response = llm.invoke(
        "Explain the role of an intelligent coordinator "
        "in an industrial multi-agent system in two sentences."
    )

    print("=== LLM RESPONSE ===")
    print(response.content)


if __name__ == "__main__":
    main()
