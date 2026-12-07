"""
Teste de regressão: emissão de NFS-e pela API Nacional (Sefin Nacional, REST).

Roda 100% OFFLINE (Sefin, assinatura e montagem via nfelib mockadas; contadores e
logs em diretório temporário) — seguro na máquina do Bruno e na VPS.

Como rodar (a partir da raiz do projeto):
    python tests/test_emissao_nacional.py

Os corpos de resposta e a DPS de exemplo são os REAIS do teste em homologação de
12/11/2026 (docs/incidente_l120_simples_nacional_2026-11.md, seção 8).
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("IUGU_API_TOKEN", "token-de-teste")  # Settings exige; nada é chamado

import httpx  # noqa: E402
from lxml import etree  # noqa: E402

from src import nfse_df  # noqa: E402

_falhas = 0


def _check(nome: str, cond: bool) -> None:
    global _falhas
    if not cond:
        _falhas += 1
    print(f"  [{'OK  ' if cond else 'FALHOU'}] {nome}")


# Saída de _montar_xml_dps (leiaute Nota Control v1.01) — a que a Sefin recusou com E1235.
DPS_ID = "DPS530010822798774500014200001000000000900001"
DPS_NOTA_CONTROL = (
    '<DPS xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.01">'
    f'<infDPS Id="{DPS_ID}"><tpAmb>2</tpAmb>'
    "<dhEmi>2026-11-12T14:17:52-03:00</dhEmi><verAplic>iugu-nfse-df-0.3</verAplic><serie>00001</serie>"
    "<nDPS>900001</nDPS><dCompet>2026-11-12</dCompet><tpEmit>1</tpEmit><cLocEmi>5300108</cLocEmi>"
    "<prest><CNPJ>27987745000142</CNPJ><IM>0781513100130</IM><xNome>MEGATEAM SERVICOS DE TI LTDA</xNome>"
    "<regTrib><opSimpNac>3</opSimpNac><regApTribSN>1</regApTribSN><regEspTrib>0</regEspTrib></regTrib></prest>"
    "<toma><CNPJ>36342291000143</CNPJ><xNome>MEGASUPORTE SERVICOS DE TI LTDA</xNome><end><endNac>"
    "<cMun>5300108</cMun><CEP>70040010</CEP></endNac><xLgr>SBN Quadra 1</xLgr><nro>S/N</nro>"
    "<xBairro>Asa Norte</xBairro></end></toma>"
    "<serv><locPrest><cLocPrestacao>5300108</cLocPrestacao></locPrest><cServ><cTribNac>010701</cTribNac>"
    "<cTribMun>1071</cTribMun><xDescServ>TESTE</xDescServ><cNBS>115013000</cNBS></cServ></serv>"
    "<valores><vServPrest><vServ>1.00</vServ></vServPrest><trib><tribMun><tribISSQN>1</tribISSQN>"
    "<tpRetISSQN>1</tpRetISSQN><pAliq>2.00</pAliq></tribMun><totTrib><pTotTribSN>7.48</pTotTribSN></totTrib>"
    "</trib></valores>"
    "<IBSCBS><finNFSe>0</finNFSe><indFinal>0</indFinal><cIndOp>000000</cIndOp><indDest>0</indDest><valores>"
    "<trib><gIBSCBS><CST>900</CST><cClassTrib>900001</cClassTrib></gIBSCBS></trib></valores></IBSCBS>"
    "</infDPS></DPS>"
)


def _no(xml: str, nome: str):
    """1º elemento (ordem de documento) com esse nome local."""
    for e in etree.fromstring(xml.encode("utf-8")).iter():
        if etree.QName(e).localname == nome:
            return e
    return None


def _filhos(xml: str, nome: str) -> list[str]:
    return [etree.QName(f).localname for f in _no(xml, nome)]


def _texto(xml: str, nome: str) -> str:
    return _no(xml, nome).text


def teste_ajuste_leiaute_producao() -> None:
    print("1b) _ajustar_dps_para_sefin — produção (XSD v1.01-20260209, E1235 em 12/11/2026):")
    s = nfse_df.settings
    with patch.object(s, "nfse_ambiente", "producao"), patch.object(s, "nfse_sefin_leiaute_novo", None):
        x = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL)
    _check("produção: infDPS sem finNFSe e sem IBSCBS", _filhos(x, "infDPS") == [
        "tpAmb", "dhEmi", "verAplic", "serie", "nDPS", "dCompet", "tpEmit",
        "cLocEmi", "prest", "toma", "serv", "valores"])
    _check("produção: cNBS depois de xDescServ",
           _filhos(x, "cServ") == ["cTribNac", "cTribMun", "xDescServ", "cNBS"])
    _check("produção: prest sem IM e sem xNome", _filhos(x, "prest") == ["CNPJ", "regTrib"])
    _check("produção: cTribMun = 001", _texto(x, "cTribMun") == "001")
    _check("produção: sem retenção, sem pAliq", _filhos(x, "tribMun") == ["tribISSQN", "tpRetISSQN"])
    # quando a produção adotar o leiaute da produção restrita, vira-se por .env, sem deploy
    with patch.object(s, "nfse_ambiente", "producao"), patch.object(s, "nfse_sefin_leiaute_novo", True):
        n = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL)
    _check("produção com NFSE_SEFIN_LEIAUTE_NOVO=true: finNFSe após tpEmit",
           _filhos(n, "infDPS")[6:8] == ["tpEmit", "finNFSe"]
           and _filhos(n, "cServ") == ["cTribNac", "cTribMun", "cNBS", "xDescServ"])


def teste_dhemi_com_folga() -> None:
    print("1c) _ajustar_dps_para_sefin — dhEmi com folga (E0008 em 04 e 05/12/2026):")
    x = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL)
    _check("dhEmi recua 60s (relógio da Sefin atrasado em relação ao nosso)",
           _texto(x, "dhEmi") == "2026-11-12T14:16:52-03:00")
    virada = DPS_NOTA_CONTROL.replace("2026-11-12T14:17:52-03:00", "2026-11-12T00:00:20-03:00")
    _check("dhEmi não recua para o dia anterior (dCompet ficaria depois da emissão)",
           _texto(nfse_df._ajustar_dps_para_sefin(virada), "dhEmi") == "2026-11-12T00:00:00-03:00")


def teste_ajuste_leiaute() -> None:
    print("1) _ajustar_dps_para_sefin — leiaute da produção restrita (homologação) em 12/11/2026:")
    with patch.object(nfse_df.settings, "nfse_ambiente", "homologacao"):
        x = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL)
    _check("infDPS na ordem aceita (finNFSe após tpEmit, indDest antes de serv, sem IBSCBS)", _filhos(x, "infDPS") == [
        "tpAmb", "dhEmi", "verAplic", "serie", "nDPS", "dCompet", "tpEmit",
        "finNFSe", "cLocEmi", "prest", "toma", "indDest", "serv", "valores"])
    _check("indDest = 0 (destinatário é o próprio tomador)", _texto(x, "indDest") == "0")
    _check("finNFSe = 0", _texto(x, "finNFSe") == "0")
    _check("prest sem IM e sem xNome", _filhos(x, "prest") == ["CNPJ", "regTrib"])
    _check("nome do tomador preservado", _filhos(x, "toma") == ["CNPJ", "xNome", "end"])
    _check("cServ: cNBS antes de xDescServ",
           _filhos(x, "cServ") == ["cTribNac", "cTribMun", "cNBS", "xDescServ"])
    _check("cTribMun = 001", _texto(x, "cTribMun") == "001")
    _check("sem retenção: sem pAliq", _filhos(x, "tribMun") == ["tribISSQN", "tpRetISSQN"])
    _check("Id da DPS preservado", f'Id="{DPS_ID}"' in x)
    _check("sem competência: dCompet inalterado", _texto(x, "dCompet") == "2026-11-12")

    r = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL, iss_retido=True)
    _check("retido: tpRetISSQN=2 e pAliq mantido",
           _texto(r, "tpRetISSQN") == "2"
           and _filhos(r, "tribMun") == ["tribISSQN", "tpRetISSQN", "pAliq"]
           and _texto(r, "pAliq") == "2.00")

    with patch.object(nfse_df, "hoje_br", return_value=date(2026, 11, 12)):
        atual = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL, competencia="2026-11")
        passado = nfse_df._ajustar_dps_para_sefin(DPS_NOTA_CONTROL, competencia="2026-10")
    _check("competência do mês corrente não vira data futura", _texto(atual, "dCompet") == "2026-11-12")
    _check("competência de mês passado = último dia do mês", _texto(passado, "dCompet") == "2026-10-31")


CHAVE = "53001082227987745000142000000000000126112332975926"


def _nfse_xml(cnpj_tomador: str = "36342291000143", valor: str = "1.00") -> str:
    """NFS-e como a Sefin devolve: dados da nota + a DPS de origem embutida."""
    return (
        '<?xml version="1.0" encoding="utf-8"?><NFSe versao="1.01" xmlns="http://www.sped.fazenda.gov.br/nfse">'
        f'<infNFSe Id="NFS{CHAVE}"><xLocEmi>Brasília</xLocEmi><nNFSe>1</nNFSe><cStat>100</cStat>'
        f'<DPS versao="1.01"><infDPS Id="{DPS_ID}"><toma><CNPJ>{cnpj_tomador}</CNPJ></toma>'
        f"<valores><vServPrest><vServ>{valor}</vServ></vServPrest></valores></infDPS></DPS>"
        "</infNFSe></NFSe>"
    )


NFSE_XML = _nfse_xml()


def _gzip_b64(texto: str) -> str:
    return base64.b64encode(gzip.compress(texto.encode("utf-8"))).decode()


RESP_201 = {"tipoAmbiente": 2, "versaoAplicativo": "SefinNacional_1.6.0", "idDps": "NFS" + CHAVE,
            "chaveAcesso": CHAVE, "nfseXmlGZipB64": _gzip_b64(NFSE_XML), "alertas": None}
ERRO_E0625 = {"tipoAmbiente": 2, "idDPS": DPS_ID, "erros": [{
    "Codigo": "E0625", "Descricao": "Não é permitido informar alíquota quando não há indicação de retenção do ISSQN",
    "Complemento": None}]}
ERRO_E2404 = {"tipoAmbiente": 0, "erro": {
    "codigo": "E2404", "descricao": "Não foi gerada uma NFS-e com o identificador de DPS informado"}}


def teste_transporte() -> None:
    print("2) Sefin — empacotamento e leitura da resposta:")
    xml = "<DPS>ç</DPS>"
    pacote = nfse_df._empacotar_dps(xml)
    _check("ida e volta gzip+b64, com declaração XML",
           nfse_df._desempacotar_xml(pacote) == '<?xml version="1.0" encoding="UTF-8"?>' + xml)
    _check("declaração XML não é duplicada",
           nfse_df._desempacotar_xml(nfse_df._empacotar_dps('<?xml version="1.0" encoding="UTF-8"?>' + xml)).count("<?xml") == 1)

    ok = nfse_df._parsear_resposta_sefin(201, RESP_201)
    _check("201 -> sucesso, número e chave",
           ok["sucesso"] and ok["numero_nfse"] == "1" and ok["chave_acesso"] == CHAVE and ok["xml_nfse"] == NFSE_XML)
    rej = nfse_df._parsear_resposta_sefin(400, ERRO_E0625)
    _check("400 -> erro com código e descrição",
           not rej["sucesso"] and "E0625" in rej["mensagem_erro"] and "alíquota" in rej["mensagem_erro"])
    compl = nfse_df._parsear_resposta_sefin(400, {"erros": [
        {"Codigo": "E1235", "Descricao": "Falha no esquema XML do DF-e.", "Complemento": "cLocEmi inválido"}]})
    _check("complemento do erro aparece", "cLocEmi inválido" in compl["mensagem_erro"])
    um = nfse_df._parsear_resposta_sefin(404, ERRO_E2404)
    _check("formato 'erro' (minúsculo) também é lido", not um["sucesso"] and "E2404" in um["mensagem_erro"])
    _check("201 sem XML não é sucesso", not nfse_df._parsear_resposta_sefin(201, {"chaveAcesso": CHAVE})["sucesso"])
    _check("200 com XML não é emissão (só 201)", not nfse_df._parsear_resposta_sefin(200, RESP_201)["sucesso"])
    vazio = nfse_df._parsear_resposta_sefin(500, {})
    _check("corpo vazio -> erro citando o HTTP", not vazio["sucesso"] and "500" in vazio["mensagem_erro"])


class _RespFake:
    def __init__(self, status: int, texto: str):
        self.status_code, self.text = status, texto

    def json(self):
        import json as _json
        return _json.loads(self.text)


class _ClientFake:
    """Substitui httpx.Client: registra a chamada e devolve a resposta programada."""
    chamadas: list = []
    resposta = None

    def __init__(self, **kw):
        _ClientFake.kw = kw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def request(self, metodo, url, json=None):
        _ClientFake.chamadas.append((metodo, url, json))
        return _ClientFake.resposta


def teste_nao_json() -> None:
    print("3) _sefin_request — mTLS e respostas que não são JSON:")
    with tempfile.TemporaryDirectory() as t:
        cert, key = Path(t) / "c.pem", Path(t) / "k.pem"
        cert.write_text("c"), key.write_text("k")
        _ClientFake.chamadas = []
        with patch.object(nfse_df, "_pkcs12_to_pem_tempfiles", return_value=(cert, key)), \
                patch.object(nfse_df.httpx, "Client", _ClientFake), \
                patch.object(nfse_df.settings, "nfse_ambiente", "homologacao"):
            _ClientFake.resposta = _RespFake(403, "<html><body>403 - Forbidden</body></html>")
            status, corpo = nfse_df._sefin_request("GET", "/nfse/x")
            _check("HTML 403 não explode e vira erro legível",
                   status == 403 and corpo["erro"]["codigo"] == "HTTP403" and "<html" in corpo["erro"]["descricao"])
            _check("URL = base de homologação + caminho", _ClientFake.chamadas[-1][1]
                   == "https://sefin.producaorestrita.nfse.gov.br/SefinNacional/nfse/x")
            _check("usa o A1 (mTLS) e não desliga a verificação TLS",
                   _ClientFake.kw.get("cert") == (str(cert), str(key)) and _ClientFake.kw.get("verify", True) is not False)
            _check("PEMs temporários removidos", not cert.exists() and not key.exists())

            cert.write_text("c"), key.write_text("k")
            _ClientFake.resposta = _RespFake(201, '{"chaveAcesso": "1"}')
            status, corpo = nfse_df._sefin_request("POST", "/nfse", {"dpsXmlGZipB64": "abc"})
            _check("JSON devolvido como dict e corpo enviado como JSON",
                   (status, corpo) == (201, {"chaveAcesso": "1"})
                   and _ClientFake.chamadas[-1][2] == {"dpsXmlGZipB64": "abc"})
        with patch.object(nfse_df.settings, "nfse_ambiente", "producao"):
            _check("produção aponta para sefin.nfse.gov.br",
                   nfse_df._sefin_base() == "https://sefin.nfse.gov.br/SefinNacional")


class _Cenario:
    """Monta o ambiente offline de _emitir_nacional num diretório temporário."""

    def __init__(self, tmp: Path, respostas: list, dry_run: bool = False):
        self.tmp, self.respostas = tmp, list(respostas)
        self.chamadas: list[tuple[str, str]] = []
        self.ids_montados: list[str] = []
        self.corpos_post: list[dict] = []
        self.to_thread: list = []
        self.dry_run = dry_run

    def _montar(self, *, empresa, servico, endereco_tomador, invoice, numero_dps):
        dps_id = "DPS530010822798774500014200001" + numero_dps.zfill(15)
        self.ids_montados.append(dps_id)
        return DPS_NOTA_CONTROL.replace(DPS_ID, dps_id), dps_id

    def _sefin(self, metodo, caminho, corpo=None):
        self.chamadas.append((metodo, caminho))
        if corpo is not None:
            self.corpos_post.append(corpo)
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def emitir(self, invoice_id: str = "INV_A", competencia=None,
               cidade: str = "Brasília", uf: str = "DF") -> dict:
        real_to_thread = asyncio.to_thread

        async def espia(fn, *a, **k):
            self.to_thread.append(fn)
            return await real_to_thread(fn, *a, **k)

        empresa = nfse_df.Empresa(cnpj="36342291000143", razao_social="MEGASUPORTE SERVICOS DE TI LTDA",
                                  email="", codigo_servico="010701", descricao_servico="TESTE", aliquota_iss=2.0)
        invoice = {"id": invoice_id, "total_cents": 100, "payer_address_city": cidade,
                   "payer_address_state": uf, "payer_address_zip_code": "70040010"}
        s, n, t = nfse_df.settings, nfse_df, self.tmp
        with patch.object(s, "nfse_output_dir", str(t)), patch.object(s, "nfse_padrao", "nacional"), \
                patch.object(s, "nfse_ambiente", "homologacao"), patch.object(s, "nfse_dry_run", self.dry_run), \
                patch.object(n, "_COUNTER_FILE", t / ".contador_dps.json"), \
                patch.object(n, "_COUNTER_RPS_FILE", t / ".contador_rps.json"), \
                patch.object(n, "_COUNTER_LOCK_FILE", t / ".contador_dps.lock"), \
                patch.object(n, "NFELIB_DISPONIVEL", True), patch.object(n, "ERPBRASIL_DISPONIVEL", True), \
                patch.object(n, "_validar_configuracao", return_value=[]), \
                patch.object(n, "_montar_xml_dps", side_effect=self._montar), \
                patch.object(n, "_assinar_xml", side_effect=lambda xml, dps_id: xml), \
                patch.object(n, "_sefin_request", side_effect=self._sefin), \
                patch.object(n.asyncio, "to_thread", espia):
            return asyncio.run(n.emitir_nfse(invoice, empresa, competencia=competencia))

    def pendentes_dps(self) -> dict:
        f = self.tmp / ".contador_dps.json"
        return json.loads(f.read_text(encoding="utf-8")).get("pendentes", {}) if f.exists() else {}


def teste_emissao() -> None:
    print("4) _emitir_nacional — emissão pela Sefin:")
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), (201, RESP_201)])
        r = c.emitir()
        dps_id = c.ids_montados[0]
        _check("201 -> sucesso com número e chave",
               r["sucesso"] and r["numero_nfse"] == "1" and r["chave_acesso"] == CHAVE)
        _check("codigo_verificacao = chave de acesso", r["codigo_verificacao"] == CHAVE)
        _check("ordem: GET /dps/<42 dígitos, sem o prefixo DPS> e depois POST /nfse", c.chamadas == [("GET", "/dps/" + dps_id[3:]), ("POST", "/nfse")])
        enviado = nfse_df._desempacotar_xml(c.corpos_post[0]["dpsXmlGZipB64"])
        _check("o que foi enviado já está no leiaute da Sefin (sem IM, com finNFSe)",
               "<IM>" not in enviado and "finNFSe" in enviado and dps_id in enviado)
        log = json.loads((Path(t) / "nfse_INV_A.json").read_text(encoding="utf-8"))
        _check("log nfse_<fatura>.json tem chave_acesso e padrao nacional",
               log["chave_acesso"] == CHAVE and log["padrao"] == "nacional" and log["numero_nfse"] == "1")
        _check("XML da NFS-e arquivado e apontado, byte a byte",
               Path(r["xml_retorno_path"]).read_text(encoding="utf-8") == NFSE_XML)
        _check("reserva da DPS liberada", "INV_A" not in c.pendentes_dps())
        _check("contador de RPS (ABRASF) intocado", not (Path(t) / ".contador_rps.json").exists())
        _check("chamadas à Sefin rodam via asyncio.to_thread", len(c.to_thread) == 2)

    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), (400, ERRO_E0625), (404, ERRO_E2404), (400, ERRO_E0625)])
        r1, r2 = c.emitir(), c.emitir()
        _check("rejeição -> falha com o código da Sefin", not r1["sucesso"] and "E0625" in r1["mensagem_erro"])
        _check("rejeição não queima número: 2ª tentativa reusa o mesmo nDPS",
               len(c.ids_montados) == 2 and c.ids_montados[0] == c.ids_montados[1])
        _check("rejeição não grava índice de nota", not (Path(t) / "nfse_INV_A.json").exists())
        c.respostas = [(404, ERRO_E2404), (400, ERRO_E0625)]
        c.emitir(invoice_id="INV_B")
        _check("outra fatura recebe outro número", c.ids_montados[2] != c.ids_montados[0])

    timeout = httpx.ReadTimeout("tempo esgotado")
    ja_existe = (200, {"chaveAcesso": CHAVE})
    nota = (200, {"chaveAcesso": CHAVE, "nfseXmlGZipB64": _gzip_b64(NFSE_XML)})

    # Fluxo real da recuperação: 1ª tentativa dá timeout depois do aceite; a 2ª reusa o
    # MESMO número (reserva), acha a nota na Sefin e a adota sem reenviar.
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), timeout, ja_existe, nota])
        r1 = c.emitir()
        _check("timeout -> falha sem exceção, reserva mantida",
               not r1["sucesso"] and "Sefin" in r1["mensagem_erro"] and "INV_A" in c.pendentes_dps())
        _check("timeout depois do envio avisa que a nota pode existir e para NÃO emitir no portal",
               "pode ter sido aceita" in r1["mensagem_erro"] and "NÃO emita" in r1["mensagem_erro"])
        r2 = c.emitir()
        _check("recupera_sem_reenviar: 2ª tentativa adota a nota já aceita, sem novo POST",
               r2["sucesso"] and r2["chave_acesso"] == CHAVE and r2["numero_nfse"] == "1"
               and c.ids_montados[0] == c.ids_montados[1]
               and [m for m, _ in c.chamadas] == ["GET", "POST", "GET", "GET"]
               and c.chamadas[3] == ("GET", "/nfse/" + CHAVE))
        _check("recuperação grava o índice e libera a reserva",
               (Path(t) / "nfse_INV_A.json").exists() and "INV_A" not in c.pendentes_dps())

    # C1: número RECÉM-alocado que já existe na Sefin = contador local atrasado. Nunca
    # adotar (em cobrança recorrente, mesmo tomador + mesmo valor é a nota do mês anterior).
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [ja_existe, (404, ERRO_E2404), (201, RESP_201)])
        r = c.emitir()
        _check("número novo que já existe na Sefin NÃO é adotado, mesmo com tomador e valor iguais",
               not r["sucesso"] and "contador" in r["mensagem_erro"] and CHAVE in r["mensagem_erro"]
               and c.chamadas == [("GET", "/dps/" + c.ids_montados[0][3:])]
               and not (Path(t) / "nfse_INV_A.json").exists())
        _check("...e a reserva desse número é solta, para a próxima tentativa pegar o seguinte",
               "INV_A" not in c.pendentes_dps())
        r = c.emitir()
        _check("...próxima tentativa usa o número seguinte e emite",
               r["sucesso"] and c.ids_montados[1] != c.ids_montados[0] and c.chamadas[-1] == ("POST", "/nfse"))

    with tempfile.TemporaryDirectory() as t:
        outra = (200, {"chaveAcesso": CHAVE, "nfseXmlGZipB64": _gzip_b64(_nfse_xml(cnpj_tomador="11222333000181"))})
        c = _Cenario(Path(t), [(404, ERRO_E2404), timeout, ja_existe, outra])
        c.emitir()
        r = c.emitir()
        _check("nota existente de OUTRO tomador não é adotada",
               not r["sucesso"] and "não confere" in r["mensagem_erro"] and CHAVE in r["mensagem_erro"]
               and not (Path(t) / "nfse_INV_A.json").exists()
               and [m for m, _ in c.chamadas].count("POST") == 1)

    # I5: a nota existe mas o XML não veio — é falha de consulta, não "não confere".
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), timeout, ja_existe,
                               (503, {"erro": {"codigo": "HTTP503", "descricao": "indisponível"}})])
        c.emitir()
        r = c.emitir()
        _check("nota existe mas XML indisponível -> mensagem de consulta, reserva mantida, sem POST",
               not r["sucesso"] and "não confere" not in r["mensagem_erro"] and CHAVE in r["mensagem_erro"]
               and "NÃO emita" in r["mensagem_erro"] and "INV_A" in c.pendentes_dps()
               and [m for m, _ in c.chamadas].count("POST") == 1)

    # I2: só envia quando a Sefin CONFIRMA (404) que a DPS não existe.
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(500, {"erro": {"codigo": "HTTP500", "descricao": "<html>erro</html>"}})])
        r = c.emitir()
        _check("consulta da DPS sem resposta clara (500) -> NÃO envia, reserva mantida",
               not r["sucesso"] and "Nada foi enviado" in r["mensagem_erro"]
               and c.chamadas == [("GET", "/dps/" + c.ids_montados[0][3:])] and "INV_A" in c.pendentes_dps())

    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [httpx.ConnectError("sem rede")])
        r = c.emitir()
        _check("queda antes do envio -> mensagem diz que nada foi enviado",
               not r["sucesso"] and "Nada foi enviado" in r["mensagem_erro"]
               and "pode ter sido aceita" not in r["mensagem_erro"])

    # I1: a reserva da DPS não expira (reserva perdida depois do aceite = nota duplicada).
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), timeout, ja_existe, nota])
        c.emitir()
        f = Path(t) / ".contador_dps.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data["pendentes"]["INV_A"]["ts"] -= nfse_df._RPS_PENDENTE_TTL_SEGUNDOS + 86400
        f.write_text(json.dumps(data), encoding="utf-8")
        r = c.emitir()
        _check("reserva de DPS com mais de 30 dias ainda vale: mesmo número, nota recuperada",
               r["sucesso"] and c.ids_montados[0] == c.ids_montados[1]
               and [m for m, _ in c.chamadas].count("POST") == 1)

    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [(404, ERRO_E2404), (201, RESP_201)])
        with patch.object(nfse_df, "_gravar_log_nfse", return_value=None):
            r = c.emitir()
        _check("índice da nota não gravado -> reserva NÃO é liberada (última proteção)",
               r["sucesso"] and "INV_A" in c.pendentes_dps())

    # I4: tomador fora do DF em cidade sem código IBGE mapeado não pode sair como Brasília.
    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [])
        r = c.emitir(cidade="Anápolis", uf="GO")
        _check("cidade fora do DF sem código IBGE -> recusa clara, nada enviado, nenhum número gasto",
               not r["sucesso"] and "Anápolis" in r["mensagem_erro"] and c.chamadas == []
               and not (Path(t) / ".contador_dps.json").exists())
        c.respostas = [(404, ERRO_E2404), (201, RESP_201)]
        _check("cidade mapeada fora do DF (São Paulo/SP) segue normalmente",
               c.emitir(cidade="São Paulo", uf="SP")["sucesso"])

    with tempfile.TemporaryDirectory() as t:
        c = _Cenario(Path(t), [], dry_run=True)
        r = c.emitir()
        _check("dry-run: monta e assina, zero chamadas à Sefin",
               r["sucesso"] and r["numero_nfse"].startswith("DRY-RUN-DPS-") and c.chamadas == []
               and not (Path(t) / "nfse_INV_A.json").exists())


def teste_codigo_servico() -> None:
    # Homologação 12/11/2026: o cadastro real traz "01.07"; a Sefin recusou 010700 com E0310
    # (código inexistente na lista nacional — não há desdobro "00") e aceita 010701.
    print("7) Código de tributação nacional (cTribNac):")
    f = nfse_df._normalizar_cTribNac
    _check('"01.07" do cadastro vira 010701 (desdobro 01, não 00)', f("01.07") == "010701")
    _check('"0107" e "010700" também viram 010701', f("0107") == "010701" and f("010700") == "010701")
    _check("código já completo fica como está", f("010701") == "010701" and f("01.07.02") == "010702")
    _check('outro item: "17.11" vira 171101', f("17.11") == "171101")


def teste_despacho() -> None:
    print("5) emitir_nfse — despacho por padrão e competência:")

    def backend(padrao: str, competencia):
        usados: list[str] = []

        async def abrasf(*a, **k):
            usados.append("abrasf204")
            return {"sucesso": False}

        async def nacional(*a, **k):
            usados.append("nacional")
            return {"sucesso": False}

        with patch.object(nfse_df.settings, "nfse_padrao", padrao), \
                patch.object(nfse_df, "_emitir_abrasf204", abrasf), patch.object(nfse_df, "_emitir_nacional", nacional):
            asyncio.run(nfse_df.emitir_nfse({"id": "X"}, None, competencia=competencia))
        return usados[0]

    _check("despacho_retroativo: 2026-10 com padrao=nacional vai pro ABRASF", backend("nacional", "2026-10") == "abrasf204")
    _check("competência 2026-11 fica no nacional", backend("nacional", "2026-11") == "nacional")
    _check("sem competência fica no nacional", backend("nacional", None) == "nacional")
    _check("padrao=abrasf204 segue no ABRASF", backend("abrasf204", None) == "abrasf204")


def teste_email() -> None:
    print("6) E-mail da nota nacional:")
    from src import email_nfse

    def anexos(msg) -> list[tuple[str, bytes]]:
        return [(p.get_content_type(), p.get_payload(decode=True)) for p in msg.walk()
                if "attachment" in (p.get("Content-Disposition") or "")]

    empresa = nfse_df.Empresa(cnpj="36342291000143", razao_social="MEGASUPORTE", email="fin@exemplo.com.br")
    with tempfile.TemporaryDirectory() as t:
        xml = Path(t) / "dps_1_retorno.xml"
        xml.write_text(NFSE_XML, encoding="utf-8")
        dados = {"numero_nfse": "1", "codigo_verificacao": CHAVE, "valor": 1.0,
                 "data_emissao": "2026-11-12", "xml_retorno_path": str(xml)}
        msg, html, _ = email_nfse.montar_email_nfse(empresa, {**dados, "chave_acesso": CHAVE})
        _check("link de consulta pública com a chave", email_nfse._CONSULTA_NACIONAL + CHAVE in html)
        _check("não manda pro portal da ISSnet", "VerificaAutenticidade" not in html)
        _check("rótulo 'Chave de acesso' no lugar de 'Código de verificação'",
               "Chave de acesso" in html and "Código de verificação" not in html)
        _check("não promete PDF anexo", "PDF da NFS-e" not in html)
        _check("só o XML oficial anexo, byte a byte", anexos(msg) == [("application/xml", NFSE_XML.encode("utf-8"))])

        _, html_abrasf, _ = email_nfse.montar_email_nfse(empresa, {**dados, "codigo_verificacao": "ABC123"})
        _check("nota ABRASF (sem chave) segue com o texto de hoje",
               "VerificaAutenticidade" in html_abrasf and "Código de verificação" in html_abrasf
               and "PDF da NFS-e" in html_abrasf and email_nfse._CONSULTA_NACIONAL not in html_abrasf)


if __name__ == "__main__":
    teste_ajuste_leiaute()
    teste_ajuste_leiaute_producao()
    teste_dhemi_com_folga()
    teste_transporte()
    teste_nao_json()
    teste_emissao()
    teste_despacho()
    teste_email()
    teste_codigo_servico()
    print()
    if _falhas:
        print(f"{_falhas} verificação(ões) FALHARAM.")
        sys.exit(1)
    print("Todas as verificações passaram.")
