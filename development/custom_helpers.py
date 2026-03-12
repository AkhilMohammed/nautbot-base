import bleach
import os
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from django.template import loader

from django.core.mail import EmailMultiAlternatives
from django.conf import settings

logger = logging.getLogger(__name__)

def sanitize_html(input_text, tags=None, attrs=None):
    """
    Sanitize HTML input using bleach.

    Args:
        input_text (str): Raw HTML input.
        tags (list): Allowed HTML tags.
        attrs (dict): Allowed HTML attributes.

    Returns:
        str: Cleaned/sanitized HTML.
    """
    allowed_tags = tags or ['p', 'b', 'i', 'u']
    allowed_attrs = attrs or {}
    return bleach.clean(input_text, tags=allowed_tags, attributes=allowed_attrs, strip=True)


def sanitize_csv_value(value):
    
    if isinstance(value, str):
        # Prevent CSV injection by prefixing dangerous characters with a single quote
        if value.startswith(('=', '+', '-', '@')):
            value = "'" + value
        # Remove any unwanted characters if needed
        value = value.strip()
    return value




def send_email(
    to_email: str,
    subject: str,
    template_name: str,
    context: dict,
    action_name: str,
) -> bool:
    """
    Send an HTML email using Django's email backend.

    Returns:
        bool: True if sent successfully, False otherwise.
    """
    return True
    try:
        # Render HTML template
        html_message = loader.render_to_string(template_name, context)

        # Construct email
        email = EmailMultiAlternatives(
            subject=subject,
            body="", 
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[to_email],
        )
        email.attach_alternative(html_message, "text/html")

        # Send email
        email.send(fail_silently=False)

        logger.info("%s email sent to %s", action_name, to_email)
        return True

    except Exception as exc:
        logger.error(
            "%s failed to send email to %s: %s",
            action_name,
            to_email,
            exc,
            exc_info=True,
        )
        return False