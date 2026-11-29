#!/bin/bash
# Runs in the verifier container (separate mode). Writes a reward to
# /logs/verifier/reward.txt. Binary reward: all tests pass -> 1, else 0.
if pytest --ctrf /logs/verifier/ctrf.json /tests/test_outputs.py -rA; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
