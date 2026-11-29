#!/bin/bash
# Runs in the verifier container. The agent's /app/answer.json arrives as an
# artifact. Writes the reward (0..1) to /logs/verifier/reward.txt and the
# breakdown to /logs/verifier/report.json.
#
# If the verifier itself crashes, no reward file is written, so the trial
# shows up as an error instead of a silent zero.
python -m coach.verify --task /tests/task.json --answer /app/answer.json --out /logs/verifier
