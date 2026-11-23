"""HTML status emails sent with smtplib, in the background, with retries."""

import logging
import smtplib
from concurrent.futures import ThreadPoolExecutor
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape

from django.conf import settings

from .decorators import retry
from .models import LeaveRequest

logger = logging.getLogger(__name__)

# A small shared pool: the HTTP request returns immediately and the email is
# sent by a worker thread. (For production you would use Celery/RQ instead.)
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="email")


def build_status_email(leave):
    subject = f"Your {leave.get_leave_type_display()} leave was {leave.status.lower()}"
    colour = "#1a7f37" if leave.status == "APPROVED" else "#cf222e"
    comment = (f"<p><strong>Comment:</strong> {escape(leave.review_comment)}</p>"
               if leave.review_comment else "")
    reviewer = escape(leave.reviewed_by.name) if leave.reviewed_by else "your manager"
    html = f"""\
<html><body style="font-family:Arial,sans-serif">
  <h2>Hello {escape(leave.employee.name)},</h2>
  <p>Your leave request has been
     <strong style="color:{colour}">{leave.status}</strong> by {reviewer}.</p>
  <table cellpadding="6" style="border-collapse:collapse;border:1px solid #ddd">
    <tr><td>Type</td><td>{leave.get_leave_type_display()}</td></tr>
    <tr><td>From</td><td>{leave.start_date}</td></tr>
    <tr><td>To</td><td>{leave.end_date}</td></tr>
    <tr><td>Days</td><td>{leave.days}</td></tr>
  </table>
  {comment}
</body></html>"""
    return subject, html


@retry(times=3, delay=2, exceptions=(smtplib.SMTPException, OSError), backoff=2)
def send_html_email(to_addr, subject, html):
    """Send one HTML email. Credentials come from environment variables via settings."""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to_addr
    msg.attach(MIMEText("Please view this email in an HTML-capable client.", "plain"))
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USER:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.SMTP_FROM, [to_addr], msg.as_string())
    logger.info("Sent '%s' to %s", subject, to_addr)


def send_status_email(leave_id):
    """Runs in a worker thread. Never raises: failures are logged."""
    if not settings.SMTP_HOST:
        logger.info("SMTP_HOST not set; skipping email for leave %s", leave_id)
        return
    try:
        leave = LeaveRequest.objects.select_related("employee", "reviewed_by").get(pk=leave_id)
        subject, html = build_status_email(leave)
        send_html_email(leave.employee.email, subject, html)
    except Exception:  # noqa: BLE001 - background job must not crash silently
        logger.exception("Giving up on status email for leave %s", leave_id)


def queue_status_email(leave_id):
    return _executor.submit(send_status_email, leave_id)
