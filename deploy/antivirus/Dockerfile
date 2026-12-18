FROM clamav/clamav:1.5.5-debian13-slim@sha256:5d5e5c417136d53eb326985c8cb7b39427e8cd70f1d8d1ab039622d80322e7cf

RUN rm -rf /var/lib/apt/lists/* \
    && find /etc/apt -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -i -e 's|http://deb.debian.org/|https://deb.debian.org/|g' -e 's|http://security.debian.org/|https://security.debian.org/|g' {} + \
    && apt-get -o APT::Update::Error-Mode=any -o Acquire::Retries=3 update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends --only-upgrade login.defs passwd \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /signatures \
    && chown clamav:clamav /signatures

# The Compose entrypoint only refreshes signatures; it does not run the
# upstream root initialization script, so the volume must be writable by this
# user from its first copy-up.
USER clamav:clamav
