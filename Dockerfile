# One container: FastAPI serves the API and the built React frontend on port 8080.
# macrodelta.db is derived from licensed GRID data, so it is never part of the image. It is read from DB_PATH at runtime.

FROM node:24-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/macrodelta.db
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -r backend/requirements.txt
COPY macrodelta/ macrodelta/
COPY backend/ backend/
COPY --from=frontend /build/dist frontend/dist
RUN useradd --system --uid 10001 --no-create-home macrodelta && mkdir /data
USER macrodelta
EXPOSE 8080
# IPv4 only on purpose: Fly Proxy reaches 0.0.0.0, while other machines in the organization connect over private IPv6
# and would bypass the proxy, which is what makes the Fly-Client-IP header trustworthy.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
