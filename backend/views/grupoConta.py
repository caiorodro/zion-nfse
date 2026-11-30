"""Cadastro do plano de contas: grupo de contas (obrigatório na conta) e
subgrupo (opcional, pertence a um grupo).

TIPO do grupo: 'R' crédito, 'P' débito, 'A' ambos. Grupo/subgrupo já usado
em alguma conta não é excluído, só inativado.
"""

from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, status

from infra.repositories.grupoContaRepository import GrupoContaRepository

TIPOS_GRUPO = {"R": "Crédito", "P": "Débito", "A": "Crédito e débito"}


@dataclass
class GrupoConta:
    ID_GRUPO: int = 0
    NOME: str = ""
    TIPO: str = "A"
    ATIVO: int = 1


@dataclass
class SubgrupoConta:
    ID_SUBGRUPO: int = 0
    ID_GRUPO: int = 0
    NOME: str = ""
    ATIVO: int = 1


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _nome(valor: Optional[str]) -> str:
    nome = " ".join((valor or "").split()).upper()[:60]
    if not nome:
        _erro("Informe o nome.")
    return nome


class GrupoContaView:
    def __init__(self):
        self._repo = GrupoContaRepository()

    def listar(self, tipo: str = "", so_ativos: bool = False) -> list:
        if tipo and tipo not in ("R", "P"):
            _erro("Tipo inválido.")
        subs: dict = {}
        for s in self._repo.subgrupos():
            if so_ativos and not s.ATIVO:
                continue
            subs.setdefault(s.ID_GRUPO, []).append(
                {"ID_SUBGRUPO": s.ID_SUBGRUPO, "NOME": s.NOME, "ATIVO": int(s.ATIVO)}
            )
        return [
            {
                "ID_GRUPO": g.ID_GRUPO,
                "NOME": g.NOME,
                "TIPO": g.TIPO,
                "TIPO_TEXTO": TIPOS_GRUPO.get(g.TIPO, g.TIPO),
                "ATIVO": int(g.ATIVO),
                "SUBGRUPOS": subs.get(g.ID_GRUPO, []),
            }
            for g in self._repo.listar(tipo, so_ativos)
        ]

    def _exige(self, id_grupo: int):
        g = self._repo.buscar(id_grupo)
        if g is None:
            _erro("Grupo de contas não encontrado.", status.HTTP_404_NOT_FOUND)
        return g

    def buscar(self, id_grupo: int) -> dict:
        self._exige(id_grupo)
        return next(g for g in self.listar() if g["ID_GRUPO"] == id_grupo)

    def salvar(self, g: GrupoConta) -> dict:
        nome = _nome(g.NOME)
        if g.TIPO not in TIPOS_GRUPO:
            _erro("Tipo inválido (crédito, débito ou ambos).")
        ativo = 1 if g.ATIVO else 0
        if self._repo.nome_em_uso(nome, g.TIPO, g.ID_GRUPO or 0):
            _erro("Já existe um grupo com este nome.", status.HTTP_409_CONFLICT)
        if g.ID_GRUPO:
            self._exige(g.ID_GRUPO)
            # Não deixa o grupo deixar de valer para um tipo que já o usa.
            em_uso = self._repo.tipos_em_uso(g.ID_GRUPO)
            if g.TIPO != "A" and em_uso - {g.TIPO}:
                _erro("Este grupo já é usado em contas de "
                      + " e ".join(TIPOS_GRUPO[t].lower() for t in sorted(em_uso))
                      + ". Mantenha o tipo ou use 'Crédito e débito'.", status.HTTP_409_CONFLICT)
            self._repo.atualizar(g.ID_GRUPO, nome, g.TIPO, ativo)
            return self.buscar(g.ID_GRUPO)
        return self.buscar(self._repo.inserir(nome, g.TIPO, ativo))

    def excluir(self, id_grupo: int) -> None:
        self._exige(id_grupo)
        if self._repo.grupo_em_uso(id_grupo):
            _erro("Grupo usado em contas não pode ser excluído. Inative-o.", status.HTTP_409_CONFLICT)
        self._repo.deletar(id_grupo)

    def salvar_subgrupo(self, s: SubgrupoConta) -> dict:
        nome = _nome(s.NOME)
        if s.ID_SUBGRUPO:
            atual = self._repo.buscar_subgrupo(s.ID_SUBGRUPO)
            if atual is None:
                _erro("Subgrupo não encontrado.", status.HTTP_404_NOT_FOUND)
            id_grupo = atual.ID_GRUPO
        else:
            id_grupo = s.ID_GRUPO
            self._exige(id_grupo)
        if self._repo.subgrupo_nome_em_uso(id_grupo, nome, s.ID_SUBGRUPO or 0):
            _erro("Já existe um subgrupo com este nome neste grupo.", status.HTTP_409_CONFLICT)
        ativo = 1 if s.ATIVO else 0
        if s.ID_SUBGRUPO:
            self._repo.atualizar_subgrupo(s.ID_SUBGRUPO, nome, ativo)
        else:
            self._repo.inserir_subgrupo(id_grupo, nome, ativo)
        return self.buscar(id_grupo)

    def excluir_subgrupo(self, id_subgrupo: int) -> dict:
        s = self._repo.buscar_subgrupo(id_subgrupo)
        if s is None:
            _erro("Subgrupo não encontrado.", status.HTTP_404_NOT_FOUND)
        if self._repo.subgrupo_em_uso(id_subgrupo):
            _erro("Subgrupo usado em contas não pode ser excluído. Inative-o.",
                  status.HTTP_409_CONFLICT)
        self._repo.deletar_subgrupo(id_subgrupo)
        return self.buscar(s.ID_GRUPO)
