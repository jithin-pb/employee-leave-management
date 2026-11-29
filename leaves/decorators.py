import functools
import logging
import time

from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)


def manager_required(view_func):
    # DRF function-based view, so request is always the first arg. Stash the
    # resolved Employee on the request so the view doesn't look it up twice.
    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user or not user.is_authenticated:
            return Response({"detail": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        employee = getattr(user, "employee", None)
        if employee is None or not employee.is_manager:
            return Response({"detail": "Only managers can perform this action."},
                            status=status.HTTP_403_FORBIDDEN)
        request.employee = employee
        return view_func(request, *args, **kwargs)

    return wrapper


def retry(times=3, delay=1.0, exceptions=(Exception,), backoff=1.0):
    """Retry up to `times` attempts total, re-raising the last error if none succeed."""
    if times < 1:
        raise ValueError("times must be >= 1")

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            wait = delay
            for attempt in range(1, times + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    if attempt == times:
                        logger.error("%s failed after %d attempts: %s", func.__name__, times, exc)
                        raise
                    logger.warning("%s attempt %d/%d failed: %s; retrying in %.1fs",
                                   func.__name__, attempt, times, exc, wait)
                    time.sleep(wait)
                    wait *= backoff

        return wrapper

    return decorator
