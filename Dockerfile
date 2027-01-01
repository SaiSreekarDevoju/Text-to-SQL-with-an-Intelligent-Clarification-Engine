FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends nginx libstdc++6 && rm -rf /var/lib/apt/lists/* && useradd -m -u 10001 intentsql
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web --chown=intentsql /web/.next/standalone /web
COPY --from=web /web/.next/static /web/.next/static
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=intentsql backend/ .
COPY datasets/ /srv/datasets/
COPY nginx.conf /etc/nginx/nginx.conf
COPY launch.py .
RUN chown intentsql /srv/backend
USER intentsql
RUN python -c "from app.explore import industries,demo; [demo(k).dispose() for k in industries]"
ENV PYTHONUNBUFFERED=1 NEXT_TELEMETRY_DISABLED=1
EXPOSE 10000
CMD ["python","launch.py"]
