"""Custom signals and handlers for the core Nautobot application."""

import contextlib
from functools import wraps
import inspect
import logging

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.core.cache import cache
from django.dispatch import receiver, Signal
import redis.exceptions

# from django.contrib.auth import get_user_model
# from django.db.models.signals import pre_save, post_save
# from django.contrib.auth.signals import password_changed

nautobot_database_ready = Signal()
"""
Signal sent to all installed apps and plugins after the database is ready.

Specifically this is triggered by the Django built-in `post_migrate` signal,
i.e., after `nautobot-server migrate` or `nautobot-server post_upgrade` commands are run.

In other words, this signal is **not** emitted during the actual server execution; rather it is emitted
when setting up the database prior to running the server.

The intended purpose of this signal is for apps and plugins that need to populate or modify the database contents
(**not** the database schema itself!), for example to ensure the existence of certain CustomFields, Jobs,
Relationships, etc.
"""


@receiver(user_logged_in)
def user_logged_in_signal(sender, request, user, **kwargs):
    """Generate a log message when a user logs in through the web ui"""
    logger = logging.getLogger("nautobot.auth.login")
    logger.info(f"User {user} successfully authenticated")


@receiver(user_logged_out)
def user_logged_out_signal(sender, request, user, **kwargs):
    """Generate a log message when a user logs out from the web ui"""
    logger = logging.getLogger("nautobot.auth.logout")
    logger.info(f"User {user} has logged out")


def disable_for_loaddata(signal_handler):
    """
    Return early from the given signal handler if triggered during a `nautobot-server loaddata` call.

    Necessary because for whatever reason, Django's `m2m_changed` signal lacks a `raw` flag and so there's no easy way
    to tell whether any given m2m_changed signal handler is being called from loaddata otherwise.

    Copied shamelessly from https://code.djangoproject.com/ticket/8399#comment:7
    """

    @wraps(signal_handler)
    def wrapper(*args, **kwargs):
        """Return early if loaddata is part of the stack."""
        for fr in inspect.stack():
            if inspect.getmodulename(fr[1]) == "loaddata":
                return
        signal_handler(*args, **kwargs)

    return wrapper


def invalidate_max_depth_cache(sender, **kwargs):
    """
    Clear the appropriate TreeManager.max_depth cache as the create/update/delete may have changed the tree.

    Note that this signal is connected in `TreeModel.__init_subclass__()` so as to only apply to those models.
    """
    from nautobot.core.models.tree_queries import TreeManager, TreeNode

    if not isinstance(sender.objects, TreeManager):
        return

    # If the instance is a TreeNode, and it has siblings, skip invalidating the cache.
    instance = kwargs.get("instance", None)
    if isinstance(instance, TreeNode):
        try:
            parent = getattr(instance, "parent", None)
        except instance.DoesNotExist:
            parent = None
        if parent and getattr(parent, "children", None) and parent.children.count() > 1:
            # TreeNode has siblings, depth can't change
            return

    with contextlib.suppress(redis.exceptions.ConnectionError):
        cache.delete(sender.objects.max_depth_cache_key)
        
@receiver(user_logged_in)
def logout_other_sessions(sender, request, user, **kwargs):
    import logging
    from django.contrib.sessions.models import Session
    from django.utils import timezone

    logger = logging.getLogger("nautobot.auth.logout_others")
    logger.debug(f"Triggering logout_other_sessions for user {user} in session {request.session.session_key}")

    try:
        current_session_key = request.session.session_key
        if not current_session_key:
            logger.warning(f"No session key found for user {user}. Aborting session cleanup.")
            return

        sessions = Session.objects.filter(expire_date__gt=timezone.now())
        for session in sessions:
            data = session.get_decoded()
            sid = session.session_key
            uid = data.get('_auth_user_id')
            logger.debug(f"Examining session {sid} → user {uid}")

            if uid == str(user.id) and sid != current_session_key:
                logger.info(f"Deleting session {sid} for user {user}")
                session.delete()

    except Exception as e:
        logger.error(f"Exception in logout_other_sessions: {e}", exc_info=True)
        

# @receiver(pre_save)
# def enforce_unique_email(sender, instance, **kwargs):
#     User = get_user_model()
#     if sender is not User:
#         return

#     if not instance.email:
#         return

#     qs = User.objects.filter(email__iexact=instance.email)
#     if instance.pk:
#         qs = qs.exclude(pk=instance.pk)

#     if qs.exists():
#         raise ValidationError(
#             {"email": "A user with this email address already exists."}
#         )
        


# @receiver(pre_save)
# def cache_old_user_values(sender, instance, **kwargs):
#     UserModel = get_user_model()
#     if sender is not UserModel:
#         return

#     if not instance.pk:
#         return

#     try:
#         old = sender.objects.get(pk=instance.pk)
#     except sender.DoesNotExist:
#         return

#     instance._old_email = old.email


# @receiver(post_save)
# def notify_email_change(sender, instance, created, **kwargs):
#     UserModel = get_user_model()
#     if sender is not UserModel or created:
#         return

#     if hasattr(instance, "_old_email") and instance.email != instance._old_email:
#         from nautobot.custom_helpers import send_email

#         send_email(
#             to_email=instance._old_email,
#             subject="Your account email was changed",
#             template_name="emails/user_email_changed.html",
#             context={
#                 "username": instance.username,
#                 "old_email": instance._old_email,
#                 "new_email": instance.email,
#             },
#             action_name="Email changed",
#         )


# @receiver(password_changed)
# def notify_password_change(sender, user, **kwargs):
#     """
#     Fired only when Django knows the RAW password.
#     Safe and correct place to send password change emails.
#     """
#     from nautobot.custom_helpers import send_email

#     send_email(
#         to_email=user.email,
#         subject="Your account password was changed",
#         template_name="emails/user_password_changed.html",
#         context={
#             "username": user.username,
#         },
#         action_name="Password changed",
#     )