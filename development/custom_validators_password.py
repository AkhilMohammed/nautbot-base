import re
from django.core.exceptions import ValidationError

class AlphanumericPasswordValidator:
    def validate(self, password, user=None):
        if not re.match(r'^(?=.*[A-Za-z])(?=.*\d)[A-Za-z\d@#$!%*?&._-]+$', password):
            raise ValidationError(
                "Password must contain letters, numbers, and may include special characters (@#$!%*?&._-)."
            )

    def get_help_text(self):
        return (
            "Your password must contain letters, numbers, "
            "and may include special characters (@#$!%*?&._-)."
        )
