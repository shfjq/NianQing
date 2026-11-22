"""Small development comparison for the direct-FTS candidate, not qualification."""

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_m4b2.performance import cases, query, seed, summary  # noqa:E402
from experiments.memory_m4b2.sql_lab import Connection as B2Connection  # noqa:E402
from experiments.memory_m4b2.sql_lab import history_index, indexes  # noqa:E402
from experiments.memory_m4b3.raw_fts_lab import Connection as DirectConnection  # noqa:E402
from experiments.memory_m4b3.sql_lab import Connection as MaterializedConnection  # noqa:E402


async def one(size):
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b3-direct-pilot-") as d:
        repo = await seed(Path(d) / "scale.sqlite3", size)
        original = repo.store._connect
        with original() as c:
            indexes(c)
            history_index(c)
        refs = {}
        rows = []
        for variant, cls, mode in [
            ("B2", B2Connection, "leaf_proof"),
            ("materialized_join", MaterializedConnection, "join"),
            ("direct_join", DirectConnection, "join"),
        ]:
            repo.store._connect = lambda cls=cls, mode=mode: cls(original(), mode)
            samples = []
            for _ in range(3):
                for case in cases(repo):
                    record, _ = await query(repo, case)
                    b = record.pop("binding")
                    if variant == "B2" and case[0] not in refs:
                        refs[case[0]] = b
                    assert b == refs[case[0]], (size, variant, case[0])
                    samples.append(record)
            rows.append(
                {
                    "variant": variant,
                    "latency": summary([r["ms"] for r in samples]),
                    "records": samples,
                }
            )
            print(size, variant, rows[-1]["latency"], flush=True)
        return {"size": size, "full_B2_bindings_equal": True, "groups": rows}


async def run(args):
    rows = [await one(n) for n in args.sizes]
    await asyncio.to_thread(
        args.output.write_text,
        json.dumps({"development_only": True, "results": rows}, ensure_ascii=False, indent=2)
        + "\n",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000])
    p.add_argument("--output", type=Path, required=True)
    asyncio.run(run(p.parse_args()))
