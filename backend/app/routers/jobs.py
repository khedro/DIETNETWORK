import os
import tempfile

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.deps import client_ip, get_current_verified_user
from app.models import AuditLog, Job, JobStatus, User
from app.results_zip import build_encrypted_zip
from app.schemas import DownloadRequest, JobDetailOut, JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _get_owned_job(job_id: str, user: User, db: AsyncSession) -> Job:
    job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job or job.user_id != user.id:
        # 404, not 403: don't confirm existence of other users' jobs.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


@router.get("", response_model=list[JobOut])
async def list_jobs(user: User = Depends(get_current_verified_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()))
    return result.scalars().all()


@router.get("/{job_id}", response_model=JobDetailOut)
async def get_job(job_id: str, user: User = Depends(get_current_verified_user), db: AsyncSession = Depends(get_db)):
    job = await _get_owned_job(job_id, user, db)
    out = JobDetailOut.model_validate(job)
    if job.status == JobStatus.queued:
        # 1-based position in the (already FCFS) processing queue -- how
        # many still-queued jobs were created before this one, across all
        # users. Only computed for the single-job fetch the job detail page
        # polls, not the dashboard list, to avoid an N+1 count query there.
        ahead = await db.execute(
            select(func.count())
            .select_from(Job)
            .where(Job.status == JobStatus.queued, Job.created_at < job.created_at)
        )
        out.queue_position = ahead.scalar_one() + 1
    return out


@router.post("/{job_id}/download")
async def download_results(
    job_id: str,
    body: DownloadRequest,
    user: User = Depends(get_current_verified_user),
    request_ip: str = Depends(client_ip),
    db: AsyncSession = Depends(get_db),
):
    """Sends every file in the job's results folder (results table, job log,
    predictions tables, SNP lists, bar and PCA plots; a few MB) as an AES-256
    encrypted zip under the password the user supplies. POST so the password
    travels in the request body, never in a URL or access log. The password
    is not stored anywhere."""
    job = await _get_owned_job(job_id, user, db)
    results_dir = job.results_path and os.path.dirname(job.results_path)
    if not results_dir or not os.path.isdir(results_dir):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Results are not available for this job")

    fd, tmp_path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    try:
        await run_in_threadpool(build_encrypted_zip, results_dir, tmp_path, body.password)
        db.add(AuditLog(user_id=user.id, event="results_downloaded", ip_address=request_ip, detail=job_id))
        await db.commit()
    except Exception:
        os.remove(tmp_path)
        raise

    return FileResponse(
        tmp_path,
        media_type="application/zip",
        filename=f"{job_id}_dietnet_results.zip",
        background=BackgroundTask(os.remove, tmp_path),
    )
