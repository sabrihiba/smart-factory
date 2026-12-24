import asyncio
from contextlib import aclosing

from agents.coordinator.llm_client import create_llm


async def main():
    llm = create_llm()
    prompt = (
        "Explain the role of an intelligent coordinator "
        "in an industrial multi-agent system in two sentences."
    )

    try:
        print("=== STREAMED LLM RESPONSE ===")
        async with aclosing(llm.astream(prompt)) as chunks:
            async for chunk in chunks:
                print(chunk.text, end="", flush=True)
        print()
    finally:
        close = getattr(llm, "aclose", None)
        if close is not None:
            await close()


if __name__ == "__main__":
    asyncio.run(main())
