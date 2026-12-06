FROM python:3.12.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12.12-slim
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app
COPY --from=build /install /usr/local
RUN install -d -o app -g app /data
WORKDIR /app
COPY --chown=10001:10001 services/agentops services/agentops
USER 10001
EXPOSE 8000
CMD ["uvicorn", "services.agentops.main:app", "--host", "0.0.0.0", "--port", "8000"]
