"""Bound direct provider requests to the caller's selected endpoint."""

from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_url(request: Request, *, timeout: float, limit: int) -> bytes:
    """Read one HTTP response without forwarding headers to a redirect target."""
    if request.type not in ("http", "https"):
        raise ValueError("Provider requests require HTTP or HTTPS")
    with build_opener(_NoRedirect).open(request, timeout=timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Provider response exceeds size limit")
    return data
