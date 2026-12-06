FROM python:3.12.12-slim AS build
WORKDIR /build
COPY requirements.txt .
COPY jobs/finetune/requirements.txt ./training-requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt -r training-requirements.txt

FROM python:3.12.12-slim
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app
COPY --from=build /install /usr/local
WORKDIR /app
COPY --chown=10001:10001 services/scorer services/scorer
USER 10001
EXPOSE 8000
CMD ["uvicorn", "services.scorer.main:app", "--host", "0.0.0.0", "--port", "8000"]
