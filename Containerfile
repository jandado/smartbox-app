# Build a wheel from the committed source (the static bundle is checked in).
FROM python:3.14.10-slim AS build

ARG VERSION=0.1.0-rc.1
WORKDIR /src
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

# Runtime image. No Node, compiler or build backend is shipped.
FROM python:3.14.10-slim

ARG VERSION=0.1.0-rc.1
LABEL org.opencontainers.image.title="smartbox-app" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.description="A local window on the smartbox wire" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_CACHE_HOME=/data \
    HOME=/home/app

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --home-dir /home/app --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data /app/licenses \
    && chown -R app:app /data /app

COPY requirements.txt ./
# Runtime dependencies are the locked, hashed set used by the tests.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-deps /wheels/*.whl \
    && rm -rf /wheels \
    && chown -R app:app /app

COPY LICENSE THIRD_PARTY_NOTICES.md /app/licenses/

USER app
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"]

ENTRYPOINT ["smartbox-app", "serve", "--host", "0.0.0.0", "--port", "8765", "--no-browser", "--url-host", "localhost", "--no-auth", "--allow-non-loopback-no-auth", "--log-level", "INFO"]
