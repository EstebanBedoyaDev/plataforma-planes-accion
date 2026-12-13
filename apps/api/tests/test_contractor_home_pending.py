"""«Por revisar» del inicio (fase 11, reglas-negocio §11.8): la misma regla que el aviso `contratistas_por_revisar`.

Los temas asignados a la persona y, para un coordinador de planta, además lo que ningún revisor asignado puede revisar
(tema sin revisor, o todos los asignados enviaron o subieron ese documento). Nunca lo que la persona envió o subió.
Un Aprobador no ve como suyos los documentos de un tema que tiene revisor (Legal, Laboral, SSO…).
"""

from datetime import date

import pytest

from app.cli import fake_files
from app.domain import permissions as p
from app.domain.contractors import Topic
from app.services import contractor_answers
from tests import factories as f
from tests.test_contractor_answers_api import BASE, _create, _flagged, _upload

TODAY = date(2026, 12, 7)
LEGAL = "legal.rtu"  # tema con revisor asignado
AMBIENTAL = "ambiental.licencia"  # tema sin revisor: lo revisa el Aprobador
MINE = f"{BASE}/por-revisar/mios"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
        "gerencia": f.user(db, "gerencia"),
    }


def _pending(org, login_as):
    """Un documento de Legal y otro de Ambiental por revisar, subidos por la gestora."""
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _upload(g, cid, LEGAL, fake_files.pdf("rtu")).status_code == 201
    assert _upload(g, cid, AMBIENTAL, fake_files.pdf("licencia")).status_code == 201
    return cid


def _keys(db, user) -> list[str]:
    return [it.requirement.key for it in contractor_answers.pending_items_for(db, user)]


def test_approver_does_not_count_a_topic_that_has_a_reviewer(db, org, login_as):
    _pending(org, login_as)
    assert _keys(db, org["coord"]) == [AMBIENTAL]  # Legal es del revisor de Legal, no del Aprobador
    assert _keys(db, org["rev_legal"]) == [LEGAL]
    assert _keys(db, org["gestora"]) == []  # gestionar no es revisar


def test_never_counts_what_the_person_uploaded(db, org, login_as):
    """El Aprobador sube un documento de un tema sin revisor: no lo puede revisar, así que no es suyo. El revisor de
    Legal que sube uno de Legal, tampoco."""
    _flagged(db, org["rev_legal"], manager=True, topics=())
    c = login_as(org["coord"])
    cid = _create(c)
    assert _upload(c, cid, AMBIENTAL, fake_files.pdf("del aprobador")).status_code == 201
    r = login_as(org["rev_legal"])
    assert _upload(r, cid, LEGAL, fake_files.pdf("del revisor")).status_code == 201
    assert _keys(db, org["coord"]) == [LEGAL]  # nadie asignado puede revisar lo que subió el único revisor
    assert _keys(db, org["rev_legal"]) == []


def test_admin_and_other_roles_have_nothing_on_home(db, org, login_as):
    _pending(org, login_as)
    for who in ("admin", "gerencia", "gestora"):
        assert _keys(db, org[who]) == []


def test_count_is_the_same_function_as_the_daily_notice(db, org, login_as):
    _pending(org, login_as)
    for who in org:
        assert contractor_answers.pending_count_for(db, org[who]) == len(_keys(db, org[who]))


def test_endpoint_lists_the_items_and_total(db, org, login_as):
    cid = _pending(org, login_as)
    body = login_as(org["coord"]).get(MINE).json()
    assert body["total"] == 1
    assert [(it["contratista"]["id"], it["requisito"]["clave"]) for it in body["items"]] == [(cid, AMBIENTAL)]
    assert body["incluye_temas_sin_revisor"] is True
    # mínimo necesario: sin archivos ni el texto del requisito
    assert set(body["items"][0]) == {"envio_id", "contratista", "requisito"}
    assert set(body["items"][0]["requisito"]) == {"clave", "nombre", "tema"}
    legal = login_as(org["rev_legal"]).get(MINE).json()
    assert legal["total"] == 1 and legal["incluye_temas_sin_revisor"] is False


def test_endpoint_lists_at_most_five_but_counts_all(db, org, login_as):
    g = login_as(org["gestora"])
    for i in range(7):
        cid = _create(g, name=f"Servicios Ficticios {i}")
        assert _upload(g, cid, AMBIENTAL, fake_files.pdf(f"licencia {i}")).status_code == 201
    body = login_as(org["coord"]).get(MINE).json()
    assert body["total"] == 7 and len(body["items"]) == 5


def test_topics_without_the_reviewer_flag_do_not_count(db, org, login_as):
    """Datos viejos o una edición directa: un tema asignado sin la marca de revisor no da «Por revisar» (la bandeja
    tampoco le deja revisar)."""
    _pending(org, login_as)
    org["rev_legal"].contractor_reviewer = False
    db.commit()
    assert _keys(db, org["rev_legal"]) == []
    assert contractor_answers.pending_count_for(db, org["rev_legal"]) == 0
    r = login_as(org["rev_legal"])
    assert r.get(MINE).json()["total"] == 0
    assert r.get("/api/v1/auth/me").json()["permisos"]["revisa_contratistas_inicio"] is False


def test_endpoint_without_the_permission_is_empty(db, org, login_as):
    _pending(org, login_as)
    for who in ("admin", "gerencia", "gestora"):
        r = login_as(org[who]).get(MINE)
        assert r.status_code == 200 and r.json() == {"total": 0, "items": [], "incluye_temas_sin_revisor": False}


def test_me_exposes_the_home_permission(db, org, login_as):
    flags = {who: login_as(org[who]).get("/api/v1/auth/me").json()["permisos"] for who in org}
    assert {who for who, v in flags.items() if v["revisa_contratistas_inicio"]} == {"coord", "rev_legal"}


@pytest.mark.parametrize(
    ("actor", "expected"),
    [
        (p.Actor(p.GlobalRole.COORDINADOR_PLANTA), True),
        (p.Actor(p.GlobalRole.ADMIN), False),  # el admin no recibe avisos (§2.1)
        (p.Actor(p.GlobalRole.USUARIO, contractor_reviewer=True, reviewer_topics=frozenset({Topic.LEGAL})), True),
        (p.Actor(p.GlobalRole.USUARIO, reviewer_topics=frozenset({Topic.LEGAL})), False),  # sin la marca
        (p.Actor(p.GlobalRole.USUARIO, contractor_reviewer=True), False),  # la marca sin temas
        (p.Actor(p.GlobalRole.USUARIO, contractor_manager=True), False),
        (p.Actor(p.GlobalRole.GERENCIA), False),
        (p.Actor(p.GlobalRole.COORDINADOR_PLANTA, active=False), False),
    ],
)
def test_reviews_contractors_on_home(actor, expected):
    assert p.can_review_contractors_on_home(actor) is expected
