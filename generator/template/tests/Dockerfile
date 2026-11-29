FROM --platform=linux/amd64 python:3.12-slim

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    COACH_STOCKFISH=/opt/stockfish/stockfish \
    COACH_TAGGER_DIR=/opt/lichess-puzzler/tagger \
    PYTHONPATH=/tests

RUN pip install --no-cache-dir chess==1.11.2 pydantic==2.14.4

COPY install_engine.py install_tagger.py /tmp/
RUN python /tmp/install_engine.py && python /tmp/install_tagger.py

WORKDIR /app
COPY . /tests/
