# Build deps
FROM dhi.io/python:3.15-alpine3.23-dev AS builder

RUN apk add --no-cache \
      build-base \
      python3-dev \
      musl-dev \
      libffi-dev \
      openssl-dev \
      git

COPY requirements.txt .

RUN pip install -U pip && \
    pip install --no-cache-dir --target=/install -r requirements.txt && \
    find /install -name '*.so' -exec strip --strip-unneeded {} + && \
    rm -rf /install/bin /install/discord/bin \
           /install/jsonschema/tests /install/jsonschema/benchmarks \
           /install/referencing/tests /install/jsonschema_specifications/tests && \
    find /install \( -name '*.c' -o -name '*.pyx' -o -name '*.pxd' -o -name '*.h' \) -delete

# Prod image
FROM dhi.io/python:3.15-alpine3.23

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY --from=builder /install /usr/lib/python3.15/site-packages
COPY --chown=65532:65532 ReQuest /app/ReQuest

ARG VERSION=unknown
ENV VERSION=${VERSION}

USER 65532

CMD ["python", "-m", "ReQuest.bot"]
