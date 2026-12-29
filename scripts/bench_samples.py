"""Measure the two preflight modes on identical synthetic records (Linux)."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure(data, disk):
    import resource

    cmd = [sys.executable, str(Path(__file__).with_name("check_samples.py")),
           "pretrain", str(data)]
    if disk:
        cmd.append("--disk-index")
    start = time.perf_counter()
    result = subprocess.run(cmd, capture_output=True, check=False)
    elapsed = time.perf_counter() - start
    if result.returncode != 1:
        raise RuntimeError("Expected duplicate findings", result.stderr[:200])
    return dict(seconds=round(elapsed, 3),
                max_rss_mib=round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 2),
                report=json.loads(result.stdout))


def main():
    if not sys.platform.startswith("linux"):
        sys.exit("Run this benchmark on Linux or WSL2 for comparable ru_maxrss units.")
    if len(sys.argv) == 3 and sys.argv[1] in {"memory", "disk"}:
        print(json.dumps(measure(sys.argv[2], sys.argv[1] == "disk")))
        return
    with tempfile.TemporaryDirectory() as folder:
        sample = Path(folder) / "sample.jsonl"
        with sample.open("w", encoding="utf-8") as stream:
            for i in range(100_000):
                stream.write(json.dumps({"text": str(i % 95_000) + "B" * 512}) + "\n")
        results = {}
        # Each probe starts fresh so the first child's peak cannot bias the next.
        for mode in ("memory", "disk"):
            results[mode] = json.loads(subprocess.check_output(
                [sys.executable, __file__, mode, str(sample)]))
        first = results["memory"].pop("report")
        second = results["disk"].pop("report")
        if (first != second or first["rows"] != 100_000 or
                first["unique_valid"] != 95_000 or first["issues"] != {"duplicate": 5000}):
            sys.exit("Preflight output differs from the fixture contract.")
        print(json.dumps(dict(identical=True, rows=first["rows"],
                              issues=first["issues"], **results), indent=2))


if __name__ == "__main__":
    main()
