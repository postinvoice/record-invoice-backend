FROM python:3.12-slim

WORKDIR /app/

# Use apt-get for Debian-based slim image to avoid musl-libc compatibility issues with python wheels (like cffi and cryptography).
RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata make \
    gcc g++ libc-dev libffi-dev libssl-dev \
    curl \
    python3-dev libjpeg-dev zlib1g-dev \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*



# Copy the rest of your application code into the container
COPY . /app

RUN curl -sSL https://install.python-poetry.org | POETRY_HOME=/opt/poetry python && \
    cd /usr/local/bin && \
    ln -s /opt/poetry/bin/poetry && \
    poetry config virtualenvs.create false

RUN pip install --no-cache-dir --upgrade pip setuptools wheel cffi cryptography

RUN poetry install --no-root --no-interaction --no-ansi

ENV PYTHONPATH=/app



ENV PYTHONPATH=/app

ENV TZ=Asia/Kathmandu

# CMD ["ls", "-la", "/app"]

# RUN chmod -R 755 app/logs
RUN chmod +x /app/entrypoint.sh

ENTRYPOINT [ "/app/entrypoint.sh" ]
# CMD ["manage.py","runserver","0.0.0.0:8000"]