FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.lock ./
COPY claimsense ./claimsense
COPY data ./data
COPY docs/evaluation_cases.json ./docs/evaluation_cases.json

RUN pip install --no-cache-dir -r requirements.lock

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "claimsense.main:app", "--host", "0.0.0.0", "--port", "8000"]
