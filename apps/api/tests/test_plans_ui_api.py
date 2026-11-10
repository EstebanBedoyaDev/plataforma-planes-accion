"""Lo que la API calcula para que la UI solo oculte: transiciones disponibles, banderas de edición, cambios de
estado del plan, responsables posibles, "mis acciones" y "por revisar" (docs/reglas-negocio.md §2)."""

import pytest

from app.domain.condition import Status
from tests import factories as f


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
        ("admin_sso", [], False, False),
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
        {"destino": "en_progreso", "comentario_obligatorio": True},  # rechazar
        {"destino": "completada", "comentario_obligatorio": False},  # aprobar
        {"destino": "cancelada", "comentario_obligatorio": True},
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
    assert got["departamento"] == {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO"}


def test_no_reopen_offered_in_inactive_department(db, org, login_as):
    dept = f.dept(db, "CAL", active=False)
    plan = f.plan(db, dept, status="cerrado")
    assert _plan_out(login_as(org["coord"]), plan.id)["transiciones_disponibles"] == []


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp", "admin_sso"])
def test_plans_read_only_for_others(db, org, login_as, who):
    got = _plan_out(login_as(org[who]), org["plan"].id)
    assert (got["transiciones_disponibles"], got["editable"], got["acciones_creables"]) == ([], False, False)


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


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp", "admin_sso"])
def test_possible_responsibles_only_for_managers(db, org, login_as, who):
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
        "departamento": {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO"},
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


@pytest.mark.parametrize("who", ["resp", "jefe", "gerencia", "admin", "admin_sso"])
def test_to_review_empty_for_non_coordinators(db, org, login_as, who):
    f.evidence(db, _action(db, org, Status.EN_REVISION, "resp2"), org["resp2"])
    assert login_as(org[who]).get("/api/v1/actions/por-revisar").json() == []
