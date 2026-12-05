"""Campana (reglas-negocio §5.5): solo los propios, marcar leídos, 401 sin sesión y texto solo si aún la ve."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, Notification
from app.services import actions as actions_svc
from app.services import plans as plans_svc
from tests import factories as f

AS_OF = f.AS_OF
URL = "/api/v1/notificaciones"


@pytest.fixture
def org(db):
    sso = f.dept(db, "SSO")
    return {
        "sso": sso,
        "plan": f.plan(db, sso),
        "coord": f.user(db, "coordinador_planta"),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp2": f.user(db, memberships={sso: "responsable"}),
    }


def _assign(db, org, who="resp", text="Actualizar la matriz de riesgos"):
    return actions_svc.create(
        db,
        org["coord"],
        org["plan"].id,
        today=AS_OF,
        action_text=text,
        due_date=AS_OF + timedelta(days=30),
        responsible_id=org[who].id,
    )


def test_requires_session():
    client = TestClient(app)
    for method, url in (
        ("get", URL),
        ("get", f"{URL}/no-leidas"),
        ("post", f"{URL}/1/leido"),
        ("post", f"{URL}/leer-todos"),
    ):
        r = getattr(client, method)(url)
        assert r.status_code == 401 and r.json()["detail"] == "Sesión no válida o expirada"


def test_lists_only_my_notices_newest_first(db, org, login_as):
    a1 = _assign(db, org)
    _assign(db, org, "resp2")
    a3 = _assign(db, org, text="Capacitar al personal")
    body = login_as(org["resp"]).get(URL).json()
    assert body["no_leidas"] == 2
    assert [x["accion_id"] for x in body["avisos"]] == [a3.id, a1.id]
    item = body["avisos"][0]
    assert item["tipo"] == "asignada" and item["leido"] is False and item["disponible"] is True
    assert item["enlace"] == f"/planes/{org['plan'].id}?accion={a3.id}"
    assert (item["departamento"], item["plan_titulo"], item["seq"]) == ("Departamento SSO", "Plan SSO", a3.seq)
    assert item["texto_accion"] == "Capacitar al personal" and item["fecha_limite"] == "2026-11-10"
    assert item["creado"].endswith("Z") or item["creado"].endswith("+00:00")


def test_limit(db, org, login_as):
    for _ in range(3):
        _assign(db, org)
    body = login_as(org["resp"]).get(URL, params={"limite": 2}).json()
    assert len(body["avisos"]) == 2 and body["no_leidas"] == 3
    assert login_as(org["resp"]).get(URL, params={"limite": 0}).status_code == 422


def test_mark_one_and_all_read(db, org, login_as):
    _assign(db, org)
    _assign(db, org)
    client = login_as(org["resp"])
    first = client.get(URL).json()["avisos"][0]["id"]
    assert client.post(f"{URL}/{first}/leido").status_code == 204
    assert client.post(f"{URL}/{first}/leido").status_code == 204  # idempotente
    assert client.get(f"{URL}/no-leidas").json() == {"no_leidas": 1}
    assert client.post(f"{URL}/leer-todos").json() == {"no_leidas": 0}
    assert all(x["leido"] for x in client.get(URL).json()["avisos"])


def test_cannot_see_or_mark_someone_elses(db, org, login_as):
    _assign(db, org)
    _assign(db, org, "resp2")
    other = db.scalar(select(Notification).where(Notification.user_id == org["resp2"].id))
    client = login_as(org["resp"])
    r = client.post(f"{URL}/{other.id}/leido")
    assert r.status_code == 404 and r.json()["detail"] == "Aviso no encontrado"
    assert client.post(f"{URL}/999999/leido").status_code == 404
    client.post(f"{URL}/leer-todos")
    db.refresh(other)
    assert other.read_at is None  # "leer todos" solo marca los propios


def test_without_access_no_text_nor_titles(db, org, login_as):
    """Si ya no ve el plan (misma regla del detalle), la campana no muestra textos: "Acción no disponible"."""
    _assign(db, org)
    resp = org["resp"]
    for m in list(resp.memberships):  # pierde la membresía de SSO
        db.delete(m)
    db.commit()
    db.refresh(resp)
    assert plans_svc.can_view(resp, org["plan"]) is False
    item = login_as(resp).get(URL).json()["avisos"][0]
    assert item["disponible"] is False
    assert item["texto_accion"] is None and item["plan_titulo"] is None and item["departamento"] is None
    assert item["seq"] is None and item["fecha_limite"] is None and item["cantidad"] is None


def test_plan_activation_notice_links_to_plan(db, org, login_as):
    draft = f.plan(db, org["sso"], status="borrador")
    f.action(db, org["sso"], org["resp"], plan=draft)
    f.action(db, org["sso"], org["resp"], plan=draft)
    plans_svc.update(db, org["coord"], draft.id, {"status": "activo"})
    item = login_as(org["resp"]).get(URL).json()["avisos"][0]
    assert (item["tipo"], item["enlace"], item["cantidad"], item["texto_accion"]) == (
        "asignadas_plan",
        f"/planes/{draft.id}",
        2,
        None,
    )


def test_bulk_reschedule_notice_shows_count_and_new_date(db, org, login_as):
    a1, a2 = _assign(db, org), _assign(db, org, text="Capacitar al personal")
    actions_svc.reschedule(db, org["coord"], org["plan"].id, [a1.id, a2.id], date(2027, 1, 22), reason="Contratista")
    items = login_as(org["resp"]).get(URL).json()["avisos"]
    item = next(i for i in items if i["tipo"] == "fechas_cambiadas")
    assert (item["enlace"], item["cantidad"], item["fecha_limite"], item["seq"], item["texto_accion"]) == (
        f"/planes/{org['plan'].id}",
        2,
        "2027-01-22",
        None,
        None,
    )


def test_marking_read_is_not_audited(db, org, login_as):
    _assign(db, org)
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1))
    client = login_as(org["resp"])
    client.post(f"{URL}/leer-todos")
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1)) == before
