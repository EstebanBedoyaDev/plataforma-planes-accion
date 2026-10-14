"""Configuración común de pytest.

SECRET_KEY es obligatoria siempre (app.config). Se fija aquí, antes de importar la app, una clave de prueba
explícita que tiene prioridad sobre la de `apps/api/.env`.
"""

import os

os.environ["SECRET_KEY"] = "clave-de-prueba-solo-para-tests-0123456789abcdef"
