from fastapi import APIRouter, Depends, Response, status

from base.authentication import usuario_atual
from views.grupoConta import GrupoConta, GrupoContaView, SubgrupoConta

router = APIRouter(prefix="/grupos-conta", tags=["grupos de contas"],
                   dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(tipo: str = "", so_ativos: bool = False) -> list:
    return GrupoContaView().listar(tipo, so_ativos)


@router.post("")
def salvar(dados: GrupoConta) -> dict:
    return GrupoContaView().salvar(dados)


@router.delete("/{id_grupo}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(id_grupo: int) -> Response:
    GrupoContaView().excluir(id_grupo)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/subgrupos")
def salvar_subgrupo(dados: SubgrupoConta) -> dict:
    return GrupoContaView().salvar_subgrupo(dados)


@router.delete("/subgrupos/{id_subgrupo}")
def excluir_subgrupo(id_subgrupo: int) -> dict:
    return GrupoContaView().excluir_subgrupo(id_subgrupo)
