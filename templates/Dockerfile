FROM @IMAGE@
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LANG=C.UTF-8
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends less \
    && rm -rf /var/lib/apt/lists/*
RUN git init -q && git remote add origin @URL@ \
    && git fetch --no-tags --depth 1 origin @COMMIT@ \
    && git -c advice.detachedHead=false checkout -q --detach FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "@COMMIT@" \
    && test -z "$(git status --porcelain)"
COPY verifier-requirements.txt /tmp/veritasforge-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/veritasforge-requirements.txt \
    && python -m pip install --no-cache-dir --no-deps --no-build-isolation -e .
