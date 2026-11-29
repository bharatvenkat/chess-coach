FROM ubuntu:24.04

WORKDIR /app

# Fixed input data. The verifier holds its own copy of the expected answer,
# so nothing the agent edits here can change the grading.
RUN printf '17\n-4\n230\n9\n' > /app/numbers.txt
