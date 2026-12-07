"""Owner pairing, capability discovery and receipt reconciliation for paired remote machines."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field

from ...application.paired_runner import PairedRunnerService
from . import RuntimeLookup, StrictInput, bounded_configuration, configuration_input, registered_service


def _service(runtime: RuntimeLookup, request: Request) -> PairedRunnerService:
    return registered_service(runtime(request).feature_services, "paired-runner", PairedRunnerService)


class PairMachineInput(StrictInput):
    machine_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")
    name: str = Field(min_length=1, max_length=80)
    endpoint: str = Field(min_length=8, max_length=200, pattern=r"^https?://[^/?#@\s]+/?$")
    credential_reference: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:/-]+$")


class RotateCredentialInput(StrictInput):
    credential_reference: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:/-]+$")


def paired_runner_router(runtime: RuntimeLookup) -> APIRouter:
    router = APIRouter(prefix="/agents/{agent_id}/paired-runner")

    @router.get("/machines")
    async def machines(agent_id: uuid.UUID, request: Request):
        service = _service(runtime, request)
        return {"items": await service.machines(str(agent_id))}

    @router.post("/machines")
    async def pair_machine(agent_id: uuid.UUID, request: Request):
        data = configuration_input(PairMachineInput, await bounded_configuration(request, 16384))
        service = _service(runtime, request)
        return await service.pair(str(agent_id), data.model_dump())

    @router.get("/machines/{machine_id}")
    async def machine(agent_id: uuid.UUID, machine_id: str, request: Request):
        service = _service(runtime, request)
        return await service.machine(str(agent_id), machine_id)

    @router.post("/machines/{machine_id}/refresh")
    async def refresh(agent_id: uuid.UUID, machine_id: str, request: Request):
        service = _service(runtime, request)
        return await service.refresh(str(agent_id), machine_id)

    @router.post("/machines/{machine_id}/disconnect")
    async def disconnect(agent_id: uuid.UUID, machine_id: str, request: Request):
        service = _service(runtime, request)
        return await service.disconnect(str(agent_id), machine_id)

    @router.post("/machines/{machine_id}/revoke")
    async def revoke(agent_id: uuid.UUID, machine_id: str, request: Request):
        service = _service(runtime, request)
        return await service.revoke(str(agent_id), machine_id)

    @router.post("/machines/{machine_id}/rotate")
    async def rotate(agent_id: uuid.UUID, machine_id: str, request: Request):
        data = configuration_input(RotateCredentialInput, await bounded_configuration(request, 16384))
        service = _service(runtime, request)
        return await service.rotate(str(agent_id), machine_id, data.model_dump())

    @router.delete("/machines/{machine_id}", status_code=204)
    async def remove(agent_id: uuid.UUID, machine_id: str, request: Request):
        service = _service(runtime, request)
        await service.remove(str(agent_id), machine_id)
        return Response(status_code=204)

    @router.get("/dispatches")
    async def dispatches(
        agent_id: uuid.UUID,
        request: Request,
        run_id: uuid.UUID | None = Query(default=None),
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=50, ge=1, le=100),
    ):
        service = _service(runtime, request)
        if run_id is not None:
            rows = await service.dispatches(str(agent_id), str(run_id))
        else:
            rows = await service.dispatch_page(str(agent_id), after, limit)
        selected = rows[after : after + limit] if run_id is not None else rows
        return {"items": selected, "next_after": after + len(selected)}

    @router.get("/dispatches/{dispatch_id}")
    async def dispatch(agent_id: uuid.UUID, dispatch_id: uuid.UUID, request: Request):
        service = _service(runtime, request)
        return await service.dispatch(str(agent_id), str(dispatch_id))

    @router.post("/dispatches/{dispatch_id}/reconcile")
    async def reconcile(agent_id: uuid.UUID, dispatch_id: uuid.UUID, request: Request):
        service = _service(runtime, request)
        return await service.reconcile(str(agent_id), str(dispatch_id))

    @router.get("/runs/{run_id}")
    async def run_report(agent_id: uuid.UUID, run_id: uuid.UUID, request: Request):
        service = _service(runtime, request)
        return await service.run_report(str(agent_id), str(run_id))

    return router
