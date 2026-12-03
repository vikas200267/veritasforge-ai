FROM python:3.12.10-bookworm@sha256:91487c05f87617b9d1165274c07a9b0040dfef21a855b5b418a0ebc6aa26c5de
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LANG=C.UTF-8
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends less \
    && rm -rf /var/lib/apt/lists/*
RUN git init -q && git remote add origin https://github.com/pallets/click.git \
    && git fetch --no-tags --depth 1 origin 8b19813f2bfca99f1018a587a8cf54fc959f2e5d \
    && git -c advice.detachedHead=false checkout -q --detach FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "8b19813f2bfca99f1018a587a8cf54fc959f2e5d" \
    && test -z "$(git status --porcelain)"
COPY verifier-requirements.txt /tmp/veritasforge-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/veritasforge-requirements.txt \
    && python -m pip install --no-cache-dir --no-deps --no-build-isolation -e .
