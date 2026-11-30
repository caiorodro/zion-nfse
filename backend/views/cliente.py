"""Regra de negócio do cadastro de Clientes (tomadores da NFS-e)."""

from fastapi import HTTPException, status

from base.documento import documento_valido, so_digitos
from base.qBase import qBase
from infra.repositories.clienteRepository import ClienteRepository
from infra.schema import agora
from integracoes.consultaPublica import consultar_cep, consultar_cnpj
from models.cliente import Cliente, ListaCliente

_POR_PAGINA = 50


def _texto(valor, tamanho: int, upper: bool = False):
    if valor is None:
        return None
    valor = str(valor).strip()
    if upper:
        valor = valor.upper()
    return valor[:tamanho] if valor else None


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


class ClienteView:
    def __init__(self):
        self.qBase = qBase()
        self._clientes = ClienteRepository()

    def listar(self, texto: str = "", pagina: int = 1) -> dict:
        texto = texto.strip()
        total = self._clientes.contar(texto)
        paginas = max(1, (total + _POR_PAGINA - 1) // _POR_PAGINA)
        pagina = min(max(1, pagina), paginas)
        rows = self._clientes.listar(texto, _POR_PAGINA, (pagina - 1) * _POR_PAGINA)
        return {
            "itens": [
                ListaCliente(
                    ID_CLIENTE=r.ID_CLIENTE,
                    RAZAO_SOCIAL=r.RAZAO_SOCIAL or "",
                    NOME_FANTASIA=r.NOME_FANTASIA,
                    CNPJ=r.CNPJ,
                    MUNICIPIO=r.MUNICIPIO,
                    UF=r.UF,
                    ORIGEM=r.ORIGEM or "MANUAL",
                ).__dict__
                for r in rows
            ],
            "total": total,
            "pagina": pagina,
            "paginas": paginas,
        }

    def buscar(self, id_cliente: int) -> dict:
        r = self._clientes.buscar(id_cliente)
        if r is None:
            _erro("Cliente não encontrado.", status.HTTP_404_NOT_FOUND)
        return Cliente(**{k: getattr(r, k) for k in Cliente.__dataclass_fields__}).__dict__

    def normalizar(self, c: Cliente) -> dict:
        """Limpa e valida os campos. Usado pelo cadastro e pela importação do Cora."""
        razao = _texto(c.RAZAO_SOCIAL, 150, upper=True)
        if not razao:
            _erro("Informe a razão social.")

        doc = so_digitos(c.CNPJ)
        if doc and not documento_valido(doc):
            _erro("CNPJ/CPF inválido. Confira os dígitos.")

        cep = so_digitos(c.CEP)
        if cep and len(cep) != 8:
            _erro("CEP deve ter 8 dígitos.")

        cod_mun = so_digitos(c.COD_MUNICIPIO)
        if cod_mun and len(cod_mun) != 7:
            _erro("Código IBGE do município deve ter 7 dígitos.")

        email = _texto(c.EMAIL, 120)
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            _erro("E-mail inválido.")

        return {
            "RAZAO_SOCIAL": razao,
            "NOME_FANTASIA": _texto(c.NOME_FANTASIA, 150, upper=True),
            "CNPJ": doc or None,
            "ENDERECO": _texto(c.ENDERECO, 200, upper=True),
            "NUMERO_ENDERECO": _texto(c.NUMERO_ENDERECO, 12, upper=True),
            "COMPLEMENTO": _texto(c.COMPLEMENTO, 60, upper=True),
            "BAIRRO": _texto(c.BAIRRO, 100, upper=True),
            "CEP": cep or None,
            "MUNICIPIO": _texto(c.MUNICIPIO, 80, upper=True),
            "COD_MUNICIPIO": cod_mun or None,
            "UF": _texto(c.UF, 2, upper=True),
            "EMAIL": email.lower() if email else None,
            "TELEFONE": so_digitos(c.TELEFONE)[:20] or None,
            "ORIGEM": (c.ORIGEM or "MANUAL")[:20],
        }

    def salvar(self, c: Cliente) -> dict:
        dados = self.normalizar(c)
        id_atual = c.ID_CLIENTE if c.ID_CLIENTE and c.ID_CLIENTE > 0 else 0

        if dados["CNPJ"] and self._clientes.documento_em_uso(dados["CNPJ"], id_atual):
            _erro("Já existe um cliente com este CNPJ/CPF.", status.HTTP_409_CONFLICT)

        if id_atual:
            if self._clientes.buscar(id_atual) is None:
                _erro("Cliente não encontrado.", status.HTTP_404_NOT_FOUND)
            self._clientes.atualizar(id_atual, dados, agora())
            return {"ID_CLIENTE": id_atual}

        return {"ID_CLIENTE": self._clientes.inserir(dados, agora())}

    def deletar(self, id_cliente: int) -> None:
        if self._clientes.buscar(id_cliente) is None:
            _erro("Cliente não encontrado.", status.HTTP_404_NOT_FOUND)
        if self._clientes.tem_nfse(id_cliente):
            _erro("Cliente possui NFS-e lançada e não pode ser excluído.", status.HTTP_409_CONFLICT)
        if self._clientes.tem_conta(id_cliente):
            _erro("Cliente possui contas a receber e não pode ser excluído.",
                  status.HTTP_409_CONFLICT)
        self._clientes.deletar(id_cliente)

    # ----------------------------------------------------------- consultas
    def consultar_cep(self, cep: str) -> dict:
        if len(so_digitos(cep)) != 8:
            _erro("Informe um CEP válido com 8 dígitos.")
        dados = consultar_cep(cep)
        if dados is None:
            _erro("CEP não encontrado.", status.HTTP_404_NOT_FOUND)
        return dados

    def consultar_cnpj(self, cnpj: str) -> dict:
        if not documento_valido(cnpj) or len(so_digitos(cnpj)) != 14:
            _erro("Informe um CNPJ válido.")
        dados = consultar_cnpj(cnpj)
        if dados is None:
            _erro("CNPJ não encontrado na Receita (ou serviço indisponível).", status.HTTP_404_NOT_FOUND)
        return dados
