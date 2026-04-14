FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY webapp/frontend/package*.json ./
RUN npm ci
COPY webapp/frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scan_to_docx.py .
COPY webapp/backend ./webapp/backend
COPY --from=frontend /app/frontend/dist ./webapp/frontend/dist

ENV PORT=7860
ENV HOST=0.0.0.0
EXPOSE 7860

CMD ["uvicorn", "webapp.backend.main:app", "--host", "0.0.0.0", "--port", "7860"]
