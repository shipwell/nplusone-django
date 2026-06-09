__version__ = "0.1.0"

# Per D11 in the planning doc: importing the package triggers the ORM
# monkey-patches as a side effect (so adding `nplusone_django` to INSTALLED_APPS
# is sufficient, matching upstream's contract). Explicit
# `from nplusone_django import django_patch` is also supported and is idempotent
# thanks to the `_PATCHED` guard inside django_patch.py.
from . import django_patch  # noqa: F401
from .django_middleware import NPlusOneMiddleware

__all__ = ["NPlusOneMiddleware", "__version__"]
