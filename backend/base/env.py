"""Leitor de arquivo .env sem dependência externa (substitui python-dotenv).

Formato aceito: linhas `CHAVE=valor`, ignora linhas vazias e as que começam com
`#`. Não sobrescreve variáveis já presentes no ambiente do processo.
"""

import os
from pathlib import Path

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def load_env(path: str | Path | None = None) -> None:
    p = Path(path) if path else _ENV_PATH

    if not p.exists():
        return

    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        chave, valor = line.split("=", 1)
        valor = valor.strip().strip('"').strip("'")

        os.environ.setdefault(chave.strip(), valor)


def env_obrigatoria(nome: str) -> str:
    valor = os.getenv(nome)

    if not valor:
        raise RuntimeError(
            f"Variável de ambiente obrigatória '{nome}' não definida. "
            f"Copie .env.example para .env e preencha os valores."
        )

    return valor
