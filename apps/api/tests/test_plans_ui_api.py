"""Lo que la API calcula para que la UI solo oculte: transiciones disponibles, banderas de edición, cambios de
estado del plan, responsables posibles, "mis acciones" y "por revisar" (docs/reglas-negocio.md §2)."""

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import AuditLog
from tests import factories as f

# Flujo anterior (reglas-negocio §2.4): evidencias encendidas. El de cumplimiento directo: test_completion_api.py.
pytestmark = pytest.mark.usefixtures("evidences_on")


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "plan": f.plan(db, sso),
        "admin": f.user(db, "admin"),
        "admin_sso": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta", name="Coordinación A"),
        "coord2": f.user(db, "coordinador_planta", name="Coordinación B"),
        "coord_off": f.user(db, "coordinador_planta", active=False),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}, name="Jefatura SSO"),
        "jefe_rh": f.user(db, memberships={rh: "jefe"}, name="Jefatura RH"),
        "admin_jefe": f.user(db, "admin", {sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}, name="Responsable 1"),
        "resp2": f.user(db, memberships={sso: "responsable"}, name="Responsable 2"),
        "resp_off": f.user(db, memberships={sso: "responsable"}, active=False),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _action(db, org, status=Status.PENDIENTE, responsible="resp", plan=None):
    return f.action(db, org["sso"], org[responsible] if responsible else None, status, plan=plan or org["plan"])


def _get_action(c, plan_id: int, action_id: int) -> dict:
    r = c.get(f"/api/v1/plans/{plan_id}")
    assert r.status_code == 200, r.text
    [a] = [x for x in r.json()["acciones"] if x["id"] == action_id]
    return a


def _targets(a: dict) -> list[str]:
    return [t["destino"] for t in a["transiciones_disponibles"]]


# ---------- acciones: transiciones disponibles y banderas ----------


@pytest.mark.parametrize(
    ("who", "targets", "editable", "avance"),
    [
        ("resp", ["en_progreso"], False, True),
        ("coord", ["cancelada"], True, True),
        ("resp2", [], False, False),
        ("jefe", [], False, False),
        ("gerencia", [], False, False),
        ("admin_sso", ["cancelada"], True, True),  # como un aprobador (2026-12-05)
    ],
)
def test_pending_action_flags_by_actor(db, org, login_as, who, targets, editable, avance):
    a = _action(db, org)
    got = _get_action(login_as(org[who]), org["plan"].id, a.id)
    assert _targets(got) == targets
    assert (got["editable"], got["avance_editable"], got["responsable_editable"]) == (editable, avance, editable)


def test_comment_flag_comes_from_the_domain(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION, "resp")
    f.evidence(db, a, org["resp"])
    got = _get_action(login_as(org["coord"]), org["plan"].id, a.id)
    assert got["transiciones_disponibles"] == [
        {"destino": "en_progreso", "comentario_obligatorio": True, "pide_cumplimiento": False},  # rechazar
        {"destino": "completada", "comentario_obligatorio": False, "pide_cumplimiento": False},  # aprobar
        {"destino": "cancelada", "comentario_obligatorio": True, "pide_cumplimiento": False},
    ]
    assert got["editable"] is True
    assert got["responsable_editable"] is False  # no se reasigna en revisión


