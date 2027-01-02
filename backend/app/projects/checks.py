"""Checks other modules make on a project. Kept apart so they can import it freely."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.projects.models import Project, ProjectStatus


def check_project(session: Session, project_id: int | None) -> None:
    """Refuses a document that names a project the company does not have, or a closed one."""
    if project_id is None:
        return
    project = session.scalar(select(Project).where(Project.id == project_id))
    if project is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Project not found")
    if project.status is ProjectStatus.CLOSED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"The project {project.code} {project.name} is closed"
        )
