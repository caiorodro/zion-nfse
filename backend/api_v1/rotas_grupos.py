"""Grupos e subgrupos de contas (plano de contas)."""

from typing import Literal, Optional

from fastapi import APIRouter, Query, Response, status

from api_v1.erros import ErroApi
from api_v1.esquemas import (
    GrupoAlteracao, GrupoEntrada, GrupoSaida, SubgrupoAlteracao, SubgrupoEntrada, sem_nulos,
)
from api_v1.seguranca import ClienteApi, escopo
from api_v1.util import respostas
from infra.repositories.grupoContaRepository import GrupoContaRepository
from views.grupoConta import GrupoConta, GrupoContaView, SubgrupoConta

router = APIRouter(prefix="/grupos", tags=["Grupos de contas"])


@router.get("", summary="Listar grupos", response_model=dict,
            responses={200: {"description": "`{\"itens\": [Grupo…]}` — cada grupo com seus SUBGRUPOS.",
                             "content": {"application/json": {"example": {"itens": [{
                                 "ID_GRUPO": 1, "NOME": "SERVIÇOS PRESTADOS", "TIPO": "R",
                                 "TIPO_TEXTO": "Crédito", "ATIVO": 1,
                                 "SUBGRUPOS": [{"ID_SUBGRUPO": 3, "NOME": "MENSALIDADES", "ATIVO": 1}]}]}}}},
                       **respostas(400)})
def listar(tipo: Optional[Literal["R", "P"]] = Query(None, description="R: grupos que valem para contas a receber; P: a pagar. Vazio = todos."),
           so_ativos: bool = Query(False, description="true = só grupos e subgrupos ativos."),
           cli: ClienteApi = escopo("grupos:ler")) -> dict:
    return {"itens": GrupoContaView().listar(tipo or "", so_ativos)}


@router.get("/{id_grupo}", summary="Consultar grupo", response_model=GrupoSaida, responses=respostas(404))
def buscar(id_grupo: int, cli: ClienteApi = escopo("grupos:ler")) -> dict:
    return GrupoContaView().buscar(id_grupo)


@router.post("", summary="Criar grupo", response_model=GrupoSaida, status_code=status.HTTP_201_CREATED,
             responses=respostas(400, 409))
def criar(dados: GrupoEntrada, cli: ClienteApi = escopo("grupos:escrever")) -> dict:
    return GrupoContaView().salvar(GrupoConta(NOME=dados.NOME, TIPO=dados.TIPO, ATIVO=int(dados.ATIVO)))


@router.patch("/{id_grupo}", summary="Alterar grupo", response_model=GrupoSaida,
              description="Envie só os campos que mudam. Grupo usado em contas não pode deixar de valer "
                          "para o tipo dessas contas.",
              responses=respostas(400, 404, 409))
def alterar(id_grupo: int, dados: GrupoAlteracao, cli: ClienteApi = escopo("grupos:escrever")) -> dict:
    v = GrupoContaView()
    atual = v.buscar(id_grupo)
    novo = {"NOME": atual["NOME"], "TIPO": atual["TIPO"], "ATIVO": atual["ATIVO"], **sem_nulos(dados)}
    return v.salvar(GrupoConta(ID_GRUPO=id_grupo, NOME=novo["NOME"], TIPO=novo["TIPO"],
                               ATIVO=int(bool(novo["ATIVO"]))))


@router.delete("/{id_grupo}", summary="Excluir grupo", status_code=status.HTTP_204_NO_CONTENT,
               description="Grupo já usado em contas não é excluído (409): inative-o com PATCH `{\"ATIVO\": false}`.",
               responses=respostas(404, 409))
def excluir(id_grupo: int, cli: ClienteApi = escopo("grupos:escrever")) -> Response:
    GrupoContaView().excluir(id_grupo)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ subgrupos
def _subgrupo_do_grupo(id_grupo: int, id_subgrupo: int):
    s = GrupoContaRepository().buscar_subgrupo(id_subgrupo)
    if s is None or s.ID_GRUPO != id_grupo:
        raise ErroApi(404, "nao_encontrado", "Subgrupo não encontrado neste grupo.")
    return s


@router.post("/{id_grupo}/subgrupos", summary="Criar subgrupo", response_model=GrupoSaida,
             status_code=status.HTTP_201_CREATED, description="Devolve o grupo com a lista de subgrupos atualizada.",
             responses=respostas(400, 404, 409))
def criar_subgrupo(id_grupo: int, dados: SubgrupoEntrada, cli: ClienteApi = escopo("grupos:escrever")) -> dict:
    return GrupoContaView().salvar_subgrupo(SubgrupoConta(ID_GRUPO=id_grupo, NOME=dados.NOME,
                                                          ATIVO=int(dados.ATIVO)))


@router.patch("/{id_grupo}/subgrupos/{id_subgrupo}", summary="Alterar subgrupo", response_model=GrupoSaida,
              responses=respostas(400, 404, 409))
def alterar_subgrupo(id_grupo: int, id_subgrupo: int, dados: SubgrupoAlteracao,
                     cli: ClienteApi = escopo("grupos:escrever")) -> dict:
    s = _subgrupo_do_grupo(id_grupo, id_subgrupo)
    novo = {"NOME": s.NOME, "ATIVO": int(s.ATIVO), **sem_nulos(dados)}
    return GrupoContaView().salvar_subgrupo(SubgrupoConta(ID_SUBGRUPO=id_subgrupo, ID_GRUPO=id_grupo,
                                                          NOME=novo["NOME"], ATIVO=int(bool(novo["ATIVO"]))))


@router.delete("/{id_grupo}/subgrupos/{id_subgrupo}", summary="Excluir subgrupo", response_model=GrupoSaida,
               description="Subgrupo usado em contas não é excluído (409): inative-o.",
               responses=respostas(404, 409))
def excluir_subgrupo(id_grupo: int, id_subgrupo: int, cli: ClienteApi = escopo("grupos:escrever")) -> dict:
    _subgrupo_do_grupo(id_grupo, id_subgrupo)
    return GrupoContaView().excluir_subgrupo(id_subgrupo)
