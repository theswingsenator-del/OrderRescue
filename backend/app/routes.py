"""API routes for the OrderRescue dashboard and agent integration."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import process_open_incidents, run_agent
from app.checker import run_all_checks
from app.config import settings
from app.database import reset_pool
from app.seed import seed_all
from app.database import get_db
from app.models import (
    AgentRun,
    ApprovalQueueItem,
    ApprovalStatus,
    Incident,
    IncidentStatus,
    Order,
)
from app.schemas import (
    AgentRunOut,
    ApprovalAction,
    ApprovalQueueOut,
    IncidentOut,
    OrderOut,
)

router = APIRouter(tags=["api"])


# ── Orders ───────────────────────────────────────────────────────────────────


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(limit: int = 50, offset: int = 0, db: AsyncSession = Depends(get_db)):
    import traceback
    try:
        result = await db.execute(select(Order).order_by(Order.created_at.desc()).limit(limit).offset(offset))
        return result.scalars().all()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}\n{traceback.format_exc()[-500:]}")


@router.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(order_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


# ── Incidents ────────────────────────────────────────────────────────────────


@router.get("/incidents", response_model=list[IncidentOut])
async def list_incidents(
    status: IncidentStatus | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    query = select(Incident).order_by(Incident.created_at.desc())
    if status:
        query = query.where(Incident.status == status)
    result = await db.execute(query.limit(limit).offset(offset))
    return result.scalars().all()


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
async def get_incident(incident_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


# ── Agent Runs (traces) ──────────────────────────────────────────────────────


@router.get("/incidents/{incident_id}/runs", response_model=list[AgentRunOut])
async def list_agent_runs(incident_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AgentRun).where(AgentRun.incident_id == incident_id).order_by(AgentRun.created_at)
    )
    return result.scalars().all()


@router.get("/runs/{run_id}", response_model=AgentRunOut)
async def get_agent_run(run_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Agent run not found")
    return run


# ── Approval Queue ───────────────────────────────────────────────────────────


@router.get("/approvals", response_model=list[ApprovalQueueOut])
async def list_approvals(
    status: ApprovalStatus | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    query = select(ApprovalQueueItem).order_by(ApprovalQueueItem.created_at.desc())
    if status:
        query = query.where(ApprovalQueueItem.status == status)
    result = await db.execute(query.limit(limit).offset(offset))
    return result.scalars().all()


def _require_admin(x_admin_key: str = Header(default="")):
    if x_admin_key != settings.admin_key:
        raise HTTPException(status_code=403, detail="Invalid admin key")


@router.post("/approvals/{approval_id}/review", response_model=ApprovalQueueOut, dependencies=[Depends(_require_admin)])
async def review_approval(approval_id: UUID, action: ApprovalAction, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ApprovalQueueItem).where(ApprovalQueueItem.id == approval_id))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Approval item not found")
    if item.status != ApprovalStatus.pending:
        raise HTTPException(status_code=400, detail=f"Item already {item.status.value}")

    item.status = action.status
    if action.edited_draft:
        item.edited_draft = action.edited_draft
    from datetime import datetime, timezone
    item.reviewed_at = datetime.now(timezone.utc)

    # If approved or edited, resolve the incident
    if action.status in (ApprovalStatus.approved, ApprovalStatus.edited):
        inc_result = await db.execute(select(Incident).where(Incident.id == item.incident_id))
        incident = inc_result.scalar_one_or_none()
        if incident:
            incident.status = IncidentStatus.resolved
            incident.resolved_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(item)
    return item


# ── Metrics ──────────────────────────────────────────────────────────────────


@router.get("/metrics")
async def get_metrics(db: AsyncSession = Depends(get_db)):
    """Dashboard metrics: counts, rates, costs."""
    total_runs = (await db.execute(select(func.count()).select_from(AgentRun))).scalar() or 0
    guard_rejections = (await db.execute(
        select(func.count()).select_from(AgentRun).where(AgentRun.guard_passed == False)  # noqa: E712
    )).scalar() or 0

    total_approvals = (await db.execute(select(func.count()).select_from(ApprovalQueueItem))).scalar() or 0
    approved = (await db.execute(
        select(func.count()).select_from(ApprovalQueueItem)
        .where(ApprovalQueueItem.status.in_([ApprovalStatus.approved, ApprovalStatus.edited]))
    )).scalar() or 0
    edited = (await db.execute(
        select(func.count()).select_from(ApprovalQueueItem)
        .where(ApprovalQueueItem.status == ApprovalStatus.edited)
    )).scalar() or 0

    total_cost = (await db.execute(select(func.sum(AgentRun.cost_usd)))).scalar() or 0.0

    open_incidents = (await db.execute(
        select(func.count()).select_from(Incident)
        .where(Incident.status.in_([IncidentStatus.open, IncidentStatus.investigating]))
    )).scalar() or 0
    resolved_incidents = (await db.execute(
        select(func.count()).select_from(Incident).where(Incident.status == IncidentStatus.resolved)
    )).scalar() or 0

    return {
        "total_runs": total_runs,
        "guard_rejection_rate": (guard_rejections / total_runs * 100) if total_runs else 0,
        "total_approvals": total_approvals,
        "approval_rate": (approved / total_approvals * 100) if total_approvals else 0,
        "edits_before_approval": edited,
        "total_cost_usd": round(total_cost, 4),
        "cost_per_resolved": round(total_cost / resolved_incidents, 4) if resolved_incidents else 0,
        "open_incidents": open_incidents,
        "resolved_incidents": resolved_incidents,
    }


# ── Checker (manual trigger) ────────────────────────────────────────────────


@router.post("/check")
async def trigger_check(db: AsyncSession = Depends(get_db)):
    """Manually run the scheduled checkers."""
    return await run_all_checks(db)


# ── Agent ───────────────────────────────────────────────────────────────────


@router.post("/agent/run/{incident_id}", response_model=AgentRunOut, dependencies=[Depends(_require_admin)])
async def trigger_agent_run(incident_id: UUID, db: AsyncSession = Depends(get_db)):
    """Run the agent on a single incident."""
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Incident not found")
    return await run_agent(db, incident_id)


@router.post("/agent/process", dependencies=[Depends(_require_admin)])
async def trigger_agent_process(db: AsyncSession = Depends(get_db)):
    """Run the agent on all open incidents."""
    return await process_open_incidents(db)


@router.post("/seed", dependencies=[Depends(_require_admin)])
async def trigger_seed():
    """Re-seed the database with demo data. Drops all tables first."""
    import traceback
    try:
        await seed_all()
        await reset_pool()
        return {"status": "seeded"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}\n{traceback.format_exc()[-500:]}")
