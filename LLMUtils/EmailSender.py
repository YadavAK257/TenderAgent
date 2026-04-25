"""
EmailSender.py
==============
SMTP email sending utility for the Tender AI System.
Supports sending from one sender to multiple vendor recipients,
with optional base64-encoded file attachments.
"""
import smtplib
import base64
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders


class EmailSender:
    """Send emails via SMTP (TLS) with optional attachments."""

    def __init__(self, smtp_host: str, smtp_port: int, sender_email: str, sender_password: str):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.sender_email = sender_email
        self.sender_password = sender_password

    def send_email(
        self,
        to_emails: list,
        subject: str,
        body: str,
        html_body: str = None,
        cc_emails: list = None,
        attachments: list = None,
    ) -> dict:
        """
        Send an email (plain text or HTML) with optional attachments.
        """
        if not to_emails:
            return {"success": False, "message": "No recipient email addresses provided."}

        try:
            msg = MIMEMultipart("alternative" if html_body else "mixed")
            msg["From"] = self.sender_email
            msg["To"] = ", ".join(to_emails)
            msg["Subject"] = subject
            if cc_emails:
                msg["Cc"] = ", ".join(cc_emails)

            if html_body:
                # If there are attachments, we need a mixed root, and an alternative sub-part
                if attachments:
                    root_msg = MIMEMultipart("mixed")
                    root_msg["From"] = msg["From"]
                    root_msg["To"] = msg["To"]
                    root_msg["Subject"] = msg["Subject"]
                    if "Cc" in msg:
                        root_msg["Cc"] = msg["Cc"]
                    
                    alt_part = MIMEMultipart("alternative")
                    alt_part.attach(MIMEText(body, "plain"))
                    alt_part.attach(MIMEText(html_body, "html"))
                    root_msg.attach(alt_part)
                    msg = root_msg
                else:
                    msg.attach(MIMEText(body, "plain"))
                    msg.attach(MIMEText(html_body, "html"))
            else:
                msg.attach(MIMEText(body, "plain"))

            # Attachments (base64-encoded)
            if attachments:
                for att in attachments:
                    try:
                        file_data = base64.b64decode(att.get("base64", ""))
                        filename = att.get("filename", "attachment.pdf")
                        mimetype = att.get("mimetype", "application/octet-stream")

                        main_type, sub_type = mimetype.split("/", 1) if "/" in mimetype else ("application", "octet-stream")

                        part = MIMEBase(main_type, sub_type)
                        part.set_payload(file_data)
                        encoders.encode_base64(part)
                        part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
                        msg.attach(part)
                    except Exception as e:
                        print(f"[EmailSender] Attachment error ({att.get('filename')}): {e}")

            all_recipients = list(to_emails)
            if cc_emails:
                all_recipients.extend(cc_emails)

            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(self.sender_email, self.sender_password)
                server.sendmail(self.sender_email, all_recipients, msg.as_string())

            recipient_str = ", ".join(to_emails)
            att_count = len(attachments) if attachments else 0
            msg_text = f"Email sent successfully to {recipient_str}"
            if att_count:
                msg_text += f" with {att_count} attachment(s)"

            print(f"[Email] Sent to {recipient_str} — Subject: {subject}")
            return {"success": True, "message": msg_text}

        except smtplib.SMTPAuthenticationError:
            return {
                "success": False,
                "message": (
                    "SMTP authentication failed. Check your email and password. "
                    "For Gmail, use an App Password (not your regular password)."
                ),
            }
        except smtplib.SMTPException as e:
            return {"success": False, "message": f"SMTP error: {str(e)}"}
        except Exception as e:
            return {"success": False, "message": f"Email sending failed: {str(e)}"}
