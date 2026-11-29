# RL training (not built yet)

Plan:

1. Measure the base model's reward on the task set at analysis level L0.
2. Warm start: fine-tune on frontier-model answers that pass the checker.
3. GRPO with the programmatic reward only (no LLM judge in the loop).
4. Evaluate on held-out moments: checker score plus calibrated judge score,
   comparing base, warm-started, GRPO-trained and frontier models.

Model: Qwen ~1.5B (3B+ to reach the higher analysis levels), LoRA.
Hardware: one `ml.g5.4xlarge` (A10G 24GB, 16 vCPUs for the Stockfish
reward). Budget 10-25 GPU-hours over 4-6 runs.

Runs are SageMaker training jobs: one entry script plus a config file per
run, outputs and checkpoints to S3, and the instance stops when the job
ends. The same entry script must also run on CPU with a tiny model, so
crashes are caught in a local smoke test before a job is submitted.

The reward function imports the same `coach` checker the Harbor verifier
uses, so training and evaluation cannot drift apart.

Train only on tasks where the current model sometimes succeeds and
sometimes fails. A group where every sample gets the same reward teaches
GRPO nothing.
