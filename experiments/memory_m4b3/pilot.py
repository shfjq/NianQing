"""Small local development ablation; not release qualification."""

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_m4b2.performance import cases, query, seed, summary  # noqa:E402
from experiments.memory_m4b2.sql_lab import Connection as OldConnection  # noqa:E402
from experiments.memory_m4b2.sql_lab import history_index, indexes  # noqa:E402
from experiments.memory_m4b3.sql_lab import Connection  # noqa:E402


async def run(size, repeats):
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b3-pilot-") as d:
        repo = await seed(Path(d) / "scale.sqlite3", size)
        original = repo.store._connect
        with original() as c:
            indexes(c)
            history_index(c)
        refs = {}
        rows = []
        for variant in ["b2_leaf", "join", "bulk_callback"]:
            repo.store._connect = lambda variant=variant: (
                OldConnection(original(), "leaf_proof")
                if variant == "b2_leaf"
                else Connection(original(), variant)
            )
            times = []
            for repeat in range(repeats):
                for case in cases(repo):
                    result, _ = await query(repo, case)
                    b = result.pop("binding")
                    if variant == "b2_leaf" and repeat == 0:
                        refs[case[0]] = b
                    assert b == refs[case[0]], (variant, case[0])
                    result.update(variant=variant, repeat=repeat)
                    times.append(result)
            rows.append(
                {"variant": variant, "overall": summary([r["ms"] for r in times]), "records": times}
            )
            print(variant, rows[-1]["overall"], flush=True)
        return {
            "size": size,
            "repeats": repeats,
            "development_only": True,
            "all_bindings_equal": True,
            "results": rows,
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--size", type=int, default=1000)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    r = asyncio.run(run(a.size, a.repeats))
    a.output.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n")
