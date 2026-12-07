"""Owner extension market, installation and version-bound authorization.

Hook lifecycle and task-scoped extension references are served from this same
management entry. Their static paths are declared before the dynamic
``/{extension_id}`` path so a UUID validator never shadows them.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import cast

from fastapi import APIRouter, Query, Request

from ...application.extensions import ExtensionService
from ...domain.contracts import BusinessError
from . import RuntimeLookup, bounded_configuration
from .hooks import require_hooks, task_key_value


def require_extension_service(services: Mapping[str, object]) -> ExtensionService:
    service = services.get("extensions")
    if not isinstance(service, ExtensionService):
        raise BusinessError("extensions_unavailable", "Extension service is unavailable", status=503)
    return service


def extensions_router(runtime: RuntimeLookup) -> APIRouter:
    router = APIRouter(prefix="/agents/{agent_id}/extensions")

    def service(request: Request) -> ExtensionService:
        return require_extension_service(runtime(request).feature_services)

    def hooks(request: Request):
        return require_hooks(runtime(request).feature_services)

    # ---------- hook subscriptions: lifecycle, revisions, dry run, rollback ----------

    @router.get("/hooks/handlers")
    async def hook_handlers(agent_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.handlers()

    @router.get("/hooks/invocations")
    async def hook_invocations(
        agent_id: uuid.UUID,
        request: Request,
        after: str = Query(default="", max_length=36),
        limit: int = Query(default=50, ge=1, le=50),
        hook_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ):
        return await hooks(request).hooks.invocations(
            str(agent_id),
            after,
            limit,
            hook_id=str(hook_id) if hook_id else "",
            run_id=str(run_id) if run_id else "",
        )

    @router.get("/hooks")
    async def hook_page(
        agent_id: uuid.UUID,
        request: Request,
        after: str = Query(default="", max_length=36),
        limit: int = Query(default=20, ge=1, le=50),
    ):
        return await hooks(request).hooks.page(str(agent_id), after, limit)

    @router.post("/hooks", status_code=201)
    async def hook_create(agent_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.create(str(agent_id), await bounded_configuration(request, 8192))

    @router.get("/hooks/{hook_id}")
    async def hook_detail(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.get(str(agent_id), str(hook_id))

    @router.put("/hooks/{hook_id}")
    async def hook_update(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.update(
            str(agent_id), str(hook_id), await bounded_configuration(request, 8192)
        )

    @router.delete("/hooks/{hook_id}")
    async def hook_delete(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.delete(
            str(agent_id), str(hook_id), await bounded_configuration(request, 2048)
        )

    @router.post("/hooks/{hook_id}/state")
    async def hook_state(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.set_state(
            str(agent_id), str(hook_id), await bounded_configuration(request, 2048)
        )

    @router.post("/hooks/{hook_id}/rollback")
    async def hook_rollback(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.rollback(
            str(agent_id), str(hook_id), await bounded_configuration(request, 2048)
        )

    @router.post("/hooks/{hook_id}/dry-run")
    async def hook_dry_run(agent_id: uuid.UUID, hook_id: uuid.UUID, request: Request):
        return await hooks(request).hooks.dry_run(
            str(agent_id), str(hook_id), await bounded_configuration(request, 131072)
        )

    @router.get("/hooks/{hook_id}/history")
    async def hook_history(
        agent_id: uuid.UUID,
        hook_id: uuid.UUID,
        request: Request,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=50, ge=1, le=50),
    ):
        return await hooks(request).hooks.history(str(agent_id), str(hook_id), after, limit)

    @router.get("/hooks/{hook_id}/invocations")
    async def hook_subscription_invocations(
        agent_id: uuid.UUID,
        hook_id: uuid.UUID,
        request: Request,
        after: str = Query(default="", max_length=36),
        limit: int = Query(default=50, ge=1, le=50),
    ):
        return await hooks(request).hooks.invocations(str(agent_id), after, limit, hook_id=str(hook_id))

    # ---------- task-scoped reviewed references ----------

    @router.get("/tasks")
    async def task_list(agent_id: uuid.UUID, request: Request):
        return await hooks(request).tasks.task_keys(str(agent_id))

    @router.get("/tasks/{task_key}")
    async def task_detail(agent_id: uuid.UUID, task_key: str, request: Request):
        return await hooks(request).tasks.detail(str(agent_id), task_key_value(task_key))

    @router.put("/tasks/{task_key}")
    async def task_bind(agent_id: uuid.UUID, task_key: str, request: Request):
        return await hooks(request).tasks.bind(
            str(agent_id), task_key_value(task_key), await bounded_configuration(request, 4096)
        )

    @router.delete("/tasks/{task_key}/{kind}")
    async def task_unbind(agent_id: uuid.UUID, task_key: str, kind: str, request: Request):
        return await hooks(request).tasks.unbind(str(agent_id), task_key_value(task_key), kind)

    # ---------- plugins ----------

    @router.post("", status_code=201)
    async def extension_install(agent_id: uuid.UUID, request: Request):
        return await service(request).install(str(agent_id), await bounded_configuration(request, 8192))

    @router.post("/market")
    async def extension_market(agent_id: uuid.UUID, request: Request):
        data = await bounded_configuration(request, 4096)
        if (
            not isinstance(cast(object, data), dict)
            or set(data) != {"source"}
            or not isinstance(data["source"], str)
            or not 1 <= len(data["source"]) <= 4000
        ):
            raise BusinessError("extension_invalid", "A bounded local market directory is required", status=422)
        return await service(request).market(str(agent_id), data["source"])

    @router.get("")
    async def extension_list(
        agent_id: uuid.UUID,
        request: Request,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=20, ge=1, le=50),
    ):
        page = await service(request).page(str(agent_id), after, limit)
        # Hook lifecycle and recent receipts ride along the same management entry;
        # every existing plugin field keeps its meaning and shape.
        hooks_service = hooks(request)
        subscriptions = await hooks_service.hooks.page(str(agent_id), "", 20, with_last=True)
        handlers = await hooks_service.hooks.handlers()
        return {
            **page,
            "hooks": {
                "items": subscriptions["items"],
                "next_after": subscriptions["next_after"],
                "handlers": handlers["items"],
            },
        }

    @router.get("/{extension_id}")
    async def extension_detail(agent_id: uuid.UUID, extension_id: uuid.UUID, request: Request):
        return await service(request).get(str(agent_id), str(extension_id))

    @router.get("/{extension_id}/actions")
    async def extension_actions(
        agent_id: uuid.UUID,
        extension_id: uuid.UUID,
        request: Request,
        after: uuid.UUID | None = None,
        limit: int = Query(default=20, ge=1, le=50),
    ):
        return await service(request).actions(str(agent_id), str(extension_id), str(after) if after else "", limit)

    @router.put("/{extension_id}/authorization")
    async def extension_authorization(agent_id: uuid.UUID, extension_id: uuid.UUID, request: Request):
        return await service(request).authorize(
            str(agent_id), str(extension_id), await bounded_configuration(request, 8192)
        )

    @router.post("/{extension_id}/disable")
    async def extension_disable(agent_id: uuid.UUID, extension_id: uuid.UUID, request: Request):
        data = await bounded_configuration(request, 2048)
        if set(data) != {"revision"} or type(data.get("revision")) is not int or cast(int, data["revision"]) < 1:
            raise BusinessError("extension_invalid", "Use the observed plugin revision", status=422)
        return await service(request).disable(str(agent_id), str(extension_id), cast(int, data["revision"]))

    return router
