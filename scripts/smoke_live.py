"""Opt-in check of the live web-search key.  Never part of the tests or CI.

It makes one real Tavily request with the key in ``src/.env``:

    python scripts/smoke_live.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main() -> int:
    from langchain_tavily import TavilySearch

    from helper import get_settings

    tool = TavilySearch(
        tavily_api_key=get_settings().tavily_api_key.get_secret_value(),
        max_results=1,
    )
    results = tool.invoke({"query": "Python programming language"}).get("results") or []
    print(f"Tavily search: {'OK' if results else 'no results'}")
    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
