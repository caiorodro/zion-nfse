"""Emitentes (prestadores) da NFS-e. Sem exclusão pela API: inative com PATCH."""

from fastapi import APIRouter, Query, status

from api_v1.erros import ErroApi
from api_v1.esquemas import (
    CertificadoEntrada, EmitenteAlteracao, EmitenteEntrada, EmitenteResumo, EmitenteSaida, sem_nulos,
)
from api_v1.seguranca import ClienteApi, escopo
from api_v1.util import respostas
from models.emitente import CertificadoUpload, Emitente
from views.emitente import EmitenteView

router = APIRouter(prefix="/emitentes", tags=["Emitentes"])

_CAMPOS = [c for c in Emitente.__dataclass_fields__ if c not in ("ID_EMITENTE", "PADRAO")]


@router.get("", summary="Listar emitentes", response_model=dict,
            responses={200: {"description": "`{\"itens\": [EmitenteResumo…]}`"}, **respostas()})
def listar(so_ativos: bool = Query(False, description="true = só os ativos."),
           cli: ClienteApi = escopo("emitentes:ler")) -> dict:
    itens = EmitenteView().listar(so_ativos)
    return {"itens": [EmitenteResumo(**i).model_dump() for i in itens]}


@router.get("/padrao", summary="Consultar o emitente padrão", response_model=EmitenteSaida,
            description="O emitente usado quando a nota não informa ID_EMITENTE.", responses=respostas(404))
def padrao(cli: ClienteApi = escopo("emitentes:ler")) -> dict:
    return EmitenteView().buscar(0)


@router.get("/{id_emitente}", summary="Consultar emitente", response_model=EmitenteSaida,
            responses=respostas(404))
def buscar(id_emitente: int, cli: ClienteApi = escopo("emitentes:ler")) -> dict:
    if id_emitente <= 0:
        raise ErroApi(404, "nao_encontrado", "Emitente não encontrado.")
    return EmitenteView().buscar(id_emitente)


@router.post("", summary="Criar emitente", response_model=EmitenteSaida, status_code=status.HTTP_201_CREATED,
             description="Depois de criar, envie o certificado A1 do CNPJ em "
                         "`POST /v1/emitentes/{id}/certificado` — sem ele o emitente não assina notas. "
                         "Comece em AMBIENTE_NFSE = 2 (produção restrita) para testar.",
             responses=respostas(400, 409))
def criar(dados: EmitenteEntrada, cli: ClienteApi = escopo("emitentes:escrever")) -> dict:
    campos = dados.model_dump()
    campos["ATIVO"] = 1 if campos.get("ATIVO") is None else int(bool(campos["ATIVO"]))
    for c in ("REGIME_ESPECIAL", "ALIQUOTA_ISS", "PERC_TRIB_SN"):
        if campos.get(c) is None:
            campos[c] = 0
    if not campos.get("SERIE_DPS"):
        campos["SERIE_DPS"] = "1"
    return EmitenteView().salvar(Emitente(**campos))


@router.patch("/{id_emitente}", summary="Alterar emitente", response_model=EmitenteSaida,
              description="Envie só os campos que mudam. ULTIMO_NUMERO_DPS só pode aumentar. "
                          "O emitente padrão não pode ser inativado.",
              responses=respostas(400, 404, 409))
def alterar(id_emitente: int, dados: EmitenteAlteracao, cli: ClienteApi = escopo("emitentes:escrever")) -> dict:
    v = EmitenteView()
    if id_emitente <= 0:
        raise ErroApi(404, "nao_encontrado", "Emitente não encontrado.")
    atual = v.buscar(id_emitente)
    mudancas = sem_nulos(dados)
    if "ULTIMO_NUMERO_DPS" in mudancas and (mudancas["ULTIMO_NUMERO_DPS"] or 0) < int(atual["ULTIMO_NUMERO_DPS"] or 0):
        raise ErroApi(409, "conflito", "ULTIMO_NUMERO_DPS não pode diminuir (o número de DPS nunca se repete).")
    if "ATIVO" in mudancas:
        mudancas["ATIVO"] = int(bool(mudancas["ATIVO"]))
    for c in ("RAZAO_SOCIAL", "OPCAO_SIMPLES", "AMBIENTE_NFSE"):
        if c in mudancas and mudancas[c] is None:
            raise ErroApi(400, "validacao", f"{c} não pode ficar vazio.")
    novo = {**{c: atual[c] for c in _CAMPOS}, **mudancas}
    for c in ("REGIME_ESPECIAL", "ALIQUOTA_ISS", "PERC_TRIB_SN"):
        if novo.get(c) is None:
            novo[c] = 0
    return v.salvar(Emitente(ID_EMITENTE=id_emitente, **novo))


@router.get("/{id_emitente}/certificado", summary="Situação do certificado A1", response_model=dict,
            description="Titular, validade e se o certificado confere com o CNPJ do emitente.",
            responses=respostas(404))
def certificado(id_emitente: int, cli: ClienteApi = escopo("emitentes:ler")) -> dict:
    return EmitenteView().certificado(id_emitente, recarregar=False)


@router.post("/{id_emitente}/certificado", summary="Enviar certificado A1", response_model=dict,
             description="Envia o e-CNPJ A1 (.pfx/.p12) em base64 com a senha. O certificado precisa ser do "
                         "mesmo CNPJ do emitente e estar dentro da validade. Ele fica guardado no servidor "
                         "(senha cifrada) e passa a assinar as notas deste emitente.",
             responses=respostas(400, 404))
def enviar_certificado(id_emitente: int, dados: CertificadoEntrada,
                       cli: ClienteApi = escopo("emitentes:escrever")) -> dict:
    return EmitenteView().enviar_certificado(id_emitente, CertificadoUpload(ARQUIVO_B64=dados.ARQUIVO_B64,
                                                                           SENHA=dados.SENHA))
