FROM node:24-bookworm-slim AS frota
WORKDIR /frota
COPY frota360/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY frota360/ ./
RUN npm run build

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# System deps for Pillow fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frota /usr/local/bin/node /usr/local/bin/node
COPY --from=frota /frota /app/frota360
RUN node --version
COPY --from=docker.io/tailscale/tailscale:stable /usr/local/bin/tailscaled /app/tailscaled
COPY --from=docker.io/tailscale/tailscale:stable /usr/local/bin/tailscale /app/tailscale
RUN chmod +x /app/start.sh

# Run FastAPI using uvicorn which mounts the Flask app
CMD ["/app/start.sh"]
