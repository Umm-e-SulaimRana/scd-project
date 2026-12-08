FROM python:3.12.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.12-slim
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app
COPY --from=build /install /usr/local
WORKDIR /app
COPY --chown=10001:10001 jobs/ingestion/run.py ./run.py
COPY --chown=10001:10001 jobs/ingestion/snapshot.py ./snapshot.py
COPY --chown=10001:10001 data/live-cards.jsonl ./live-cards.jsonl
USER 10001
ENTRYPOINT ["python", "run.py"]
