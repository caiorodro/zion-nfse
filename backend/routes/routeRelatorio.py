from fastapi import APIRouter, Depends, Response

from base.authentication import usuario_atual, validar_token
from views.relatorio import RelatorioView

router = APIRouter(prefix="/relatorios", tags=["relatorios"], dependencies=[Depends(usuario_atual)])


@router.get("/dre")
def dre(inicio: str, fim: str) -> dict:
    v = RelatorioView()
    try:
        return v.dre(inicio, fim)
    finally:
        del v


@router.get("/contas")
def contas(tipo: str, base: str, inicio: str, fim: str, situacao: str = "",
           id_emitente: int = 0, id_grupo: int = 0) -> dict:
    v = RelatorioView()
    try:
        return v.contas(tipo, base, inicio, fim, situacao, id_emitente, id_grupo)
    finally:
        del v


# Abertos direto no navegador (launch_url): o token vem na query `t`, porque
# o navegador não envia o cabeçalho Authorization.
router_pub = APIRouter(prefix="/relatorios-arquivo", tags=["relatorios"])


def _token_query(t: str = "") -> None:
    validar_token(t)


def _arquivo(conteudo: bytes, tipo: str, nome: str, baixar: bool = False) -> Response:
    modo = "attachment" if baixar else "inline"
    return Response(content=conteudo, media_type=tipo,
                    headers={"Content-Disposition": f'{modo}; filename="{nome}"'})


@router_pub.get("/dre.pdf", dependencies=[Depends(_token_query)])
def dre_pdf(inicio: str, fim: str, detalhar: int = 0) -> Response:
    v = RelatorioView()
    try:
        return _arquivo(v.dre_pdf(inicio, fim, bool(detalhar)), "application/pdf",
                        f"dre_{inicio}_{fim}.pdf")
    finally:
        del v


@router_pub.get("/contas.pdf", dependencies=[Depends(_token_query)])
def contas_pdf(tipo: str, base: str, inicio: str, fim: str, situacao: str = "",
               id_emitente: int = 0, id_grupo: int = 0, filtros: str = "") -> Response:
    v = RelatorioView()
    try:
        pdf = v.contas_pdf(tipo, base, inicio, fim, situacao, id_emitente, id_grupo,
                           filtros=filtros[:200])
        return _arquivo(pdf, "application/pdf", f"contas_{inicio}_{fim}.pdf")
    finally:
        del v


@router_pub.get("/contas.csv", dependencies=[Depends(_token_query)])
def contas_csv(tipo: str, base: str, inicio: str, fim: str, situacao: str = "",
               id_emitente: int = 0, id_grupo: int = 0) -> Response:
    v = RelatorioView()
    try:
        csv = v.contas_csv(tipo, base, inicio, fim, situacao, id_emitente, id_grupo)
        return _arquivo(csv, "text/csv; charset=utf-8", f"contas_{inicio}_{fim}.csv", baixar=True)
    finally:
        del v
