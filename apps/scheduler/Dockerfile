FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SCHEDULER_PORT=8100
WORKDIR /app
COPY requirements.txt ./
RUN rm -rf /var/lib/apt/lists/* \
    && find /etc/apt -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -i -e 's|http://deb.debian.org/|https://deb.debian.org/|g' -e 's|http://security.debian.org/|https://security.debian.org/|g' {} + \
    && apt-get -o APT::Update::Error-Mode=any -o Acquire::Retries=3 update \
    && apt-get install -y --no-install-recommends --only-upgrade libc6 libc-bin libpam0g libssl3t64 openssl libzstd1 zlib1g login.defs passwd \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --requirement requirements.txt \
    && pip uninstall -y setuptools \
    && pip check \
    && pip uninstall -y pip
COPY analyzer.py preference_compiler.py solver.py server.py ./
EXPOSE 8100
USER 10001:10001
CMD ["python", "server.py"]
