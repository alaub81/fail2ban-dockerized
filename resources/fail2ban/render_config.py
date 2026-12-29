#!/usr/bin/env python3
"""Render managed defaults and optional mail configuration without exposing secrets."""

import os
from pathlib import Path
import re


def value(env, name, default=""):
    text = env.get(name, default)
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError(f"{name} must be a single line without control characters")
    return text


def render(root=Path("/"), env=None):
    env = os.environ if env is None else env
    mail = value(env, "F2B_MAIL_ENABLED", "off")
    if mail not in {"on", "off"}:
        raise ValueError("F2B_MAIL_ENABLED must be on or off")
    delay = value(env, "F2B_WAIT_BEFORE_START", "0")
    if not re.fullmatch(r"[0-9]+", delay) or int(delay) > 3600:
        raise ValueError("F2B_WAIT_BEFORE_START must be 0..3600 seconds")
    # jail.d/*.local remains the operator-owned, higher-priority override layer.
    jail = root / "etc/fail2ban/jail.local"
    jail.parent.mkdir(parents=True, exist_ok=True)
    action = "action_mwl" if mail == "on" else "action_"
    jail.write_text(
        "[DEFAULT]\nbackend = systemd\nbantime = 1h\nfindtime = 10m\nmaxretry = 5\n"
        "bantime.increment = true\nignoreip = 127.0.0.1/8 ::1\ndestemail = root\n"
        f"action = %({action})s\n",
        encoding="utf-8",
    )
    # Existing custom mail actions can also use an explicitly configured relay.
    if mail == "off" and not env.get("MSMTP_HOST"):
        for name in ("msmtprc", "msmtp-aliases"):
            (root / "etc" / name).unlink(missing_ok=True)
        return
    settings = {
        "host": value(env, "MSMTP_HOST"),
        "port": value(env, "MSMTP_PORT", "587"),
        "auth": value(env, "MSMTP_AUTH", "on"),
        "from": value(env, "MSMTP_FROM"),
        "user": value(env, "MSMTP_USER"),
        "maildomain": value(env, "MSMTP_MAILDOMAIN", "localhost"),
        "tls": value(env, "MSMTP_TLS", "on"),
        "tls_starttls": value(env, "MSMTP_STARTTLS", "on"),
    }
    for key in ("auth", "tls", "tls_starttls"):
        if settings[key] not in {"on", "off"}:
            raise ValueError(f"Invalid SMTP switch: {key}")
    if not settings["port"].isdigit() or not 1 <= int(settings["port"]) <= 65535:
        raise ValueError("MSMTP_PORT must be 1..65535")
    for key in ("host", "from"):
        if not settings[key]:
            raise ValueError(f"SMTP {key} is required when mail is configured")
    password = value(env, "MSMTP_PASSWORD")
    secret_file = value(env, "MSMTP_PASSWORD_FILE")
    if password and secret_file:
        raise ValueError("Set only one of MSMTP_PASSWORD and MSMTP_PASSWORD_FILE")
    if secret_file:
        # Read errors must not disclose the file contents or password.
        try:
            password = Path(secret_file).read_text(encoding="utf-8").removesuffix("\n")
        except (OSError, UnicodeError) as error:
            raise ValueError("Cannot read MSMTP_PASSWORD_FILE") from error
        password = value({"secret": password}, "secret")
        if not password:
            raise ValueError("MSMTP_PASSWORD_FILE is empty")
    if settings["auth"] == "on" and (not settings["user"] or not password):
        raise ValueError("SMTP authentication requires MSMTP_USER and a password")
    recipient = value(env, "F2B_DESTEMAIL")
    if not recipient:
        raise ValueError("F2B_DESTEMAIL is required when mail is configured")

    def quote(text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    config = "defaults\nlogfile /dev/stdout\naccount default\n"
    config += "".join(f"{key} {quote(text)}\n" for key, text in settings.items())
    if password:
        config += f"password {quote(password)}\n"
    config += "aliases /etc/msmtp-aliases\n"
    for name, content in (
        ("msmtprc", config),
        ("msmtp-aliases", f"root: {recipient}\ndefault: {recipient}\n"),
    ):
        path = root / "etc" / name
        # Open with private permissions before writing any credential bytes.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)


if __name__ == "__main__":
    try:
        render()
    except (OSError, ValueError) as error:
        raise SystemExit(f"entrypoint: configuration failed: {error}") from error
