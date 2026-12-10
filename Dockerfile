# Stage 1: build the SQLite database from the raw public files
FROM python:3.13-slim AS data
WORKDIR /src
RUN pip install --no-cache-dir pandas openpyxl
COPY raw ./raw
COPY scripts ./scripts
RUN python scripts/build_db.py

# Stage 2: the API + UI
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY --from=data /src/data/pharma.db ./data/pharma.db
ENV PORT=8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
