"""Custom signals and handlers for the core Nautobot application."""

import contextlib
from functools import wraps
import inspect
import logging

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.core.cache import cache
from django.dispatch import receiver, Signal
import redis.exceptions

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
    """Log out all other sessions for this user when they log in."""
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


# ==============================================================================
# CELERY TASK SIGNALS - CRITICAL FOR JOB EXECUTION
# ==============================================================================

from celery import signals as celery_signals
from django.utils import timezone


@celery_signals.task_prerun.connect
def task_prerun_handler(sender=None, task_id=None, task=None, args=None, kwargs=None, **extra_kwargs):
    """Handle Celery task_prerun signal - update job status to STARTED."""
    from nautobot.extras.models import JobResult
    
    logger = logging.getLogger("nautobot.core.celery")
    
    try:
        # Try to find JobResult by task_id
        job_result = JobResult.objects.filter(id=task_id).first()
        
        if job_result:
            logger.debug(f"Task {task_id} starting - job: {job_result.name}")
            job_result.status = 'STARTED'
            job_result.date_started = timezone.now()
            
            # Set task_name if not already set
            if not job_result.task_name and task:
                job_result.task_name = task.name
                logger.debug(f"Set task_name to: {task.name}")
            
            # Update task_kwargs if provided and not already set
            if kwargs and (not job_result.task_kwargs or job_result.task_kwargs == {}):
                # Filter out internal Celery kwargs and convert UUIDs to strings
                clean_kwargs = {}
                for k, v in kwargs.items():
                    if not k.startswith('_') and k not in ['task_id', 'chord', 'callbacks', 'errbacks']:
                        # Convert UUID objects to strings for JSON serialization
                        if hasattr(v, 'hex'):  # UUID object
                            clean_kwargs[k] = str(v)
                        elif hasattr(v, 'pk'):  # Model instance
                            clean_kwargs[k] = str(v.pk)
                        else:
                            clean_kwargs[k] = v
                
                if clean_kwargs:
                    job_result.task_kwargs = clean_kwargs
                    logger.debug(f"Set task_kwargs to: {clean_kwargs}")
            
            job_result.save()
            logger.info(f"JobResult {task_id} updated to STARTED")
    except Exception as e:
        logger.error(f"Error in task_prerun_handler for {task_id}: {e}", exc_info=True)


@celery_signals.task_postrun.connect
def task_postrun_handler(sender=None, task_id=None, task=None, args=None, kwargs=None, 
                        retval=None, state=None, **extra_kwargs):
    """Handle Celery task_postrun signal - update job status to SUCCESS/FAILURE."""
    from nautobot.extras.models import JobResult
    
    logger = logging.getLogger("nautobot.core.celery")
    
    try:
        job_result = JobResult.objects.filter(id=task_id).first()
        
        if job_result:
            logger.debug(f"Task {task_id} completed - job: {job_result.name}, state: {state}")
            
            # Map Celery states to Nautobot statuses
            status_mapping = {
                'SUCCESS': 'SUCCESS',
                'FAILURE': 'FAILURE',
                'REVOKED': 'REVOKED',
                'RETRY': 'RETRY',
            }
            
            if state in status_mapping:
                job_result.status = status_mapping[state]
            else:
                # Default to SUCCESS if state is unknown
                job_result.status = 'SUCCESS'
            
            job_result.date_done = timezone.now()
            
            # Save return value if it's a dict and result isn't already set
            if isinstance(retval, dict) and not job_result.result:
                job_result.result = retval
            
            job_result.save()
            logger.info(f"JobResult {task_id} marked as {job_result.status}")
    except Exception as e:
        logger.error(f"Error in task_postrun_handler for {task_id}: {e}", exc_info=True)


@celery_signals.task_failure.connect
def task_failure_handler(sender=None, task_id=None, exception=None, args=None, 
                        kwargs=None, traceback=None, einfo=None, **extra_kwargs):
    """Handle Celery task_failure signal - mark job as FAILURE."""
    from nautobot.extras.models import JobResult
    
    logger = logging.getLogger("nautobot.core.celery")
    
    try:
        job_result = JobResult.objects.filter(id=task_id).first()
        
        if job_result:
            logger.error(f"Task {task_id} failed - job: {job_result.name}, exception: {exception}")
            job_result.status = 'FAILURE'
            job_result.date_done = timezone.now()
            
            # Store the traceback if available
            if traceback:
                job_result.traceback = str(traceback)
            
            job_result.save()
            logger.info(f"JobResult {task_id} marked as FAILURE")
    except Exception as e:
        logger.error(f"Error in task_failure_handler for {task_id}: {e}", exc_info=True)


@celery_signals.task_revoked.connect
def task_revoked_handler(sender=None, request=None, terminated=None, signum=None, expired=None, **extra_kwargs):
    """Handle Celery task_revoked signal - mark job as REVOKED."""
    from nautobot.extras.models import JobResult
    
    logger = logging.getLogger("nautobot.core.celery")
    
    try:
        task_id = request.id if request else None
        if not task_id:
            return
        
        job_result = JobResult.objects.filter(id=task_id).first()
        
        if job_result:
            logger.warning(f"Task {task_id} was revoked - job: {job_result.name}")
            job_result.status = 'REVOKED'
            job_result.date_done = timezone.now()
            job_result.save()
            logger.info(f"JobResult {task_id} marked as REVOKED")
    except Exception as e:
        logger.error(f"Error in task_revoked_handler: {e}", exc_info=True)
