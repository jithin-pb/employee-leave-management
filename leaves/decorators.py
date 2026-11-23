"""Custom decorators: @manager_required and @retry(times, delay)."""

import functools
import logging
import time

from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)


def manager_required(view_func):
    """Allow the view only for authenticated users whose Employee.is_manager is True.

    Works on DRF function-based views (the first argument is the request).
    The resolved manager Employee is attached as ``request.employee`` so the
    view does not need to look it up again.
    """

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
    """Retry the wrapped function up to ``times`` attempts in total.

    :param times: total number of attempts (must be >= 1)
    :param delay: seconds to wait before the next attempt
    :param exceptions: tuple of exception types that trigger a retry
    :param backoff: multiply the delay by this after each failure (1 = fixed delay)

    The last exception is re-raised if every attempt fails.
    """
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
