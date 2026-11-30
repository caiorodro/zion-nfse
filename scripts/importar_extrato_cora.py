"""Gera um script SQL de clientes a partir do extrato CSV exportado no app Cora.

Uso (na pasta backend, com a venv da API):
    .venv\\Scripts\\python ..\\scripts\\importar_extrato_cora.py <extrato.csv> [saida.sql]

- Considera só as linhas de CRÉDITO (Pix recebido, pagamento recebido).
- O CSV do Cora não traz CPF/CNPJ do pagador, só o nome. A exceção é o MEI,
  cuja razão social começa pela raiz do CNPJ ("30.030.722 FULANO"): o CNPJ
  completo é raiz + 0001 + dígitos verificadores. Esses são consultados na
  BrasilAPI para trazer o endereço; se ela não tiver o CNPJ (comum em MEI
  recente), entram com o CNPJ calculado e o endereço padrão.
- Os demais entram só com o nome e o endereço/e-mail/telefone padrão (copiados
  de tb_emitente no próprio SQL). Quando a API do Cora for configurada, a
  sincronização acha esses clientes pelo nome e completa o CPF/CNPJ.
- O SQL é idempotente: não duplica cliente que já exista (mesmo CNPJ, ou
  mesmo nome entre os cadastrados sem documento).
"""

import csv
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from integracoes.consultaPublica import consultar_cnpj  # noqa: E402

_MEI = re.compile(r"^(\d{2})\.?(\d{3})\.?(\d{3})\s+(.+)$")