def test_responsible_with_pending_evidence_can_submit(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    f.evidence(db, a, org["resp"])
    assert _targets(_get_action(login_as(org["resp"]), org["plan"].id, a.id)) == ["pendiente", "en_revision"]


def test_uploader_cannot_review(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION, "resp")
    f.evidence(db, a, org["coord"])
    assert _targets(_get_action(login_as(org["coord"]), org["plan"].id, a.id)) == []
    assert _targets(_get_action(login_as(org["coord2"]), org["plan"].id, a.id)) == [
        "en_progreso",
        "completada",
        "cancelada",
    ]


def test_coordinator_own_action(db, org, login_as):
    a = _action(db, org, Status.PENDIENTE, "coord")
    mine = _get_action(login_as(org["coord"]), org["plan"].id, a.id)
    assert (_targets(mine), mine["editable"], mine["avance_editable"]) == (["en_progreso"], False, True)
    other = _get_action(login_as(org["coord2"]), org["plan"].id, a.id)
    assert (_targets(other), other["editable"]) == (["cancelada"], True)


def test_action_without_responsible_only_reserved(db, org, login_as):
    a = _action(db, org, responsible=None)
    assert _targets(_get_action(login_as(org["coord"]), org["plan"].id, a.id)) == ["cancelada"]


@pytest.mark.parametrize("status", [Status.COMPLETADA, Status.CANCELADA])
def test_closed_action_is_frozen_but_can_be_revived(db, org, login_as, status):
    a = _action(db, org, status)
    got = _get_action(login_as(org["coord"]), org["plan"].id, a.id)
    assert (got["editable"], got["avance_editable"]) == (False, False)
    assert _targets(got) == (["en_progreso"] if status == Status.COMPLETADA else ["pendiente"])
    resp = _get_action(login_as(org["resp"]), org["plan"].id, a.id)
    assert (resp["avance_editable"], _targets(resp)) == (False, [])


@pytest.mark.parametrize("plan_status", ["borrador", "cerrado"])
def test_no_transitions_outside_active_plans(db, org, login_as, plan_status):
    plan = f.plan(db, org["sso"], status=plan_status)
    a = _action(db, org, Status.COMPLETADA if plan_status == "cerrado" else Status.PENDIENTE, plan=plan)
    for who in ("coord", "resp"):
        assert _targets(_get_action(login_as(org[who]), plan.id, a.id)) == []
    got = _get_action(login_as(org["coord"]), plan.id, a.id)
    assert got["editable"] is False if plan_status == "cerrado" else True


def test_mutation_responses_carry_flags(db, org, login_as):
    c = login_as(org["resp"])
    a = _action(db, org)
    r = c.post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_progreso"})
    assert r.status_code == 200, r.text
    assert (_targets(r.json()), r.json()["avance_editable"]) == (["pendiente"], True)
    r = c.patch(f"/api/v1/actions/{a.id}/avance", json={"avance": 40})
    assert (r.json()["avance"], r.json()["editable"]) == (40, False)


@pytest.mark.parametrize(
    ("status", "who", "evidence_by"),
    [
        (Status.PENDIENTE, "resp", None),
        (Status.PENDIENTE, "resp", "resp"),
        (Status.EN_PROGRESO, "resp", "resp"),
        (Status.PENDIENTE, "coord", None),
        (Status.EN_REVISION, "coord", "resp"),
        (Status.COMPLETADA, "coord", None),
        (Status.CANCELADA, "coord", None),
    ],
)
def test_every_offered_transition_is_accepted(db, org, login_as, status, who, evidence_by):
    """Propiedad: lo que la API ofrece no da 403/409/422 al ejecutarlo (con comentario si es obligatorio)."""
    seed = _action(db, org, status)
    if evidence_by:
        f.evidence(db, seed, org[evidence_by])
    c = login_as(org[who])
    offered = _get_action(c, org["plan"].id, seed.id)["transiciones_disponibles"]
    assert offered
    for t in offered:
        a = _action(db, org, status)
        if evidence_by:
            f.evidence(db, a, org[evidence_by])
        body = {"destino": t["destino"], **({"comentario": "Motivo de prueba"} if t["comentario_obligatorio"] else {})}
        r = c.post(f"/api/v1/actions/{a.id}/transicion", json=body)
        assert r.status_code == 200, (t, r.text)


# ---------- planes ----------


def _plan_out(c, plan_id: int) -> dict:
    return next(p for p in c.get("/api/v1/plans").json() if p["id"] == plan_id)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("borrador", [{"destino": "activo", "motivo_obligatorio": False}]),
        ("activo", [{"destino": "cerrado", "motivo_obligatorio": False}]),
        ("cerrado", [{"destino": "activo", "motivo_obligatorio": True}]),
    ],
)
def test_plan_transitions_for_coordinator(db, org, login_as, status, expected):
    plan = f.plan(db, org["sso"], status=status)
    got = _plan_out(login_as(org["coord"]), plan.id)
    assert got["transiciones_disponibles"] == expected
    assert got["editable"] is got["acciones_creables"] is (status != "cerrado")
    assert got["responsable_obligatorio"] is False  # el aprobador puede asignarlo después
    assert got["departamento"] == {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO", "tipo": "areas"}


def test_no_reopen_offered_in_inactive_department(db, org, login_as):
    dept = f.dept(db, "CAL", active=False)
    plan = f.plan(db, dept, status="cerrado")
    assert _plan_out(login_as(org["coord"]), plan.id)["transiciones_disponibles"] == []


@pytest.mark.parametrize("who", ["admin_sso", "admin_jefe"])
def test_admin_manages_the_plan_like_an_approver(db, org, login_as, who):
    got = _plan_out(login_as(org[who]), org["plan"].id)
    assert (got["editable"], got["acciones_creables"], got["responsable_obligatorio"]) == (True, True, False)


@pytest.mark.parametrize("who", ["gerencia", "resp"])
def test_plans_read_only_for_others(db, org, login_as, who):
    got = _plan_out(login_as(org[who]), org["plan"].id)
    assert (got["transiciones_disponibles"], got["editable"], got["acciones_creables"]) == ([], False, False)
    assert got["responsable_obligatorio"] is False


@pytest.mark.parametrize(("status", "creable"), [("borrador", True), ("activo", True), ("cerrado", False)])
def test_jefe_creates_actions_but_does_not_manage_the_plan(db, org, login_as, status, creable):
    plan = f.plan(db, org["sso"], status=status)
    got = _plan_out(login_as(org["jefe"]), plan.id)
    assert (got["transiciones_disponibles"], got["editable"], got["acciones_creables"]) == ([], False, creable)
    assert got["responsable_obligatorio"] is creable  # después no podrá asignarlo


def test_jefe_cannot_create_in_other_department(db, org, login_as):
    rh_plan = f.plan(db, org["rh"])
    assert _plan_out(login_as(org["jefe_rh"]), rh_plan.id)["acciones_creables"] is True
    assert rh_plan.id not in {p["id"] for p in login_as(org["jefe"]).get("/api/v1/plans").json()}  # ni lo ve


@pytest.mark.parametrize("who", ["coord", "jefe"])
def test_every_offered_action_creation_is_accepted(db, org, login_as, who):
    """Propiedad: si la API ofrece "Nueva acción", el alta (y la lista de responsables) no da 403/404."""
    c = login_as(org[who])
    for p in c.get("/api/v1/plans").json():
        r = c.get(f"/api/v1/plans/{p['id']}/responsables-posibles")
        if not p["acciones_creables"]:
            continue
        assert r.status_code == 200, r.text
        body = {"accion": "Acción de prueba", "plazo_meses": 1, "responsable_id": r.json()[0]["id"]}
        assert c.post(f"/api/v1/plans/{p['id']}/actions", json=body).status_code == 201


# ---------- el jefe crea acciones (§2.1) ----------


def _post_action(c, plan_id, **kw):
    return c.post(f"/api/v1/plans/{plan_id}/actions", json={"accion": "Revisar el registro", **kw})


def test_jefe_creates_action_and_it_stays_read_only(db, org, login_as, fixed_today):
    fixed_today(f.AS_OF)
    c = login_as(org["jefe"])
    r = _post_action(c, org["plan"].id, fecha_limite="2026-12-15", responsable_id=org["resp"].id)
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["fecha_limite"], a["responsable"]["id"]) == ("2026-12-15", org["resp"].id)
    assert (a["editable"], a["responsable_editable"], a["avance_editable"], _targets(a)) == (False, False, False, [])
    r = _post_action(c, org["plan"].id, plazo_meses=2, responsable_id=org["resp2"].id)
    assert (r.status_code, r.json()["fecha_limite"]) == (201, "2026-12-11"), r.text
    assert c.get("/api/v1/actions/plazo-sugerido", params={"meses": 2}).json()["fecha_limite"] == "2026-12-11"
    # después de creada, solo el aprobador la edita o mueve su fecha
    assert c.patch(f"/api/v1/actions/{a['id']}", json={"prioridad": "alta"}).status_code == 403
    r = c.patch(f"/api/v1/actions/{a['id']}", json={"fecha_limite": "2027-01-15", "motivo": "Reprogramación"})
    assert r.status_code == 403
    audit = db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == "create")).all()
    assert {log.user_id for log in audit} == {org["jefe"].id}
    assert db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == "update")).all() == []


