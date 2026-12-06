FROM node:22-alpine AS console
WORKDIR /app
COPY web/package*.json ./
RUN npm ci
COPY web/ .
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bridge bridge
COPY scenarios scenarios
COPY --from=console /app/dist web/dist
USER 65534
CMD ["uvicorn", "bridge.api:app", "--host", "0.0.0.0", "--port", "8098"]
