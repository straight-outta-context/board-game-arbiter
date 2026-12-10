"""Ask one question from the terminal, against real Bedrock and the real index.

Run from the model/ folder:

    python -m dev.ask "Catan" "Can a player win during the special building phase?"
    python -m dev.ask "Catan" "What happens on a 7?" --baseline

Shows what retrieval found, then the answer and its sources, so a wrong
answer can be traced to the search or to the model.
"""

import argparse
import logging
import time

from arbiter import config
from arbiter.answer import answer_question, find_game
from arbiter.retrieve import retrieve


def main():
    parser = argparse.ArgumentParser(description="Ask the arbiter one question.")
    parser.add_argument("game")
    parser.add_argument("question")
    parser.add_argument("--baseline", action="store_true",
                        help="no retrieval: the model answers from memory")
    args = parser.parse_args()
    # Show the arbiter's monitoring log line in the terminal.
    show = logging.StreamHandler()
    show.setFormatter(logging.Formatter("LOG  %(message)s"))
    logging.getLogger("arbiter").addHandler(show)

    print(f"Index: {config.VECTOR_BUCKET}/{config.VECTOR_INDEX}")
    game = find_game(args.game)
    if game and not args.baseline:
        print("\nRetrieved passages (smaller distance = closer match):")
        for number, chunk in enumerate(retrieve(args.question, game[0]), start=1):
            meta = chunk["metadata"]
            print(f"  {number}. {chunk['distance']:.3f}  [{meta.get('authority')}] "
                  f"{chunk['chunk_id']}  {chunk['text'][:70]}...")

    print()
    started = time.perf_counter()
    result = answer_question(args.game, args.question, use_retrieval=not args.baseline)
    seconds = time.perf_counter() - started

    print(f"\nAnswer ({seconds:.1f}s): {result['answer']}")
    for source in result["sources"]:
        print(f"  Source: {source['source_title']} [{source['authority']}] "
              f"section={source.get('section')} page={source.get('page')}")
    if not result["sources"]:
        print("  (no sources)")


if __name__ == "__main__":
    main()