@pytest.mark.parametrize(
    ("who", "expected"),
    [("jefe_rh", 404), ("resp", 403), ("gerencia", 403)],
)
def test_who_cannot_create_actions(db, org, login_as, who, expected):
    r = _post_action(login_as(org[who]), org["plan"].id, fecha_limite="2026-12-15")
    assert r.status_code == expected, r.text
    r = login_as(org[who]).get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles")
    assert r.status_code == expected, r.text


@pytest.mark.parametrize(("who", "expected"), [("jefe", 422), ("coord", 201)])
def test_responsible_required_only_for_jefe(db, org, login_as, who, expected):
    r = _post_action(login_as(org[who]), org["plan"].id, fecha_limite="2026-12-15")
    assert r.status_code == expected, r.text
    if expected == 422:
        assert r.json() == {"detail": "Indica el responsable de la acción"}
    else:
        assert r.json()["responsable"] is None


def test_jefe_may_assign_to_self(db, org, login_as):
    """Decisión del cliente (2026-11-24): el jefe puede ser responsable de sus propias acciones (§2.1)."""
    c = login_as(org["jefe"])
    ids = [u["id"] for u in c.get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles").json()]
    assert org["jefe"].id in ids
    r = _post_action(c, org["plan"].id, fecha_limite="2026-12-15", responsable_id=org["jefe"].id)
    assert r.status_code == 201, r.text
    assert r.json()["responsable"]["id"] == org["jefe"].id


def test_coordinator_with_jefe_membership_still_cannot_self_assign(db, org, login_as):
    coord_jefe = f.user(db, "coordinador_planta", {org["sso"]: "jefe"})
    c = login_as(coord_jefe)
    ids = [u["id"] for u in c.get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles").json()]
    assert coord_jefe.id not in ids
    r = _post_action(c, org["plan"].id, fecha_limite="2026-12-15", responsable_id=coord_jefe.id)
    assert r.status_code == 403


def test_coordinator_is_not_offered_as_own_responsible(db, org, login_as):
    c = login_as(org["coord"])
    ids = [u["id"] for u in c.get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles").json()]
    assert org["coord"].id not in ids
    r = _post_action(c, org["plan"].id, fecha_limite="2026-12-15", responsable_id=org["coord"].id)
    assert r.status_code == 403
    assert "asignarte" in r.json()["detail"]


def test_jefe_cannot_create_in_closed_plan(db, org, login_as):
    closed = f.plan(db, org["sso"], status="cerrado")
    r = _post_action(login_as(org["jefe"]), closed.id, fecha_limite="2026-12-15", responsable_id=org["resp"].id)
    assert r.status_code == 409


def test_plan_list_filters(db, org, login_as):
    rh_plan = f.plan(db, org["rh"], status="borrador")
    closed = f.plan(db, org["sso"], status="cerrado")
    c = login_as(org["coord"])
    ids = lambda q: sorted(p["id"] for p in c.get(f"/api/v1/plans{q}").json())  # noqa: E731
    assert ids("") == sorted([org["plan"].id, rh_plan.id, closed.id])
    assert ids(f"?departamento_id={org['sso'].id}") == sorted([org["plan"].id, closed.id])
    assert ids("?estado=borrador") == [rh_plan.id]
    assert ids(f"?departamento_id={org['sso'].id}&estado=cerrado") == [closed.id]
    # el filtro no amplía lo visible
    assert login_as(org["jefe"]).get(f"/api/v1/plans?departamento_id={org['rh'].id}").json() == []
    assert c.get("/api/v1/plans?estado=otro").status_code == 422


# ---------- responsables posibles ----------


def test_possible_responsibles(db, org, login_as):
    r = login_as(org["coord"]).get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles")
    assert r.status_code == 200, r.text
    ids = {u["id"] for u in r.json()}
    # miembros activos del departamento (cualquier rol) y los demás coordinadores de planta
    assert ids == {org[k].id for k in ("coord2", "jefe", "resp", "resp2")}
    assert [u["nombre"] for u in r.json()] == sorted(u["nombre"] for u in r.json())
    assert set(r.json()[0]) == {"id", "nombre"}


def test_possible_responsibles_for_jefe(db, org, login_as):
    r = login_as(org["jefe"]).get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles")
    assert r.status_code == 200, r.text
    # todos los que pueden ser responsables, incluido el propio jefe (§2.1, 2026-11-24)
    assert {u["id"] for u in r.json()} == {org[k].id for k in ("coord", "coord2", "resp", "resp2", "jefe")}


def test_possible_responsibles_for_admin_never_include_admins(db, org, login_as):
    r = login_as(org["admin_sso"]).get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles")
    assert r.status_code == 200, r.text
    ids = {u["id"] for u in r.json()}
    assert org["resp"].id in ids and not ids & {org[k].id for k in ("admin", "admin_sso", "admin_jefe")}


@pytest.mark.parametrize("who", ["gerencia", "resp"])
def test_possible_responsibles_only_for_creators(db, org, login_as, who):
    assert login_as(org[who]).get(f"/api/v1/plans/{org['plan'].id}/responsables-posibles").status_code == 403


def test_possible_responsibles_unknown_plan(db, org, login_as):
    assert login_as(org["coord"]).get("/api/v1/plans/9999/responsables-posibles").status_code == 404


# ---------- mis acciones ----------


def test_my_open_actions(db, org, login_as):
    mine = [_action(db, org, s) for s in (Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION)]
    _action(db, org, Status.COMPLETADA)
    _action(db, org, Status.CANCELADA)
    _action(db, org, Status.PENDIENTE, "resp2")
    _action(db, org, Status.PENDIENTE, plan=f.plan(db, org["sso"], status="borrador"))
    r = login_as(org["resp"]).get("/api/v1/actions/mias")
    assert r.status_code == 200, r.text
    assert sorted(a["id"] for a in r.json()) == sorted(a.id for a in mine)
    first = r.json()[0]
    assert first["plan"] == {
        "id": org["plan"].id,
        "titulo": "Plan SSO",
        "estado": "activo",
        "departamento": {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO", "tipo": "areas"},
    }
    assert "transiciones_disponibles" in first


def test_my_actions_empty_for_others(db, org, login_as):
    _action(db, org)
    for who in ("coord", "gerencia", "admin"):
        assert login_as(org[who]).get("/api/v1/actions/mias").json() == []


# ---------- por revisar ----------


def test_to_review(db, org, login_as):
    ok = _action(db, org, Status.EN_REVISION, "resp")
    f.evidence(db, ok, org["resp"])
    own = _action(db, org, Status.EN_REVISION, "coord")  # propia: la revisa otro coordinador
    f.evidence(db, own, org["coord"])
    uploaded = _action(db, org, Status.EN_REVISION, "resp2")  # subió evidencia
    f.evidence(db, uploaded, org["coord"])
    _action(db, org, Status.EN_PROGRESO, "resp")
    draft = f.plan(db, org["sso"], status="borrador")
    f.evidence(db, _action(db, org, Status.EN_REVISION, plan=draft), org["resp"])

    r = login_as(org["coord"]).get("/api/v1/actions/por-revisar")
    assert r.status_code == 200, r.text
    assert [a["id"] for a in r.json()] == [ok.id]
    assert "completada" in _targets(r.json()[0])
    assert r.json()[0]["plan"]["id"] == org["plan"].id
    assert sorted(a["id"] for a in login_as(org["coord2"]).get("/api/v1/actions/por-revisar").json()) == sorted(
        [ok.id, own.id, uploaded.id]
    )


@pytest.mark.parametrize("who", ["resp", "jefe", "gerencia"])
def test_to_review_empty_for_non_approvers(db, org, login_as, who):
    f.evidence(db, _action(db, org, Status.EN_REVISION, "resp2"), org["resp2"])
    assert login_as(org[who]).get("/api/v1/actions/por-revisar").json() == []
