"""Hand-test runner for the service-backed chat assistant against satim.db.

Usage (from backend/):
    python hand_test_chat.py
    python hand_test_chat.py "Show incidents for Grocery today"
    python hand_test_chat.py -i
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from chat.router import answer_question

SAMPLE_QUESTIONS = [
    ("Show incidents for Grocery today", "en"),
    ("Show incidents for Healthcare today", "en"),
    ("Why was MER-3470 flagged on 2026-10-26?", "en"),
    ("Why was MER-1247 flagged on 2026-11-10?", "en"),
    ("How is MER-1247 doing?", "en"),
    ("How much money is at risk this week?", "en"),
    ("What is the total financial impact today?", "en"),
    ("How is MER-9999 doing?", "en"),
]


def _ask_and_print(db, question: str, lang: str | None = None) -> None:
    res = answer_question(question, conn=db, requested_language=lang)
    print(f"Q: {question}")
    print(f"  intent   : {res.intent} (refused={res.refused}, lang={res.language})")
    print(f"  answer   : {res.answer}")
    print(f"  evidence : {json.dumps(res.evidence, ensure_ascii=False)}")
    print()


def main() -> int:
    settings = get_settings()
    db_path = Path(settings.db_path)
    if not db_path.exists():
        print(f"Real database not found at {db_path}. Run `make pipeline` first.", file=sys.stderr)
        return 1

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    Session = sessionmaker(bind=engine)
    args = sys.argv[1:]
    try:
        with Session() as db:
            if args == ["-i"] or args == ["--interactive"]:
                print("Interactive chat against satim.db (type 'exit' to quit).")
                while True:
                    try:
                        q = input("You> ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print()
                        break
                    if not q or q.lower() in {"exit", "quit"}:
                        break
                    _ask_and_print(db, q)
            elif args:
                _ask_and_print(db, " ".join(args))
            else:
                for question, lang in SAMPLE_QUESTIONS:
                    _ask_and_print(db, question, lang)
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
