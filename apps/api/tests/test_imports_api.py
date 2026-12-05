"""Importador por API (docs/reglas-negocio.md §9): vista previa → confirmación → plan nuevo.

Solo el coordinador de planta importa; "hoy" es el de la planta (`fixed_today`). Archivos sintéticos con nombres
ficticios (tests/excel_builders.py); los reales, si existen en tests/fixtures/real/, sin escribir nombres.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.domain.condition import Status
from app.importers.excel_plan import TEMPLATE_PATH
from app.main import app
from app.models import Action, AuditLog, ImportBatch, Notification, Plan, ResponsibleAlias
from app.services import audit
from tests import factories as f
from tests.excel_builders import historic_xlsx, infra_xlsx, template_xlsx

AS_OF = date(2026, 10, 11)
REAL = Path(__file__).parent / "fixtures" / "real"
PREVIEW = "/api/v1/imports/preview"

SSO_ROWS = [
    (1, "Taller ficticio de primeros auxilios", "Certificado", "Ana", "2026-10-01", "2026-10-05", None, "En Proceso"),
    (2, "Inspección de extintores", "Formato", "Ana", "2026-10-01", "2026-10-20", None, "Sin Empezar"),
    (3, "Actualizar matriz de riesgos", "Matriz", "Pedro", "2026-10-01", "2026-12-15", None, "Completado"),
]
RH_ROWS = [
    (1, "Se evidencia falta de registro de inducción", "Implementar formato", "Ana", None, "2026-11-30", None, None),
    (2, "No se evidencia la política publicada", "Publicar la política", "Ana", None, "2026-12-15", None, None),
]


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    sso, rh = f.dept(db, "SSO"), f.dept(db, "RH")
    return {
        "sso": sso,
        "rh": rh,
        "cal": f.dept(db, "CAL", active=False),
        "admin": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "ana_sso": f.user(db, memberships={sso: "responsable"}, name="Ana Ficticia SSO"),
        "pedro_sso": f.user(db, memberships={sso: "responsable"}, name="Pedro Ficticio"),
        "ana_rh": f.user(db, memberships={rh: "responsable"}, name="Ana Ficticia RH"),
        "inactivo": f.user(db, "coordinador_planta", active=False),
    }


@pytest.fixture
def coord(org, login_as):
    return login_as(org["coord"])


def _preview(client: TestClient, dept, data: bytes | None = None, name: str = "sso.xlsx"):
    data = historic_xlsx(SSO_ROWS, department="SSO") if data is None else data
    dept_id = dept if isinstance(dept, int) else dept.id
    return client.post(PREVIEW, data={"departamento_id": str(dept_id)}, files={"archivo": (name, data)})


def _confirm(client: TestClient, lote_id: int, data: bytes, name: str = "sso.xlsx", **decisions):
    body = {"titulo": "Plan importado", "fecha_fin": "2027-01-22", **decisions}
    return client.post(
        f"/api/v1/imports/{lote_id}/confirm",
        data={"decisiones": json.dumps(body)},
        files={"archivo": (name, data)},
    )


def _resolve(org, **names):
    return [{"nombre": n, "usuario_id": org[k].id if k else None} for n, k in names.items()]


def _resolve_raw(names: dict[str, int | None]):
    return [{"nombre": n, "usuario_id": uid} for n, uid in names.items()]


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def _audit(db, entity: str, event: str) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event)))


# ---------- sesión y permisos ----------


def test_preview_requires_session(org):
    r = _preview(TestClient(app), org["sso"])
    assert r.status_code == 401
    assert r.json()["detail"] == "Sesión no válida o expirada"


def test_admin_imports_like_an_approver(db, org, login_as):
    """Acceso total (decisión del cliente, 2026-12-05): vista previa, plantilla y confirmación."""
    admin = login_as(org["admin"])
    assert admin.get("/api/v1/imports/plantilla").status_code == 200
    r = _preview(admin, org["sso"])
    assert r.status_code == 200, r.text
    data = historic_xlsx(SSO_ROWS, department="SSO")
    c = _confirm(admin, r.json()["lote_id"], data, responsables=_resolve(org, Ana="ana_sso", Pedro=None))
    assert c.status_code == 201, c.text
    assert _count(db, Plan) == 1


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp"])
def test_only_approvers_import(db, org, login_as, who):
    client = login_as(org[who])
    assert _preview(client, org["sso"]).status_code == 403
    assert client.get("/api/v1/imports/plantilla").status_code == 403
    lote = _preview(login_as(org["coord"]), org["sso"]).json()["lote_id"]
    assert _confirm(client, lote, historic_xlsx(SSO_ROWS, department="SSO")).status_code == 403
    assert client.post(f"/api/v1/imports/{lote}/discard").status_code == 403
    assert _count(db, Plan) == 0


def test_inactive_coordinator_has_no_session(org, login_as):
    assert _preview(login_as(org["inactivo"]), org["sso"]).status_code == 401


def test_permission_checked_before_reading_file(org, login_as):
    assert _preview(login_as(org["jefe"]), org["sso"], b"a,b", name="x.csv").status_code == 403


def test_rejects_non_excel_and_corrupt(org, coord):
    assert _preview(coord, org["sso"], b"a,b", name="x.csv").status_code == 415
    r = _preview(coord, org["sso"], b"no es un zip")
    assert r.status_code == 422 and "no es un Excel .xlsx válido" in r.json()["detail"]


def test_api_ignores_as_of_param(org, coord):
    r = coord.post(
        PREVIEW + "?as_of=2030-01-01&profile=hallazgo_accion",
        data={"departamento_id": str(org["sso"].id)},
        files={"archivo": ("sso.xlsx", historic_xlsx(SSO_ROWS))},
    )
    assert r.status_code == 200
    assert r.json()["hoy_planta"] == AS_OF.isoformat() and r.json()["perfil"] == "accion_evidencia"


# ---------- vista previa ----------


def test_preview_sso_synthetic(db, org, coord):
    r = _preview(coord, org["sso"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["perfil"] == "accion_evidencia" and body["plantilla"] is False
    assert body["departamento"]["id"] == org["sso"].id and body["departamento_sugerido"] == "SSO"
    assert body["hoy_planta"] == AS_OF.isoformat()
    assert [x["condicion"] for x in body["filas"]] == ["vencida", "por_vencer", "cumplida"]
    assert body["resumen"] | {"por_condicion": None} == {
        "total": 3,
        "vencidas": 1,
        "por_vencer": 1,
        "por_condicion": None,
        "cumplimiento_a_la_fecha": pytest.approx(1 / 3),
    }
    assert body["sin_resolver"] == ["Ana", "Pedro"]
    assert body["duplicado"] is None and body["filas_omitidas"] == []
    assert {c["id"] for c in body["candidatos"]} >= {org["ana_sso"].id, org["coord2"].id}
    assert org["coord"].id not in {c["id"] for c in body["candidatos"]}  # nadie se asigna una acción
    assert org["ana_rh"].id not in {c["id"] for c in body["candidatos"]}
    batch = db.get(ImportBatch, body["lote_id"])
    assert (batch.status, batch.department_id, batch.created_by) == ("preview", org["sso"].id, org["coord"].id)
    assert _audit(db, "import_batch", "preview")[0].entity_id == batch.id
    assert _count(db, Plan) == 0 and _count(db, ResponsibleAlias) == 0


def test_preview_rh_synthetic(org, coord):
    body = _preview(coord, org["rh"], historic_xlsx(RH_ROWS, department="RECURSOS HUMANOS")).json()
    assert body["perfil"] == "hallazgo_accion"
    assert body["filas"][0]["hallazgo"].startswith("Se evidencia") and body["filas"][0]["evidencia"] is None


def test_report_has_no_rows_nor_names(db, org, coord):
    body = _preview(coord, org["sso"]).json()
    report = json.dumps(db.get(ImportBatch, body["lote_id"]).report, ensure_ascii=False)
    for text in ("Ana", "Pedro", "Capacitación", "extintores", "Certificado"):
        assert text not in report
    stored = json.loads(report)
    assert stored["acciones"] == 3 and stored["analizado_al"] == AS_OF.isoformat()
    assert "resumen" not in stored  # la condición se calcula, no se guarda


def test_report_drops_free_text_from_cells(db, org, coord):
    """Un Status inventado (texto libre: podría ser un nombre o una nota) se ve en la vista previa, no se guarda."""
    rows = [(*SSO_ROWS[0][:7], "Lo ve Rosa Ficticia, incapacidad"), *SSO_ROWS[1:]]
    body = _preview(coord, org["sso"], historic_xlsx(rows)).json()
    assert body["filas"][0]["estado_excel"] == "Lo ve Rosa Ficticia, incapacidad"
    assert body["filas"][0]["estado"] == "pendiente"
    report = json.dumps(db.get(ImportBatch, body["lote_id"]).report, ensure_ascii=False)
    assert "Rosa" not in report and "incapacidad" not in report
    assert "status desconocido" in report


def test_oversized_upload_rejected_before_session_and_body(org):
    """413 por Content-Length antes de comprobar la sesión: el cuerpo no llega a recibirse."""
    r = TestClient(app).post(PREVIEW, content=b"x", headers={"Content-Length": str(20 * 1024 * 1024)})
    assert r.status_code == 413 and r.json()["detail"] == "Archivo demasiado grande (máx. 10 MB)"


def test_ambiguous_file_is_422_in_spanish(org, coord):
    rows = [*RH_ROWS, SSO_ROWS[0], SSO_ROWS[1]]
    r = _preview(coord, org["sso"], historic_xlsx(rows))
    assert r.status_code == 422 and r.json()["detail"].startswith("No se pudo determinar")


@pytest.mark.parametrize("dept", ["cal", 9999])
def test_department_must_exist_and_be_active(db, org, coord, dept):
    r = _preview(coord, org[dept] if isinstance(dept, str) else dept)
    assert r.status_code == 422 and r.json()["detail"] == "El departamento no existe o está inactivo"
    assert _count(db, ImportBatch) == 0


def test_department_is_required(coord, org):
    r = coord.post(PREVIEW, files={"archivo": ("sso.xlsx", historic_xlsx(SSO_ROWS))})
    assert r.status_code == 422 and r.json()["errores"][0]["campo"] == "departamento_id"


def test_condition_uses_department_warn_days(db, org, coord):
    org["sso"].warn_days = 5
    db.commit()
    body = _preview(coord, org["sso"]).json()
    assert body["filas"][1]["condicion"] == "al_dia"  # vence en 9 días: por vencer con 15, al día con 5
    assert body["dias_aviso"] == 5


def test_skipped_rows_listed(org, coord):
    rows = [*SSO_ROWS, (4, "Revisar botiquines", "Acta", "Ana", None, None, None, None)]
    body = _preview(coord, org["sso"], historic_xlsx(rows)).json()
    assert body["filas_omitidas"] == [{"fila": 18, "motivo": "Sin fecha límite (o no es una fecha válida)"}]
    assert body["resumen"]["total"] == 3


# ---------- alias por departamento ----------


def test_aliases_are_per_department(db, org, coord):
    db.add_all(
        [
            ResponsibleAlias(department_id=org["sso"].id, alias_normalized="ana", user_id=org["ana_sso"].id),
            ResponsibleAlias(department_id=org["rh"].id, alias_normalized="ana", user_id=org["ana_rh"].id),
        ]
    )
    db.commit()
    sso = _preview(coord, org["sso"]).json()
    assert sso["filas"][0]["responsable_id"] == org["ana_sso"].id and sso["sin_resolver"] == ["Pedro"]
    rh = _preview(coord, org["rh"], historic_xlsx(RH_ROWS)).json()
    assert {x["responsable_id"] for x in rh["filas"]} == {org["ana_rh"].id} and rh["sin_resolver"] == []


def test_alias_to_ineligible_user_counts_as_unresolved(db, org, coord):
    org["ana_sso"].active = False
    db.add(ResponsibleAlias(department_id=org["sso"].id, alias_normalized="ana", user_id=org["ana_sso"].id))
    db.add(ResponsibleAlias(department_id=org["sso"].id, alias_normalized="pedro", user_id=org["coord"].id))
    db.commit()
    body = _preview(coord, org["sso"]).json()
    assert body["sin_resolver"] == ["Ana", "Pedro"]  # inactiva / el propio importador
    assert {x["responsable_id"] for x in body["filas"]} == {None}


# ---------- confirmación ----------


def test_confirm_creates_plan_actions_and_aliases(db, org, coord):
    data = historic_xlsx(SSO_ROWS, department="SSO")
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro=None))
    assert r.status_code == 201, r.text
    plan = db.get(Plan, r.json()["plan_id"])
    assert (plan.title, plan.status, plan.department_id) == ("Plan importado", "borrador", org["sso"].id)
    assert plan.start_date == date(2026, 10, 1)
    actions = db.scalars(select(Action).where(Action.plan_id == plan.id).order_by(Action.seq)).all()
    assert [(a.seq, a.status, a.responsible_id) for a in actions] == [
        (1, Status.EN_PROGRESO, org["ana_sso"].id),
        (2, Status.PENDIENTE, org["ana_sso"].id),
        (3, Status.COMPLETADA, None),
    ]
    assert all(a.original_due_date == a.due_date for a in actions)
    assert actions[2].completed_at is None  # completada importada sin fecha (§3)
    (alias,) = db.scalars(select(ResponsibleAlias)).all()  # "sin responsable" no deja alias
    assert (alias.department_id, alias.alias_normalized, alias.user_id) == (org["sso"].id, "ana", org["ana_sso"].id)
    batch = db.get(ImportBatch, lote)
    assert (batch.status, batch.plan_id) == ("confirmado", plan.id) and batch.resolved_at is not None
    assert _audit(db, "plan", "import")[0].diff["import_batch_id"] == lote
    assert len(_audit(db, "action", "import")) == 3
    assert len(_audit(db, "responsible_alias", "create")) == 1
    (log,) = _audit(db, "import_batch", "confirm")
    assert log.diff["duplicado_aceptado"] is None and log.diff["acciones"] == 3


def test_confirm_active_status(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, estado="activo", responsables=_resolve(org, Ana=None, Pedro=None))
    assert db.get(Plan, r.json()["plan_id"]).status == "activo"


def test_confirm_active_notifies_each_responsible_once(db, org, coord):
    """Importado ya activo: un aviso por responsable con sus acciones abiertas (§5); en borrador, ninguno."""
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, estado="activo", responsables=_resolve(org, Ana="ana_sso", Pedro="pedro_sso"))
    plan_id = r.json()["plan_id"]
    notes = db.scalars(select(Notification)).all()
    open_ids = db.scalars(select(Action.id).where(Action.plan_id == plan_id, Action.seq.in_([1, 2]))).all()
    assert [(n.user_id, n.kind, n.plan_id, n.data["acciones"]) for n in notes] == [
        (org["ana_sso"].id, "asignadas_plan", plan_id, sorted(open_ids))
    ]  # Pedro solo tiene una completada


def test_confirm_draft_does_not_notify(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro="pedro_sso"))
    assert _count(db, Notification) == 0


def test_confirm_rejects_closed_status(org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, estado="cerrado", responsables=_resolve(org, Ana=None, Pedro=None))
    assert r.status_code == 422 and r.json()["errores"][0]["campo"] == "decisiones.estado"


def test_confirm_requires_decision_for_every_unresolved_name(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso"))
    assert r.status_code == 422 and "Pedro" in r.json()["detail"]
    assert _count(db, Plan) == 0 and db.get(ImportBatch, lote).status == "preview"


@pytest.mark.parametrize(("who", "code"), [("ana_rh", 422), ("admin", 422), ("inactivo", 422), ("coord", 403)])
def test_confirm_validates_chosen_responsible(db, org, coord, who, code):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana=who, Pedro=None))
    assert r.status_code == code
    assert _count(db, Plan) == 0 and _count(db, ResponsibleAlias) == 0


def test_confirm_never_trusts_browser_rows(db, org, coord):
    """Filas enviadas en las decisiones se rechazan (extra="forbid"): el servidor reanaliza el archivo."""
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, filas=[{"accion": "inyectada"}], responsables=_resolve(org, Ana=None, Pedro=None))
    assert r.status_code == 422 and _count(db, Plan) == 0


def test_confirm_with_different_file_is_409(db, org, coord):
    lote = _preview(coord, org["sso"]).json()["lote_id"]
    other = historic_xlsx(SSO_ROWS[:2])
    r = _confirm(coord, lote, other, responsables=_resolve(org, Ana=None))
    assert r.status_code == 409 and "no es el mismo" in r.json()["detail"]
    assert _count(db, Plan) == 0


def test_double_confirm_is_409(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    decisions = {"responsables": _resolve(org, Ana=None, Pedro=None)}
    assert _confirm(coord, lote, data, **decisions).status_code == 201
    r = _confirm(coord, lote, data, **decisions)
    assert r.status_code == 409 and "ya se confirmó" in r.json()["detail"]
    assert _count(db, Plan) == 1


def test_other_coordinator_cannot_confirm_my_preview(db, org, coord, login_as):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    other = login_as(org["coord2"])
    assert _confirm(other, lote, data, responsables=_resolve(org, Ana=None, Pedro=None)).status_code == 404
    assert other.post(f"/api/v1/imports/{lote}/discard").status_code == 404


def test_confirm_inactive_department_after_preview(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    org["sso"].active = False
    db.commit()
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana=None, Pedro=None))
    assert r.status_code == 422 and _count(db, Plan) == 0


def test_skipped_rows_need_explicit_acceptance(db, org, coord):
    data = historic_xlsx([*SSO_ROWS, (4, "Revisar botiquines", "Acta", None, None, None, None, None)])
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    decisions = {"responsables": _resolve(org, Ana=None, Pedro=None)}
    r = _confirm(coord, lote, data, **decisions)
    assert r.status_code == 409 and "no se pueden importar" in r.json()["detail"]
    r = _confirm(coord, lote, data, acepta_omitidas=True, **decisions)
    assert r.status_code == 201
    assert _count(db, Action) == 3
    assert _audit(db, "import_batch", "confirm")[0].diff["omitidas_aceptadas"] == 1


def test_duplicate_warned_and_needs_explicit_acceptance(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    decisions = {"responsables": _resolve(org, Ana=None, Pedro=None)}
    first = _preview(coord, org["sso"], data).json()
    assert first["duplicado"] is None
    plan_id = _confirm(coord, first["lote_id"], data, titulo="Primero", **decisions).json()["plan_id"]

    second = _preview(coord, org["rh"], data).json()  # duplicado en cualquier departamento
    assert second["duplicado"] == {"plan_id": plan_id, "titulo": "Primero"}
    r = _confirm(coord, second["lote_id"], data, **decisions)
    assert r.status_code == 409 and "ya se importó" in r.json()["detail"]
    r = _confirm(coord, second["lote_id"], data, acepta_duplicado=True, **decisions)
    assert r.status_code == 201 and r.json()["plan_id"] != plan_id  # otro plan; el primero no cambia
    logs = _audit(db, "import_batch", "confirm")
    assert [x.diff["duplicado_aceptado"] for x in logs] == [None, plan_id]
    assert len(db.get(Plan, plan_id).actions) == 3


def test_discarded_preview_does_not_count_as_duplicate(org, coord):
    lote = _preview(coord, org["sso"]).json()["lote_id"]
    assert coord.post(f"/api/v1/imports/{lote}/discard").status_code == 204
    assert _preview(coord, org["sso"]).json()["duplicado"] is None


def test_discard_leaves_no_plan_nor_aliases(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    assert coord.post(f"/api/v1/imports/{lote}/discard").status_code == 204
    batch = db.get(ImportBatch, lote)
    assert batch.status == "descartado" and batch.resolved_at is not None
    assert _count(db, Plan) == 0 and _count(db, ResponsibleAlias) == 0
    assert len(_audit(db, "import_batch", "discard")) == 1
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro=None))
    assert r.status_code == 409 and "descartó" in r.json()["detail"]
    assert coord.post(f"/api/v1/imports/{lote}/discard").status_code == 409


def test_confirm_is_all_or_nothing(db, org, coord, monkeypatch):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    real = audit.record

    def failing(db_, **kw):
        if kw["entity"] == "responsible_alias":  # después del plan y de todas las acciones
            raise RuntimeError("fallo a mitad de la confirmación")
        return real(db_, **kw)

    monkeypatch.setattr(audit, "record", failing)
    client = TestClient(app, raise_server_exceptions=False)
    client.cookies = coord.cookies
    r = _confirm(client, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro=None))
    assert r.status_code == 500
    db.expire_all()
    assert _count(db, Plan) == 0 and _count(db, Action) == 0 and _count(db, ResponsibleAlias) == 0
    assert db.get(ImportBatch, lote).status == "preview"


def test_aliases_saved_on_confirm_resolve_next_import(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro="pedro_sso"))
    again = _preview(coord, org["sso"], historic_xlsx(SSO_ROWS[:2])).json()
    assert again["sin_resolver"] == [] and again["filas"][0]["responsable_id"] == org["ana_sso"].id
    rh = _preview(coord, org["rh"], historic_xlsx(RH_ROWS)).json()
    assert rh["sin_resolver"] == ["Ana"]  # el alias de SSO no vale en RH


def test_stale_alias_is_repointed(db, org, coord):
    org["pedro_sso"].active = False
    db.add(ResponsibleAlias(department_id=org["sso"].id, alias_normalized="ana", user_id=org["pedro_sso"].id))
    db.commit()
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    _confirm(coord, lote, data, responsables=_resolve(org, Ana="ana_sso", Pedro=None))
    (alias,) = db.scalars(select(ResponsibleAlias)).all()
    db.refresh(alias)
    assert alias.user_id == org["ana_sso"].id
    assert _audit(db, "responsible_alias", "update")[0].diff == {"user_id": [org["pedro_sso"].id, org["ana_sso"].id]}


def test_seq_renumbered_when_excel_numbers_repeat(db, org, coord):
    rows = [(1, *SSO_ROWS[0][1:]), (1, *SSO_ROWS[1][1:])]
    data = historic_xlsx(rows)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    plan_id = _confirm(coord, lote, data, responsables=_resolve(org, Ana=None)).json()["plan_id"]
    assert [a.seq for a in db.get(Plan, plan_id).actions] == [1, 2]
    assert any("se numeró 1..n" in w for w in db.get(ImportBatch, lote).report["advertencias"])


# ---------- plantilla oficial ----------


def test_template_download_and_import(db, org, coord):
    r = coord.get("/api/v1/imports/plantilla")
    assert r.status_code == 200 and r.content == TEMPLATE_PATH.read_bytes()
    assert "attachment" in r.headers["content-disposition"]
    body = _preview(coord, org["sso"], r.content, name="plantilla.xlsx").json()
    assert body["plantilla"] is True and body["perfil"] == "accion_evidencia"
    assert body["filas"][0]["hallazgo"].startswith("Ejemplo")
    lote = body["lote_id"]
    resp = [{"nombre": n, "usuario_id": None} for n in body["sin_resolver"]]
    r = _confirm(coord, lote, r.content, name="plantilla.xlsx", responsables=resp)
    assert r.status_code == 201
    (a,) = db.get(Plan, r.json()["plan_id"]).actions
    assert a.finding.startswith("Ejemplo") and a.action_text.startswith("Ejemplo")


def test_template_with_and_without_finding_via_api(db, org, coord):
    rows = [
        (1, "No se evidencia el acta", "Levantar el acta", None, None, None, date(2026, 12, 1), None),
        (2, None, "Ordenar el archivo", None, None, None, date(2026, 12, 1), None),
    ]
    data = template_xlsx(rows)
    body = _preview(coord, org["sso"], data).json()
    assert [x["hallazgo"] for x in body["filas"]] == ["No se evidencia el acta", None]
    plan_id = _confirm(coord, body["lote_id"], data).json()["plan_id"]
    assert [a.finding for a in db.get(Plan, plan_id).actions] == ["No se evidencia el acta", None]


# ---------- Excel reales (fuera de git) ----------


@pytest.mark.filterwarnings("ignore:Data Validation extension")
@pytest.mark.parametrize(
    ("file", "dept", "profile", "total", "without_due"),
    [
        ("SSO", "sso", "accion_evidencia", 23, 0),
        ("RH", "rh", "hallazgo_accion", 20, 0),
        ("RSE", "sso", "accion_evidencia", 12, 0),
        ("AGRONOMIA", "sso", "accion_evidencia", 7, 0),
        ("INFRAESTRUCTURA", "sso", "infraestructura", 166, 164),
    ],
)
def test_real_files_import(db, org, coord, file, dept, profile, total, without_due):
    """Solo perfiles, conteos y estructura: nunca nombres ni textos de los archivos reales."""
    path = REAL / f"{file}.xlsx"
    if not path.exists():
        pytest.skip("sin fixture real")
    data = path.read_bytes()
    body = _preview(coord, org[dept], data, name=f"{file}.xlsx").json()
    assert body["perfil"] == profile and body["resumen"]["total"] == total and body["filas_omitidas"] == []
    assert body["filas_sin_fecha"] == without_due
    resp = [{"nombre": n, "usuario_id": None} for n in body["sin_resolver"]]
    extra = {"dias_prioridad": {"alta": 30, "media": 60, "baja": 90}} if without_due else {}
    r = _confirm(coord, body["lote_id"], data, name=f"{file}.xlsx", responsables=resp, **extra)
    assert r.status_code == 201, r.text
    actions = db.get(Plan, r.json()["plan_id"]).actions
    assert len(actions) == total and len({a.seq for a in actions}) == total
    assert all(a.due_date == a.original_due_date for a in actions)


# ---------- formato de Infraestructura y fecha de finalización (fase 8) ----------

DAYS = {"alta": 30, "media": 60, "baja": 90}
INFRA_RESP = {"Área Ficticia": None, "Otra Área": None}


def _infra_preview(coord, org, data=None):
    data = infra_xlsx() if data is None else data
    return data, _preview(coord, org["sso"], data, name="infra.xlsx").json()


def test_preview_infra_shows_rows_without_date(org, coord):
    _, body = _infra_preview(coord, org)
    assert body["perfil"] == "infraestructura"
    assert body["filas_sin_fecha"] == 3
    assert body["dias_prioridad_por_defecto"] == DAYS
    assert body["por_prioridad_sin_fecha"] == {"alta": 1, "media": 1, "baja": 1}
    row = body["filas"][0]
    assert (row["prioridad"], row["distrito"], row["finca"], row["categoria"], row["sin_fecha"]) == (
        "alta",
        "Distrito Norte",
        "Finca Uno",
        "TECHOS",
        True,
    )
    assert row["area"] == row["responsable"] == "Área Ficticia"
    assert row["fecha_limite"] is None and row["condicion"] is None


def test_confirm_requires_end_date(org, coord):
    data, body = _infra_preview(coord, org)
    r = coord.post(
        f"/api/v1/imports/{body['lote_id']}/confirm",
        data={"decisiones": json.dumps({"titulo": "X", "dias_prioridad": DAYS})},
        files={"archivo": ("infra.xlsx", data)},
    )
    assert r.status_code == 422
    assert r.json()["errores"][0]["campo"].endswith("fecha_fin")


def test_confirm_infra_requires_priority_days(db, org, coord):
    data, body = _infra_preview(coord, org)
    r = _confirm(coord, body["lote_id"], data, name="infra.xlsx", responsables=_resolve_raw(INFRA_RESP))
    assert r.status_code == 422
    assert r.json()["detail"] == "Indica los días por prioridad para las acciones sin fecha límite"
    assert _count(db, Plan) == 0


@pytest.mark.parametrize("days", [{"alta": 0, "media": 60, "baja": 90}, {"alta": 30, "media": 400, "baja": 90}])
def test_confirm_priority_days_range(org, coord, days):
    data, body = _infra_preview(coord, org)
    r = _confirm(coord, body["lote_id"], data, name="infra.xlsx", dias_prioridad=days)
    assert r.status_code == 422


def test_confirm_infra_applies_priority_dates_capped_at_plan_end(db, org, coord):
    data, body = _infra_preview(coord, org)
    r = _confirm(
        coord,
        body["lote_id"],
        data,
        name="infra.xlsx",
        fecha_fin="2026-12-01",
        dias_prioridad=DAYS,
        responsables=_resolve_raw(INFRA_RESP),
    )
    assert r.status_code == 201, r.text
    plan = db.get(Plan, r.json()["plan_id"])
    assert plan.end_date == date(2026, 12, 1)
    acts = plan.actions
    # hoy (AS_OF 11/10) + 30 / 60 / 90, con tope en el 01/12
    assert [a.due_date for a in acts] == [date(2026, 11, 10), date(2026, 12, 1), date(2026, 12, 1), date(2026, 11, 15)]
    assert all(a.original_due_date == a.due_date for a in acts)
    assert [a.start_date for a in acts[:3]] == [AS_OF] * 3
    assert [(a.priority, a.district, a.farm, a.category) for a in acts][0] == (
        "alta",
        "Distrito Norte",
        "Finca Uno",
        "TECHOS",
    )
    (log,) = _audit(db, "import_batch", "confirm")
    assert log.diff["fecha_fin"] == "2026-12-01"
    assert log.diff["dias_prioridad"] == DAYS
    assert (log.diff["fechas_calculadas"], log.diff["fechas_ajustadas_al_fin"]) == (3, 2)
    assert _audit(db, "plan", "import")[0].diff["end_date"] == [None, "2026-12-01"]
    first = _audit(db, "action", "import")[0].diff
    assert first["priority"] == [None, "alta"] and first["district"] == [None, "Distrito Norte"]
    assert acts[0].area == "Área Ficticia" and first["area"] == [None, "Área Ficticia"]  # fase 8b


def test_confirm_historic_without_rows_missing_date_needs_no_days(db, org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, responsables=_resolve(org, Ana=None, Pedro=None))
    assert r.status_code == 201, r.text
    assert db.get(Plan, r.json()["plan_id"]).end_date == date(2027, 1, 22)


def test_confirm_end_date_before_plan_start_is_422(org, coord):
    data = historic_xlsx(SSO_ROWS)
    lote = _preview(coord, org["sso"], data).json()["lote_id"]
    r = _confirm(coord, lote, data, fecha_fin="2026-09-01", responsables=_resolve(org, Ana=None, Pedro=None))
    assert r.status_code == 422
    assert "finalización" in r.json()["detail"]


def test_missing_seq_numbered_after_max_via_api(db, org, coord):
    rows = [(5, *SSO_ROWS[0][1:]), (None, *SSO_ROWS[1][1:]), (2, *SSO_ROWS[2][1:])]
    data = historic_xlsx(rows)
    body = _preview(coord, org["sso"], data).json()
    assert any("1 fila(s) sin N°" in w for w in body["advertencias"])
    plan_id = _confirm(coord, body["lote_id"], data, responsables=_resolve(org, Ana=None, Pedro=None)).json()["plan_id"]
    assert sorted(a.seq for a in db.get(Plan, plan_id).actions) == [2, 5, 6]


def test_confirm_infra_with_past_end_date_all_due_on_it(db, org, coord):
    """Fecha de finalización ya pasada: se permite (la web lo advierte en rojo); todas quedan en esa fecha."""
    data, body = _infra_preview(coord, org)
    r = _confirm(
        coord,
        body["lote_id"],
        data,
        name="infra.xlsx",
        fecha_fin="2026-10-12",
        dias_prioridad=DAYS,
        responsables=_resolve_raw(INFRA_RESP),
    )
    assert r.status_code == 201, r.text
    acts = db.get(Plan, r.json()["plan_id"]).actions
    assert {a.due_date for a in acts[:3]} == {date(2026, 10, 12)}
    report = db.get(ImportBatch, body["lote_id"]).report
    assert any("posterior a la finalización" in w for w in report["advertencias"])  # la fila con fecha propia
