from fastapi import APIRouter, Depends, Response, status

from base.authentication import usuario_atual, validar_token
from models.nfse import CancelamentoNfse, ConfirmacaoNfse, NotaServico
from views.nfse import NfseView

router = APIRouter(prefix="/nfse", tags=["nfse"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(inicio: str, fim: str, texto: str = "", status_nf: int = -1,
           id_emitente: int = 0) -> dict:
    v = NfseView()
    try:
        return v.listar(texto, inicio, fim, status_nf, id_emitente)
    finally:
        del v


@router.get("/exportacao/resumo")
def exportacao_resumo(inicio: str, fim: str, base: str = "competencia", id_emitente: int = 0,
                      incluir_canceladas: bool = True, ambiente: int = 1) -> dict:
    from views.exportacaoXml import ExportacaoXmlView

    return ExportacaoXmlView().resumo(inicio, fim, base, id_emitente, incluir_canceladas, ambiente)


@router.get("/{id_nfse}")
def buscar(id_nfse: int) -> dict:
    v = NfseView()
    try:
        return v.buscar(id_nfse)
    finally:
        del v


@router.post("")
def salvar(dados: NotaServico) -> dict:
    v = NfseView()
    try:
        return v.salvar(dados)
    finally:
        del v


@router.post("/recebimento/{id_recebimento}")
def gerar_de_recebimento(id_recebimento: int) -> dict:
    v = NfseView()
    try:
        return v.gerar_de_recebimento(id_recebimento)
    finally:
        del v


@router.post("/recebimento/{id_recebimento}/preparar")
def preparar_de_recebimento(id_recebimento: int, dados: ConfirmacaoNfse) -> dict:
    v = NfseView()
    try:
        return v.preparar_de_recebimento(id_recebimento, dados.ID_EMITENTE, dados.DESCRICAO_SERVICO)
    finally:
        del v


@router.post("/conta/{id_conta}")
def gerar_de_conta(id_conta: int) -> dict:
    v = NfseView()
    try:
        return v.gerar_de_conta(id_conta)
    finally:
        del v


@router.delete("/{id_nfse}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(id_nfse: int) -> Response:
    v = NfseView()
    try:
        v.excluir(id_nfse)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        del v


@router.post("/{id_nfse}/emitir")
def emitir(id_nfse: int) -> dict:
    v = NfseView()
    try:
        return v.emitir(id_nfse)
    finally:
        del v


@router.post("/{id_nfse}/cancelar")
def cancelar(id_nfse: int, dados: CancelamentoNfse) -> dict:
    v = NfseView()
    try:
        return v.cancelar(id_nfse, dados.MOTIVO, dados.COD_MOTIVO)
    finally:
        del v


# Abertos direto no navegador (launch_url): o token vem na query `t`, porque
# o navegador não envia o cabeçalho Authorization.
router_pub = APIRouter(prefix="/nfse-arquivo", tags=["nfse"])


def _token_query(t: str = "") -> None:
    validar_token(t)


@router_pub.get("/exportacao.zip", dependencies=[Depends(_token_query)])
def exportacao_zip(inicio: str, fim: str, base: str = "competencia", id_emitente: int = 0,
                   incluir_canceladas: bool = True, ambiente: int = 1) -> Response:
    """ZIP com os XMLs das NFS-e do período (download pelo navegador)."""
    from views.exportacaoXml import ExportacaoXmlView

    conteudo, nome = ExportacaoXmlView().gerar_zip(inicio, fim, base, id_emitente, incluir_canceladas, ambiente)
    return Response(content=conteudo, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router_pub.get("/{id_nfse}/xml", dependencies=[Depends(_token_query)])
def xml(id_nfse: int) -> Response:
    v = NfseView()
    try:
        return Response(content=v.xml(id_nfse), media_type="application/xml")
    finally:
        del v


@router_pub.get("/{id_nfse}/danfse", dependencies=[Depends(_token_query)])
def danfse(id_nfse: int) -> Response:
    v = NfseView()
    try:
        return Response(
            content=v.danfse(id_nfse),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="nfse_{id_nfse}.pdf"'},
        )
    finally:
        del v