def _dv_cnpj(base12: str) -> str:
    def dv(nums, pesos):
        r = sum(int(n) * p for n, p in zip(nums, pesos)) % 11
        return "0" if r < 2 else str(11 - r)

    d1 = dv(base12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = dv(base12 + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return base12 + d1 + d2


def _sql(v) -> str:
    if v is None or v == "":
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def ler_creditos(caminho: str) -> list:
    """[(nome, doc|None, qtd, total, ultima_data)] — um por pagador."""
    pagadores: dict = {}
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if not r["Tipo Transação"].strip().upper().startswith("CR"):
                continue
            nome = " ".join(r["Identificação"].split()).upper()
            nome = nome.replace(";", ",")  # mantém o .sql separável por ';'
            if not nome:
                continue
            doc = None
            m = _MEI.match(nome)
            if m:
                doc = _dv_cnpj(m.group(1) + m.group(2) + m.group(3) + "0001")
            p = pagadores.setdefault(nome, {"doc": doc, "qtd": 0, "total": 0.0, "data": r["Data"]})
            p["qtd"] += 1
            p["total"] += float(r["Valor"])
    return [(n, p["doc"], p["qtd"], p["total"], p["data"]) for n, p in sorted(pagadores.items())]


_INSERT_PADRAO = """INSERT INTO tb_cliente (RAZAO_SOCIAL, ENDERECO, NUMERO_ENDERECO, COMPLEMENTO, BAIRRO, CEP,
    MUNICIPIO, COD_MUNICIPIO, UF, EMAIL, TELEFONE, ORIGEM, CRIADO_EM, ATUALIZADO_EM)
SELECT {nome}, e.ENDERECO, e.NUMERO_ENDERECO, e.COMPLEMENTO, e.BAIRRO, e.CEP,
    e.MUNICIPIO, e.COD_MUNICIPIO, e.UF, e.EMAIL, e.TELEFONE, 'CORA', NOW(), NOW()
FROM tb_emitente e
WHERE NOT EXISTS (SELECT 1 FROM tb_cliente c WHERE (c.CNPJ IS NULL OR c.CNPJ = '') AND UPPER(c.RAZAO_SOCIAL) = {nome})
ORDER BY e.ID_EMITENTE LIMIT 1;"""

# MEI com CNPJ calculado, mas sem dados na BrasilAPI: CNPJ + endereço padrão.
_INSERT_DOC_PADRAO = """INSERT INTO tb_cliente (RAZAO_SOCIAL, CNPJ, ENDERECO, NUMERO_ENDERECO, COMPLEMENTO, BAIRRO, CEP,
    MUNICIPIO, COD_MUNICIPIO, UF, EMAIL, TELEFONE, ORIGEM, CRIADO_EM, ATUALIZADO_EM)
SELECT {nome}, {cnpj}, e.ENDERECO, e.NUMERO_ENDERECO, e.COMPLEMENTO, e.BAIRRO, e.CEP,
    e.MUNICIPIO, e.COD_MUNICIPIO, e.UF, e.EMAIL, e.TELEFONE, 'CORA', NOW(), NOW()
FROM tb_emitente e
WHERE NOT EXISTS (SELECT 1 FROM tb_cliente c WHERE c.CNPJ = {cnpj})
ORDER BY e.ID_EMITENTE LIMIT 1;"""

_INSERT_RF = """INSERT INTO tb_cliente (RAZAO_SOCIAL, NOME_FANTASIA, CNPJ, ENDERECO, NUMERO_ENDERECO, COMPLEMENTO,
    BAIRRO, CEP, MUNICIPIO, COD_MUNICIPIO, UF, EMAIL, TELEFONE, ORIGEM, CRIADO_EM, ATUALIZADO_EM)
SELECT {razao}, {fantasia}, {cnpj}, {end}, {num}, {compl}, {bairro}, {cep}, {mun}, {ibge}, {uf},
    COALESCE({email}, e.EMAIL), COALESCE({tel}, e.TELEFONE), 'CORA', NOW(), NOW()
FROM tb_emitente e
WHERE NOT EXISTS (SELECT 1 FROM tb_cliente c WHERE c.CNPJ = {cnpj})
ORDER BY e.ID_EMITENTE LIMIT 1;"""


def gerar(caminho_csv: str, saida: str) -> None:
    pagadores = ler_creditos(caminho_csv)
    linhas = [
        f"-- Clientes a partir do extrato Cora: {Path(caminho_csv).name}",
        f"-- {len(pagadores)} pagadores distintos (somente CRÉDITO). Gerado por scripts/importar_extrato_cora.py",
        "-- Sem CPF/CNPJ no CSV: entram pelo nome com o endereço padrão do emitente.",
        "SET NAMES utf8mb4;",
        "START TRANSACTION;",
        "",
    ]
    resumo = []
    for nome, doc, qtd, total, data in pagadores:
        rf = None
        if doc:
            try:
                rf = consultar_cnpj(doc)
            except Exception:
                rf = None
            time.sleep(0.4)  # BrasilAPI tem limite de requisições
        info = f"-- {qtd}x R$ {total:.2f} (último {data})"
        if doc and rf and rf.get("ENDERECO") and rf.get("COD_MUNICIPIO"):
            linhas += [info + f"  CNPJ MEI {doc} (Receita)", _INSERT_RF.format(
                razao=_sql((rf["RAZAO_SOCIAL"] or nome).upper()), fantasia=_sql(rf.get("NOME_FANTASIA")),
                cnpj=_sql(doc), end=_sql(rf["ENDERECO"]), num=_sql(rf.get("NUMERO_ENDERECO")),
                compl=_sql(rf.get("COMPLEMENTO")), bairro=_sql(rf.get("BAIRRO")), cep=_sql(rf.get("CEP")),
                mun=_sql(rf.get("MUNICIPIO")), ibge=_sql(rf["COD_MUNICIPIO"]), uf=_sql(rf.get("UF")),
                email=_sql((rf.get("EMAIL") or "").lower() or None), tel=_sql(rf.get("TELEFONE")),
            ), ""]
            resumo.append(("MEI+RF", nome, doc))
        elif doc:
            linhas += [info + f"  CNPJ MEI {doc} (calculado, sem dados na BrasilAPI)",
                       _INSERT_DOC_PADRAO.format(nome=_sql(nome), cnpj=_sql(doc)), ""]
            resumo.append(("MEI", nome, doc))
        else:
            linhas += [info, _INSERT_PADRAO.format(nome=_sql(nome)), ""]
            resumo.append(("NOME", nome, ""))
    linhas += ["COMMIT;", ""]
    Path(saida).write_text("\n".join(linhas), encoding="utf-8")

    com_doc = sum(1 for t, *_ in resumo if t != "NOME")
    print(f"{len(pagadores)} pagadores -> {saida}")
    print(f"  {com_doc} com CNPJ (MEI), {len(pagadores) - com_doc} só pelo nome")
    for t, nome, doc in resumo:
        if doc:
            print(f"  [{t}] {doc}  {nome}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    csv_path = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else str(Path(csv_path).with_suffix(".sql"))
    gerar(csv_path, out)
