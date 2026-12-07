FROM python:3.12-slim

# libgomp1 is what numpy/pandas need for their threaded BLAS; ca-certificates for
# the outbound HTTPS calls to Yahoo/Dhan; curl only for the healthcheck below.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    MPLCONFIGDIR=/app/.cache/matplotlib

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# data/ holds data/stock_cache.db (price cache, watchlist, paper trades, Dhan
# credentials) and is mounted from a volume on Fly, so it survives restarts and
# redeploys. charts/ and .cache/ can stay in the container filesystem: the PNGs are
# regenerated on demand and matplotlib rebuilds its font cache.
#
# The image deliberately runs as root: a Fly volume is mounted root-owned, so a
# non-root user would not be able to write /app/data without an entrypoint chown.
RUN mkdir -p /app/data /app/charts /app/.cache/matplotlib

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD curl -fsS "http://127.0.0.1:${PORT}/healthz" || exit 1

CMD ["python", "web_app.py", "--host", "0.0.0.0", "--port", "8000"]
