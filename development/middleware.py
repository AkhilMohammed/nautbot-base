from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.middleware import RemoteUserMiddleware as RemoteUserMiddleware_
from django.db import ProgrammingError
from django.http import Http404
from django.urls import resolve
from django.urls.exceptions import Resolver404
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

from nautobot.core.api.utils import is_api_request, rest_api_server_error
from nautobot.core.authentication import (
    assign_groups_to_user,
    assign_permissions_to_user,
)
from nautobot.core.settings_funcs import (
    ldap_auth_enabled,
    remote_auth_enabled,
    sso_auth_enabled,
)
from nautobot.core.views import server_error
from nautobot.extras.choices import ObjectChangeEventContextChoices
from nautobot.extras.context_managers import web_request_context
from django.core.cache import cache
from django.http import JsonResponse, HttpResponse
import time
from nautobot.custom_helpers import sanitize_html

import logging
from django.http import HttpResponse


logger = logging.getLogger(__name__)


class RemoteUserMiddleware(RemoteUserMiddleware_):
    """
    Custom implementation of Django's RemoteUserMiddleware which allows for a user-configurable HTTP header name.
    """

    force_logout_if_no_header = False

    @property
    def header(self):
        return settings.REMOTE_AUTH_HEADER

    def process_request(self, request):
        # Bypass middleware if remote authentication is not enabled
        if not remote_auth_enabled(auth_backends=settings.AUTHENTICATION_BACKENDS):
            return None

        return super().process_request(request)


class ExternalAuthMiddleware(MiddlewareMixin):
    """
    Custom implementation of Django's AuthenticationMiddleware used to set permissions for
    remotely-authenticated users.

    This must inherit from `MiddlewareMixin` to support Django middleware magic.
    """

    def process_request(self, request):
        # Bypass middleware if external authentication is not enabled
        # Session middleware handles attaching the user to the request
        backends_enabled = (
            remote_auth_enabled(auth_backends=settings.AUTHENTICATION_BACKENDS),
            sso_auth_enabled(auth_backends=settings.AUTHENTICATION_BACKENDS),
            ldap_auth_enabled(auth_backends=settings.AUTHENTICATION_BACKENDS),
        )
        if not any(backends_enabled) or not request.user.is_authenticated:
            return

        if settings.EXTERNAL_AUTH_DEFAULT_GROUPS:
            # Assign default groups to the user
            assign_groups_to_user(request.user, settings.EXTERNAL_AUTH_DEFAULT_GROUPS)

        if settings.EXTERNAL_AUTH_DEFAULT_PERMISSIONS:
            # Assign default object permissions to the user
            assign_permissions_to_user(request.user, settings.EXTERNAL_AUTH_DEFAULT_PERMISSIONS)


class ObjectChangeMiddleware:
    """
    This middleware performs three functions in response to an object being created, updated, or deleted:

        1. Create an ObjectChange to reflect the modification to the object in the changelog.
        2. Enqueue any relevant webhooks.
        3. Increment the metric counter for the event type.

    The post_save and post_delete signals are employed to catch object modifications, however changes are recorded a bit
    differently for each. Objects being saved are cached into thread-local storage for action *after* the response has
    completed. This ensures that serialization of the object is performed only after any related objects (e.g. tags)
    have been created. Conversely, deletions are acted upon immediately, so that the serialized representation of the
    object is recorded before it (and any related objects) are actually deleted from the database.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Determine the resolved path of the request that initiated the change
        try:
            change_context_detail = resolve(request.path).view_name
        except Resolver404:
            change_context_detail = ""

        # Bypass change logging for health check requests to prevent database connection exhaustion
        if change_context_detail == "health_check:health_check_home":
            response = self.get_response(request)
            return response

        # Process the request with change logging enabled
        with web_request_context(
            request.user,
            context_detail=change_context_detail,
            context=ObjectChangeEventContextChoices.CONTEXT_WEB,
            request=request,
        ):
            response = self.get_response(request)

        return response


class ExceptionHandlingMiddleware:
    """
    Intercept certain exceptions which are likely indicative of installation issues and provide helpful instructions
    to the user.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        # Don't catch exceptions when in debug mode
        if settings.DEBUG:
            return None

        # Ignore Http404s (defer to Django's built-in 404 handling)
        if isinstance(exception, Http404):
            return None

        # Handle exceptions that occur from REST API requests
        if is_api_request(request):
            return rest_api_server_error(request)

        # Determine the type of exception. If it's a common issue, return a custom error page with instructions.
        custom_template = None
        if isinstance(exception, ProgrammingError):
            custom_template = "exceptions/programming_error.html"
        elif isinstance(exception, ImportError):
            custom_template = "exceptions/import_error.html"
        elif isinstance(exception, PermissionError):
            custom_template = "exceptions/permission_error.html"

        # Return a custom error message, or fall back to Django's default 500 error handling
        if custom_template:
            return server_error(request, template_name=custom_template)

        return None


class UserDefinedTimeZoneMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            if tzname := request.user.get_config("timezone"):
                timezone.activate(ZoneInfo(tzname))
            else:
                timezone.deactivate()
        return self.get_response(request)
    
    
class SanitizePostMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.method == 'POST':
            sanitized_post = {}
            for key, value in request.POST.items():
                sanitized_value = self.sanitize(value)
                sanitized_post[key] = sanitized_value

            # Rebuild immutable POST dict with sanitized data
            request.POST = QueryDict('', mutable=True)
            request.POST.update(sanitized_post)

    def sanitize(self, value):
        if isinstance(value, str):
            # Strip leading/trailing spaces and sanitize HTML
            return sanitize_html(value.strip())
        return value
    
class SecurityHeadersMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        response["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net;"
            "img-src 'self' data: https://hcltech.com https://www.hcltech.com; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
        )
        response["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), interest-cohort=()"
        )
        response["Cross-Origin-Embedder-Policy"] = "require-corp"
        response["Cross-Origin-Resource-Policy"] = "same-origin"
        return response
    
    def __call__(self, request):
        response = self.get_response(request)
        # Remove or modify headers
        response.headers.pop('Server', None)
        response.headers.pop('X-Powered-By', None)
        return response

    


class BlockHttpMethodsMiddleware:
    ALLOWED_METHODS = {"GET", "POST", "PUT","PATCH","DELETE","HEAD"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in self.ALLOWED_METHODS:
            return HttpResponseNotAllowed(self.ALLOWED_METHODS)
        return self.get_response(request)
    




class GlobalRateLimitMiddleware(MiddlewareMixin):
    """
    Global request rate limiting middleware.

    This middleware applies rate limiting to *all* incoming HTTP requests
    (UI, admin, API), independent of Django REST Framework throttling.
    """

    def process_request(self, request):
        # If no global rate limit configured, do nothing
        if not getattr(settings, "GLOBAL_RATE_LIMIT", None) and not getattr(
            settings, "GLOBAL_RATE_LIMITS", None
        ):
            return None

        identity, scope = self._get_identity(request)

        if not identity:
            return None

        allowed = self._check_rate_limit(identity, scope)

        if not allowed:
            logger.warning("Rate limit exceeded for %s (%s)", identity, scope)
            return HttpResponse(
                "Too Many Requests",
                status=429,
            )

        return None

    # -----------------------------
    # Identity resolution
    # -----------------------------
    def _get_identity(self, request):
        """
        Determine who is making the request.

        Returns:
            (identity_key, scope)
        """

        if request.user.is_authenticated:
            return f"user:{request.user.pk}", "authenticated"

        # Anonymous users → IP based
        ip = self._get_client_ip(request)
        if ip:
            return f"ip:{ip}", "anonymous"

        return None, None

    def _get_client_ip(self, request):
        """
        Resolve client IP address.
        """
        xff = request.META.get("HTTP_X_FORWARDED_FOR")
        if xff:
            return xff.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR")

    # -----------------------------
    # Rate limiting logic
    # -----------------------------
    def _check_rate_limit(self, identity, scope):
        """
        Apply rate limiting using Django cache.
        """

        # Per-scope limits override global
        scope_limits = getattr(settings, "GLOBAL_RATE_LIMITS", {})
        if scope in scope_limits:
            rate = scope_limits[scope]
            burst = 0
        else:
            config = getattr(settings, "GLOBAL_RATE_LIMIT", {})
            rate = config.get("rate")
            burst = config.get("burst", 0)

        if not rate:
            return True

        max_requests, period = self._parse_rate(rate)
        cache_key = f"global-rate:{identity}"

        now = int(time.time())
        window_start = now - period

        history = cache.get(cache_key, [])

        # Remove expired entries
        history = [ts for ts in history if ts > window_start]

        if len(history) >= max_requests + burst:
            return False

        history.append(now)
        cache.set(cache_key, history, timeout=period)

        return True

    # -----------------------------
    # Helpers
    # -----------------------------
    def _parse_rate(self, rate):
        """
        Convert '10/m', '100/h', etc into (count, seconds)
        """
        count, unit = rate.split("/")
        count = int(count)

        if unit == "s":
            return count, 1
        if unit == "m":
            return count, 60
        if unit == "h":
            return count, 3600
        if unit == "d":
            return count, 86400

        raise ValueError(f"Invalid rate limit unit: {unit}")
