"""Revisores por tema (reglas-negocio §11): uno o varios usuarios por tema; los asigna un aprobador.

- Elegibles (`can_be_topic_reviewer`): activos con la marca de revisor de contratistas, o coordinadores de planta. El
  admin nunca (no recibe avisos).
- Cada cambio deja una entrada en audit_log por persona afectada (`user`/`contractor_topics_change`, con sus temas
  antes y después), en la misma transacción. No revoca sesiones: el permiso de revisar un tema se lee de la BD en
  cada petición; las marcas de Usuarios sí las revocan (`users.set_contractor_flags`).
"""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import permissions as p
from app.domain.contractors import Topic
from app.models import ContractorTopicReviewer, User
from app.services import audit
from app.services.actors import actor_of
from app.services.errors import Forbidden, Invalid


def _require(actor: User) -> None:
    if not p.can_manage_topic_reviewers(actor_of(actor)):
        raise Forbidden


def assignments(db: Session) -> dict[Topic, list[User]]:
    """Tema → usuarios asignados (por nombre). Incluye los inactivos: siguen listados hasta que se quiten."""
    out: dict[Topic, list[User]] = {t: [] for t in Topic}
    rows = db.execute(
        select(ContractorTopicReviewer.topic, User)
        .join(User, User.id == ContractorTopicReviewer.user_id)
        .order_by(User.full_name, User.id)
    )
    for topic, user in rows:
        out[Topic(topic)].append(user)
    return out


def eligible_reviewers(db: Session) -> dict[Topic, frozenset[int]]:
    """Tema → ids de los asignados que hoy pueden revisarlo (activos, con la marca de revisor o el rol de
    coordinador). Un asignado que dejó de ser elegible no cuenta."""
    out = {}
    for topic, users in assignments(db).items():
        out[topic] = frozenset(u.id for u in users if p.can_be_topic_reviewer(actor_of(u)))
    return out


def uncovered_topics(db: Session) -> frozenset[Topic]:
    """Temas sin revisor (§11.8): ningún asignado puede revisarlos hoy. Los revisa el Aprobador y el aviso diario va a
    los coordinadores de planta."""
    return frozenset(t for t, ids in eligible_reviewers(db).items() if not ids)


def topics_of(db: Session, user_id: int, *, lock: bool = False) -> list[str]:
    q = select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == user_id)
    if lock:
        q = q.with_for_update()
    return sorted(r.topic for r in db.scalars(q))


def candidates(db: Session) -> list[User]:
    users = db.scalars(select(User).where(User.active.is_(True)).order_by(User.full_name, User.id))
    return [u for u in users if p.can_be_topic_reviewer(actor_of(u))]


def overview(db: Session, actor: User) -> tuple[dict[Topic, list[User]], list[User], frozenset[Topic]]:
    _require(actor)
    return assignments(db), candidates(db), uncovered_topics(db)


def set_topic(db: Session, actor: User, topic: Topic, user_ids: list[int]) -> dict[Topic, list[User]]:
    """Reemplaza los revisores de `topic`. Un usuario nuevo en el tema debe ser elegible (422 si no); quitar a
    alguien siempre se puede (también si ya no es elegible)."""
    _require(actor)
    wanted = set(user_ids)
    # Mismo orden de cerrojos que users.set_contractor_flags (usuario → temas), por id: evita bloqueos cruzados
    present = set(
        db.scalars(select(ContractorTopicReviewer.user_id).where(ContractorTopicReviewer.topic == topic.value))
    )
    locked = {uid: db.get(User, uid, with_for_update=True) for uid in sorted(wanted | present)}
    rows = {
        r.user_id: r
        for r in db.scalars(
            select(ContractorTopicReviewer).where(ContractorTopicReviewer.topic == topic.value).with_for_update()
        )
    }
    added, removed = wanted - rows.keys(), rows.keys() - wanted
    for uid in sorted(added):
        user = locked.get(uid) or db.get(User, uid, with_for_update=True)
        if user is None or not p.can_be_topic_reviewer(actor_of(user)):
            raise Invalid("Solo se asignan usuarios activos con el permiso «Revisor de contratistas» o Aprobadores")
    before = {uid: topics_of(db, uid) for uid in added | removed}
    for uid in removed:
        db.delete(rows[uid])
    for uid in added:
        db.add(ContractorTopicReviewer(topic=topic.value, user_id=uid))
    db.flush()
    after: dict[int, list[str]] = defaultdict(list)
    for uid in added | removed:
        after[uid] = topics_of(db, uid)
        audit.record(
            db,
            entity="user",
            entity_id=uid,
            event="contractor_topics_change",
            user_id=actor.id,
            diff={"temas": [before[uid], after[uid]]},
        )
    db.commit()
    for uid in added | removed:
        if (u := db.get(User, uid)) is not None:
            db.expire(u, ["reviewer_topics"])
    return assignments(db)
