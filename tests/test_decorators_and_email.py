import smtplib
from datetime import date
from unittest import mock

import pytest

from leaves.decorators import retry


def test_retry_succeeds_after_transient_failures():
    calls = {"n": 0}

    @retry(times=3, delay=0)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("temporary")
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3


def test_retry_gives_up_and_reraises_and_ignores_other_exceptions():
    calls = {"n": 0}

    @retry(times=2, delay=0, exceptions=(ConnectionError,))
    def always_fails():
        calls["n"] += 1
        raise ConnectionError("down")

    with pytest.raises(ConnectionError):
        always_fails()
    assert calls["n"] == 2

    @retry(times=5, delay=0, exceptions=(ConnectionError,))
    def wrong_kind():
        calls["n"] += 1
        raise ValueError("not retryable")

    calls["n"] = 0
    with pytest.raises(ValueError):
        wrong_kind()
    assert calls["n"] == 1


def test_retry_waits_with_delay(monkeypatch):
    sleeps = []
    monkeypatch.setattr("leaves.decorators.time.sleep", sleeps.append)

    @retry(times=3, delay=1.5, backoff=2)
    def fails():
        raise OSError

    with pytest.raises(OSError):
        fails()
    assert sleeps == [1.5, 3.0]


@pytest.mark.django_db
def test_status_email_is_html_uses_env_settings_and_retries(employee, manager, make_leave, settings, monkeypatch):
    from leaves import emails

    settings.SMTP_HOST, settings.SMTP_PORT = "smtp.test", 2525
    settings.SMTP_USER, settings.SMTP_PASSWORD = "bot", "secret"
    monkeypatch.setattr("leaves.decorators.time.sleep", lambda s: None)

    leave = make_leave(employee, date(2026, 3, 1), date(2026, 3, 2), status="APPROVED", reviewed_by=manager)
    smtp = mock.MagicMock()
    server = smtp.return_value.__enter__.return_value
    server.sendmail.side_effect = [smtplib.SMTPServerDisconnected("blip"), None]  # fail once, then succeed

    with mock.patch("leaves.emails.smtplib.SMTP", smtp):
        emails.send_status_email(leave.pk)

    smtp.assert_called_with("smtp.test", 2525, timeout=10)
    server.login.assert_called_with("bot", "secret")
    assert server.sendmail.call_count == 2
    raw = server.sendmail.call_args.args[2]
    assert "text/html" in raw and "APPROVED" in raw and "arun@example.com" in raw
