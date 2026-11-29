FROM --platform=linux/amd64 python:3.12-slim

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    COACH_STOCKFISH=/opt/stockfish/stockfish \
    COACH_TASK=/app/task.json \
    PYTHONPATH=/opt/coach

RUN pip install --no-cache-dir chess==1.11.2

COPY install_engine.py /tmp/install_engine.py
RUN python /tmp/install_engine.py

# The `analyze` tool: engine analysis of any line from the task position.
COPY coach /opt/coach/coach
RUN printf '#!/bin/sh\nexec python -m coach.tool "$@"\n' > /usr/local/bin/analyze \
    && chmod +x /usr/local/bin/analyze

WORKDIR /app
COPY task.json game.pgn /app/
