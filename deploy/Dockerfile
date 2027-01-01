FROM python:3.12-slim

LABEL org.opencontainers.image.title="CoreMemory Hybrid Hub" \
      org.opencontainers.image.authors="Hüseyin Pehlivan <https://huseyinpehlivan.com>" \
      org.opencontainers.image.url="https://pehlivancore.com" \
      org.opencontainers.image.source="https://github.com/Huseyinpehlivan/corememory" \
      org.opencontainers.image.licenses="MIT"

RUN useradd --create-home --shell /bin/bash coremem
WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir -e . && mkdir -p /app/data && chown -R coremem:coremem /app

USER coremem
ENV PYTHONPATH=/app/src \
    COREMEMORY_DB=/app/data/corememory.db

EXPOSE 3015
CMD ["python", "-m", "corememory", "hub", "--host", "0.0.0.0", "--port", "3015"]
