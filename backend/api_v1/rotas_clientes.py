"""Clientes (tomadores da NFS-e)."""

from fastapi import APIRouter, Query, Response, status

from api_v1.erros import ErroApi
from api_v1.esquemas import ClienteAlteracao, ClienteEntrada, ClienteSaida, ListaClientes, sem_nulos
from api_v1.seguranca import ClienteApi, escopo
from api_v1.util import q_pagina, q_por_pagina, respostas
from base.documento import so_digitos
from infra.repositories.clienteRepository import ClienteRepository
from models.cliente import Cliente
from views.cliente import ClienteView

router = APIRouter(prefix="/clientes", tags=["Clientes"])

_CAMPOS = [c for c in Cliente.__dataclass_fields__ if c not in ("ID_CLIENTE", "ORIGEM")]


@router.get("", summary="Listar clientes", response_model=ListaClientes, responses=respostas())
def listar(busca: str = Query("", description="Parte da razão social, nome fantasia ou CNPJ/CPF."),
           pagina: int = q_pagina(), por_pagina: int = q_por_pagina(),
           cli: ClienteApi = escopo("clientes:ler")) -> dict:
    repo = ClienteRepository()
    total = repo.contar(busca.strip())
    paginas = max(1, (total + por_pagina - 1) // por_pagina)
    rows = repo.listar(busca.strip(), por_pagina, (pagina - 1) * por_pagina)
    return {
        "itens": [{"ID_CLIENTE": r.ID_CLIENTE, "RAZAO_SOCIAL": r.RAZAO_SOCIAL or "",
                   "NOME_FANTASIA": r.NOME_FANTASIA, "CNPJ": r.CNPJ, "MUNICIPIO": r.MUNICIPIO,
                   "UF": r.UF, "ORIGEM": r.ORIGEM or "MANUAL"} for r in rows],
        "total": total, "pagina": pagina, "por_pagina": por_pagina, "paginas": paginas,
    }


@router.get("/documento/{documento}", summary="Consultar cliente por CNPJ/CPF", response_model=ClienteSaida,
            description="Útil para saber se o cliente já existe antes de criar (pontuação é ignorada).",
            responses=respostas(404))
def por_documento(documento: str, cli: ClienteApi = escopo("clientes:ler")) -> dict:
    r = ClienteRepository().buscar_por_documento(so_digitos(documento))
    if r is None or not so_digitos(documento):
        raise ErroApi(404, "nao_encontrado", "Nenhum cliente com este CNPJ/CPF.")
    return ClienteView().buscar(r.ID_CLIENTE)


@router.get("/{id_cliente}", summary="Consultar cliente", response_model=ClienteSaida, responses=respostas(404))
def buscar(id_cliente: int, cli: ClienteApi = escopo("clientes:ler")) -> dict:
    return ClienteView().buscar(id_cliente)


@router.post("", summary="Criar cliente", response_model=ClienteSaida, status_code=status.HTTP_201_CREATED,
             description="CNPJ/CPF é único: se já existir, responde 409 (consulte antes por "
                         "`GET /v1/clientes/documento/{cnpj}`). Para emitir NFS-e o cliente precisa de "
                         "endereço com COD_MUNICIPIO (IBGE).",
             responses=respostas(400, 409))
def criar(dados: ClienteEntrada, cli: ClienteApi = escopo("clientes:escrever")) -> dict:
    v = ClienteView()
    novo = v.salvar(Cliente(**dados.model_dump(), ORIGEM="API"))
    return v.buscar(novo["ID_CLIENTE"])


@router.patch("/{id_cliente}", summary="Alterar cliente", response_model=ClienteSaida,
              description="Envie só os campos que mudam. Para apagar um campo opcional, envie `null`.",
              responses=respostas(400, 404, 409))
def alterar(id_cliente: int, dados: ClienteAlteracao, cli: ClienteApi = escopo("clientes:escrever")) -> dict:
    v = ClienteView()
    atual = v.buscar(id_cliente)
    novo = {**{c: atual[c] for c in _CAMPOS}, **sem_nulos(dados)}
    if not novo.get("RAZAO_SOCIAL"):
        raise ErroApi(400, "validacao", "RAZAO_SOCIAL não pode ficar vazia.")
    v.salvar(Cliente(ID_CLIENTE=id_cliente, ORIGEM=atual["ORIGEM"] or "MANUAL", **novo))
    return v.buscar(id_cliente)


@router.delete("/{id_cliente}", summary="Excluir cliente", status_code=status.HTTP_204_NO_CONTENT,
               description="Cliente com NFS-e ou contas lançadas não pode ser excluído (409).",
               responses=respostas(404, 409))
def excluir(id_cliente: int, cli: ClienteApi = escopo("clientes:escrever")) -> Response:
    ClienteView().deletar(id_cliente)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
