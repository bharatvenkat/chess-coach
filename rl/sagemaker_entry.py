"""Entry point inside the SageMaker training container.

The launcher copies this file to the root of the code bundle as
`entry.py`; SageMaker installs requirements.txt, then runs it from
/opt/ml/code with the job's hyperparameters as `--key value` arguments.
It installs the pinned Stockfish and the Lichess tagger (AGPL, fetched
here, never bundled), then runs rl.train.
"""

import argparse
import os
import subprocess
import sys

CODE = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--smoke", default="false")
    args, _ = parser.parse_known_args()

    os.chdir(CODE)
    for script in ("scripts/install_stockfish.sh", "scripts/install_tagger.sh"):
        subprocess.run(["bash", script], check=True)
    env = os.environ | {
        "PYTHONPATH": CODE,
        "PYTHONUNBUFFERED": "1",
        "VLLM_NO_USAGE_STATS": "1",
        "DO_NOT_TRACK": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "COACH_TAGGER_DIR": os.path.join(CODE, ".tools", "lichess-puzzler", "tagger"),
    }
    cmd = [sys.executable, "-m", "rl.train", "--config", args.config]
    if args.smoke.lower() == "true":
        cmd.append("--smoke")
    print("running:", " ".join(cmd), flush=True)
    sys.exit(subprocess.run(cmd, env=env).returncode)


if __name__ == "__main__":
    main()
