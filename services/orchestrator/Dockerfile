ARG RUNTIME_IMAGE=idea-python-runtime:local
FROM ${RUNTIME_IMAGE}
CMD ["uvicorn", "services.orchestrator.main:app", "--host", "0.0.0.0", "--port", "8000"]
