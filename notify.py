import os

import requests


def send_email(subject, html):
    response = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
        json={
            "from": "Job Agent <onboarding@resend.dev>",
            "to": [os.environ["NOTIFY_EMAIL"]],
            "subject": subject,
            "html": html,
        },
        timeout=30,
    )
    response.raise_for_status()


if __name__ == "__main__":
    send_email(
        "Test from job-agent", "<p>If you can read this, the notification works.</p>"
    )
    print("Test email sent.")
