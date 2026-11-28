"""Los errores de SQLAlchemy no llevan los parámetros de la sentencia a los logs (textos de acciones, correos,
hashes): CLAUDE.md "datos personales nunca en logs" y §5 (el job de avisos solo registra ids y conteos)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import StatementError

from app.db import engine, make_engine


def test_engine_hides_statement_parameters():
    assert engine.hide_parameters
    assert make_engine("sqlite://").hide_parameters


def test_error_message_has_no_parameter_values():
    secret = "texto-de-accion-ficticio-que-no-debe-salir"
    eng = make_engine("sqlite://")
    with eng.connect() as conn, pytest.raises(StatementError) as err:
        conn.execute(text("INSERT INTO tabla_que_no_existe (x) VALUES (:x)"), {"x": secret})
    assert secret not in str(err.value)
