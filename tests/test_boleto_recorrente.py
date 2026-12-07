"""
Teste do robô de boletos recorrentes: no máximo 1 boleto recorrente por cliente por mês.

Caso real (12/2026): o Bruno antecipou a fatura de dezembro da Fipecqvida a pedido do
cliente (dia 07) e o robô criaria OUTRA no dia configurado (15) — só a NFS-e era barrada.

Roda 100% OFFLINE (Iugu mockada). Como rodar, a partir da raiz do projeto:
    python tests/test_boleto_recorrente.py
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("IUGU_API_TOKEN", "token-de-teste")  # Settings exige; nada é chamado

from src import scheduled_invoices as si  # noqa: E402
from src.iugu_client import IuguAPIError  # noqa: E402

_falhas = 0
DIA = date(2026, 12, 15)
CUST = "5D3E4C58E1554D22B37048CE41CB9744"


def _check(nome: str, cond: bool) -> None:
    global _falhas
    if not cond:
        _falhas += 1
    print(f"  [{'OK  ' if cond else 'FALHOU'}] {nome}")


def _empresa() -> SimpleNamespace:
    # ISS retido: cobra o líquido (321048), a nota sai pelo bruto (327600)
    return SimpleNamespace(
        cnpj="04955204000137", razao_social="CLIENTE TESTE", customer_id=CUST, email="",
        valor_fatura_cents=327600, valor_cobranca_cents=321048, dia_criacao_fatura=15,
        descricao_boleto="Mensalidade", descricao_servico="", nf_na_criacao=False, emitir_nf=True,
    )


def _fatura(**kw) -> dict:
    base = {"id": "FATURA_MANUAL", "status": "pending", "total_cents": 321048,
            "customer_id": CUST, "created_at_iso": "2026-12-07T12:17:59-03:00"}
    return {**base, **kw}


class _IuguFake:
    """Substitui IuguClient: registra as consultas e as criações."""

    def __init__(self, faturas=None, erro_na_consulta=False):
        self.faturas = faturas or []
        self.erro_na_consulta = erro_na_consulta
        self.consultas: list[dict] = []
        self.criadas: list[dict] = []

    def __call__(self):  # IuguClient()
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass

    def list_invoices(self, **kw):
        self.consultas.append(kw)
        if self.erro_na_consulta:
            raise IuguAPIError(0, "Falha de conexão com a Iugu")
        return {"totalItems": len(self.faturas), "items": self.faturas}

    def create_invoice(self, **payload):
        self.criadas.append(payload)
        return {"id": "FATURA_NOVA", "secure_url": "https://exemplo/fatura", "bank_slip": {}}


def _rodar(fake: _IuguFake, dry_run: bool = False):
    with patch.object(si, "empresas_elegiveis_hoje", return_value=[_empresa()]), \
            patch.object(si, "IuguClient", fake):
        return si.executar_dia(DIA, dry_run=dry_run)


def main() -> int:
    print("1) sem fatura no mês -> cria o boleto:")
    f = _IuguFake()
    lote = _rodar(f)
    _check("boleto criado", len(f.criadas) == 1 and len(lote.sucessos) == 1 and not lote.ignoradas)
    _check("consultou as faturas DO CLIENTE a partir do dia 1º do mês",
           f.consultas and f.consultas[0].get("customer_id") == CUST
           and f.consultas[0].get("created_at_from") == "2026-12-01")

    print("2) já existe fatura do mês, mesmo valor (antecipada à mão) -> NÃO cria outra:")
    f = _IuguFake([_fatura()])
    lote = _rodar(f)
    _check("nenhum boleto criado", f.criadas == [])
    _check("empresa vai para 'ignoradas' com o id da fatura existente",
           len(lote.ignoradas) == 1 and "FATURA_MANUAL" in lote.ignoradas[0]
           and not lote.sucessos and not lote.falhas)

    print("3) casos em que a fatura existente NÃO impede a mensalidade:")
    for nome, fat in (
        ("fatura cancelada", _fatura(status="canceled")),
        ("fatura expirada", _fatura(status="expired")),
        ("fatura avulsa de outro valor", _fatura(total_cents=50000)),
        ("fatura do mês anterior", _fatura(created_at_iso="2026-11-15T06:00:11-03:00")),
    ):
        f = _IuguFake([fat])
        lote = _rodar(f)
        _check(f"{nome} -> cria o boleto", len(f.criadas) == 1 and len(lote.sucessos) == 1)

    print("4) fatura do mês já PAGA também conta:")
    f = _IuguFake([_fatura(status="paid")])
    _rodar(f)
    _check("nenhum boleto criado", f.criadas == [])

    print("5) Iugu fora do ar na consulta -> NÃO cria às cegas e aparece como falha:")
    f = _IuguFake(erro_na_consulta=True)
    lote = _rodar(f)
    _check("nenhum boleto criado", f.criadas == [])
    _check("registrada em 'falhas' com o motivo",
           len(lote.falhas) == 1 and "conferir" in (lote.falhas[0].erro or ""))

    print("6) dry-run mostra o que o dia real faria, sem criar nada:")
    f = _IuguFake([_fatura()])
    lote = _rodar(f, dry_run=True)
    _check("nada criado e a empresa aparece como 'já tem fatura'",
           f.criadas == [] and len(lote.ignoradas) == 1 and "FATURA_MANUAL" in lote.ignoradas[0])
    f = _IuguFake()
    lote = _rodar(f, dry_run=True)
    _check("sem fatura no mês: nada criado, marcada como dry-run",
           f.criadas == [] and len(lote.ignoradas) == 1 and "dry-run" in lote.ignoradas[0])

    print(f"\n{'TUDO OK' if not _falhas else f'{_falhas} FALHA(S)'}")
    return 1 if _falhas else 0


if __name__ == "__main__":
    sys.exit(main())
