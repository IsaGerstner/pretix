import os

from tests.e2e.conftest import (  # noqa: F401
    browser_context_args, event, item_sold_out_with_waitinglist,
    live_server_url, organizer,
)

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")
