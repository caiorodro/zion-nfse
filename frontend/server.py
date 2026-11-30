"""Entrada ASGI do front para produção (Linux, atrás do nginx).

    uvicorn server:app --host 127.0.0.1 --port 8565 --proxy-headers

Em dev continua valendo `python main.py`, que abre o navegador.
"""

import mimetypes
from pathlib import Path

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/wasm", ".wasm")

import flet.fastapi as flet_fastapi  # noqa: E402

from main import main  # noqa: E402

app = flet_fastapi.app(main, assets_dir=str(Path(__file__).resolve().parent / "assets"))
