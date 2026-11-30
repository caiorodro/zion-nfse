from dataclasses import dataclass, field
from typing import List, Optional

# Escopos da API aberta (v1): permissão por recurso, leitura x escrita.
ESCOPOS = {
    "grupos:ler": "Listar e consultar grupos e subgrupos de contas",
    "grupos:escrever": "Criar, alterar e excluir grupos e subgrupos de contas",
    "contas:ler": "Listar e consultar contas a receber e a pagar",
    "contas:escrever": "Criar, alterar, baixar, cancelar e excluir contas",
    "clientes:ler": "Listar e consultar clientes (tomadores)",
    "clientes:escrever": "Criar, alterar e excluir clientes",
    "emitentes:ler": "Listar e consultar emitentes (prestadores)",
    "emitentes:escrever": "Criar e alterar emitentes e enviar o certificado A1",
    "nfse:ler": "Listar e consultar NFS-e, baixar XML e DANFSe, exportar os XMLs do período (ZIP)",
    "nfse:emitir": "Emitir NFS-e (individual e em lote) e cancelar notas",
}


@dataclass
class ApiCliente:
    """Credencial de integração (cadastro pela tela do sistema)."""
    ID_API_CLIENTE: int = 0
    NOME: str = ""
    ESCOPOS: List[str] = field(default_factory=list)
    IPS_PERMITIDOS: Optional[str] = None   # vazio = qualquer IP; senão IPs/redes separados por vírgula
    ATIVO: int = 1
