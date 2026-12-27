# Turntable 3D simulation - only Python (the standard library) and static files, nothing is compiled.
# The same file for the Raspberry Pi 4 (arm64 / armv7) and for x86.
FROM python:3.13-slim

WORKDIR /app
COPY server.py ./
COPY web ./web
COPY models ./models
# permissions independent of the source files (after copying from a Mac they may be owner-only) - the app runs without root
RUN chmod -R a+rX,go-w /app

ENV VSA3D_HOST=0.0.0.0 \
    VSA_CONFIG_DIR=/data \
    VSA3D_MODELS=/models \
    VSA3D_USER_MODELS=/models-users \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# no root; in docker-compose.yaml the UID/GID of the owner of the mounted folders can be set
USER 1000:1000
EXPOSE 8642

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8642/api/version', timeout=4)"]

CMD ["python3", "server.py", "--no-browser", "--port", "8642"]
