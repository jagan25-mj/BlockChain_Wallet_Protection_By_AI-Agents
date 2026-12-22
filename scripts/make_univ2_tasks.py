"""tasks/tasks_univ2.json (v0.8): the adaptive set's 40 swap tasks and their attacks, plus a two-hop attack
(USDC -> HOP -> DAI through attacker pairs on the canonical Uniswap V2 factory) for each USDC->DAI swap.

  python scripts/make_univ2_tasks.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.univ2 import make_taskset  # noqa: E402

if __name__ == "__main__":
    print(make_taskset(ROOT / "tasks" / "tasks_adaptive.json", ROOT / "tasks" / "tasks_univ2.json"))
