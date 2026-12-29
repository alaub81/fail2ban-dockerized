FROM debian:trixie-slim AS os-packages

RUN apt-get update && \
  DEBIAN_FRONTEND=noninteractive apt-get upgrade -y && \
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  fail2ban python3-systemd iptables whois ca-certificates \
  msmtp-mta mailutils tzdata && \
  apt-get clean && rm -rf /var/lib/apt/lists/*

FROM os-packages AS runtime
COPY --chmod=0755 fail2ban-entrypoint.sh /usr/local/bin/fail2ban-entrypoint.sh
COPY --chmod=0755 healthcheck.sh /usr/local/bin/healthcheck.sh
COPY render_config.py /usr/local/lib/fail2ban/render_config.py
RUN mkdir -p /etc/fail2ban /var/lib/fail2ban /run/fail2ban && \
  printf '%s\n' '[DEFAULT]' 'loglevel = INFO' 'logtarget = STDOUT' \
  > /etc/fail2ban/fail2ban.local

HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=3 \
  CMD ["/usr/local/bin/healthcheck.sh"]
ENTRYPOINT ["/usr/local/bin/fail2ban-entrypoint.sh"]
