"""Optional SMTP delivery. Only generic alerts leave CampusDrop."""

import os, ssl, smtplib, time
from email.message import EmailMessage
from storage import connect


def mail_enabled():
    return all(
        os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
    )


def send_mail(address):
    msg = EmailMessage()
    msg["Subject"] = "CampusDrop parcel update"
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = address
    msg.set_content(
        "There is a parcel update. Open your campus parcel dashboard to review the activity."
    )
    with smtplib.SMTP(
        os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=8
    ) as client:
        client.starttls(context=ssl.create_default_context())
        client.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        client.send_message(msg)


def deliver(path):
    if not mail_enabled():
        return
    t = int(time.time())
    with connect(path) as db:
        batch = db.all(
            """SELECT n.id,n.attempts,u.email FROM notifications n JOIN users u ON u.id=n.uid
         JOIN events e ON e.id=n.eid WHERE n.sent IS NULL AND n.attempts<5 AND n.next_try<=?
         AND u.enabled=1 AND u.email IS NOT NULL AND e.ts>? ORDER BY n.id LIMIT 10"""
            + db.lock,
            t,
            t - 86400,
        )
        for item in batch:
            db.run(
                "UPDATE notifications SET attempts=attempts+1,next_try=? WHERE id=?",
                t + 120 * 2 ** item["attempts"],
                item["id"],
            )
    for item in batch:
        try:
            send_mail(item["email"])
        except (OSError, ValueError, smtplib.SMTPException):
            continue
        with connect(path) as db:
            db.run(
                "UPDATE notifications SET sent=? WHERE id=?",
                int(time.time()),
                item["id"],
            )
