# import modules
from fastapi import Request
from .services import (
    service_layout,
    service_page,
    t,
)


# `@service_page("/")` handles route registration & access guards (auth_required/roles/permissions/guest_only).
# Wrap page UI inside `with service_layout(...):` whenever you want the standard header and footer.
@service_page("/")
async def index_page(request: Request):
    with service_layout(title=t("common.brand", request=request), request=request):
        pass
