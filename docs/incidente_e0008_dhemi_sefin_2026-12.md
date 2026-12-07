# Incidente: `E0008` na Sefin Nacional (relógio) + "Gerar NFS-e" da tela Empresas bloqueado — 12/2026

**Status:** `E0008` corrigido e **no ar na MegaTeam** desde 07/12/2026 14:22 BRT, validado em produção (NFS-e nº 8,
DPS 10, às 14:26, com `dhEmi` 60 s atrás). O ajuste do robô de boletos (seção 11) está pronto; deploy depende do OK do Bruno.
**Instância:** MegaTeam (`iugu-webhook-megateam`). MegaSuporte não foi tocada.

## 1. Resumo

Pedido original: "a NFS-e da Fipecqvida não está gerando". Eram duas coisas diferentes:

1. **Fipecqvida — não é defeito de emissão.** O botão "Gerar NFS-e" da tela **Empresas** emite para a
   **última fatura PAGA** da empresa. A última paga era a de novembro, que já tem a NFS-e nº 6. O guardrail
   anti-duplicata bloqueou (correto). A fatura nova de dezembro ainda não estava paga.
2. **`E0008` — defeito real, achado ao ler o log.** Duas emissões de dezembro foram recusadas pela Sefin
   porque o horário de emissão da DPS estava 1 segundo à frente do relógio dela.

Ao provar a correção em homologação apareceram mais duas mudanças do ambiente de testes da Sefin (seção 6).

## 2. Sintoma (erro exato)

- Painel, tela Empresas: `Não foi possível emitir a Nota Fiscal para esta empresa.` No log do serviço:
  `⚠️ GUARDRAIL: NFS-e já existe para fatura 4045F318… Fonte: log_local` (`acao: nfse_duplicada_bloqueada`).
- Sefin: `E0008 — A data de emissão da DPS não pode ser posterior à data do seu processamento.`
- Homologação: `E2400 — Identificador mal formado. O ID da DPS deve conter 42 números.` (no `GET /dps`) e
  `E1235 … invalid child element 'serv' … expected: 'indDest'`.

## 3. Impacto

| DPS | Cliente | Valor | Quando | Situação |
|---|---|---|---|---|
| 8 | Star Corretora de Seguros | R$ 530,00 | 04/12 06:23 BRT (webhook de pagamento) | recusada `E0008`, **sem nota** |
| 9 | ABRIG (Assoc. Bras. de Relações Institucionais e Governamentais) | R$ 580,00 | 05/12 06:00 BRT | recusada `E0008`, **sem nota** |

`E0008` é recusa sem nota: nada foi emitido. Os números 8 e 9 continuam reservados para as mesmas faturas em
`nfse_emitidas/.contador_dps.json` e são reaproveitados na próxima tentativa.
Fipecqvida: nenhuma nota duplicada foi emitida; a de dezembro simplesmente ainda não foi pedida para a fatura certa.

## 4. Diagnóstico

- `journalctl -u iugu-webhook-megateam` mostrou o bloqueio do guardrail para a fatura `4045F318…` (novembro,
  NFS-e nº 6 de 15/11, R$ 3.276,00) logo depois da criação de uma fatura nova (vencimento 26/12, não paga).
- `mobile/src/screens/EmpresasScreen.tsx` (`handleGerarNfse`): busca `status: "paid", limite: 1` e chama
  `/api/nfse/{id}/emitir`. A mensagem de erro da tela é genérica — não mostra o motivo que o backend devolve.
- `nfse_emitidas/dps_8_retorno_*.json` e `dps_9_retorno_*.json`: `dhEmi 06:23:38-03:00` × processamento
  `06:23:37.30`; `dhEmi 06:00:19` × `06:00:18.59`. A VPS está sincronizada por NTP (`systemd-timesyncd`), ou
  seja, o relógio atrasado (~1 s) é o da Sefin.

## 5. Causa-raiz

- **Fipecqvida (uso/UX, nossa):** o botão da tela Empresas não deixa escolher a fatura e não explica a recusa.
- **`E0008` (externa + nossa):** relógio da Sefin alguns segundos atrás; nós mandávamos `dhEmi = agora`, sem folga.

## 6. Correção aplicada (branch `feat/emissao-api-nacional`)

| Commit | O que muda | Afeta produção hoje? |
|---|---|---|
| `e43aa13` | `_ajustar_dps_para_sefin` recua o `dhEmi` em 60 s (sem voltar para o dia anterior, por causa do `dCompet`) | **Sim** — conserta o `E0008` |
| `ddfa72b` | `GET /dps/{id}` passa a mandar só os 42 dígitos, sem o prefixo `DPS` | Não muda nada hoje (produção aceita os dois formatos — conferido por consulta só-leitura em 07/12); evita parar tudo quando a produção adotar a regra da homologação |
| `02bf360` | Leiaute novo (homologação / `NFSE_SEFIN_LEIAUTE_NOVO=true`) ganha `<indDest>0</indDest>` antes de `<serv>` | Não (só no leiaute novo) |

Testes: `tests/test_emissao_nacional.py` (`teste_dhemi_com_folga`, ordem do `GET /dps`, `indDest`).

## 7. Deploy e validação

- Homologação (cópia separada na VPS, `scripts/teste_api_nacional_homolog.py`, caso A), 07/12 14:19 BRT:
  `GET /dps/<42 dígitos>` → 404, `POST /nfse` → **201**, NFS-e de teste nº 7, com `dhEmi` 60 s atrás.
- Produção: `git pull` + restart da MegaTeam em 07/12 14:22 BRT (`0bbe13d`). Às 14:26 o Bruno emitiu pelo painel a nota
  de dezembro da Fipecqvida: DPS 10 → **NFS-e nº 8**, `dhEmi 14:25:24` para envio às 14:26:24 — a produção aceita a folga.

## 8. Pendências

- Depois do deploy: reemitir pelo painel as faturas da Star Corretora (DPS 8) e da ABRIG (DPS 9).
  ABRIG: confirmar com o Bruno se a fatura `46261CE4…` é a de novembro que estava parada (R$ 580) ou a de dezembro.
- Fipecqvida dezembro: **feito** (NFS-e nº 8 em 07/12, fatura `1170E366…`).
- Melhoria não feita: a tela Empresas mostrar o motivo devolvido pelo backend / deixar escolher a fatura
  (exige build e publicação do painel).

## 9. Como diagnosticar de novo

- "Não foi possível emitir a Nota Fiscal para esta empresa" → `journalctl -u iugu-webhook-megateam | grep GUARDRAIL`.
  Se for `nfse_duplicada_bloqueada`, o painel tentou uma fatura que já tem nota.
- Recusa da Sefin → ler `nfse_emitidas/dps_<n>_retorno_*.json` (código + `dataHoraProcessamento`).
- `E2400`/`E1235` só em homologação → a produção restrita mudou de novo; comparar com a seção 8.3 de
  `incidente_l120_simples_nacional_2026-11.md`.

## 10. Prevenção

- A homologação da Sefin anda na frente da produção: rodar o caso A de `teste_api_nacional_homolog.py` de tempos
  em tempos mostra o que a produção vai exigir depois (foi assim com `finNFSe`, e agora com `indDest` e o `GET /dps`).

## 11. Desdobramento: boleto recorrente em duplicidade quando a fatura é antecipada à mão

**Pergunta do Bruno (07/12):** a fatura de dezembro da Fipecqvida foi antecipada à mão (dia 07, a pedido do cliente).
No dia programado (15) o sistema emite de novo?

**Diagnóstico (simulação `run_scheduled_invoices.py --data 2026-12-15 --dry-run`, sem criar nada):**

- **NFS-e:** não duplicava. O guardrail (Regra 2, 1 nota por CNPJ por mês) barra: "Já existe NFS-e para o CNPJ … no mês 2026-12 (nota nº 8)".
- **Boleto:** **duplicava.** `executar_dia` só olhava o dia configurado (`dia_criacao_fatura`); não conferia se o cliente
  já tinha fatura no mês. O cliente receberia um segundo boleto de dezembro (R$ 3.210,48).

**Correção (`src/scheduled_invoices.py`, `_fatura_do_mes`):** antes de criar, o robô consulta a Iugu
(`list_invoices` por `customer_id`, criadas desde o dia 1º). Pula a empresa se houver fatura **do mesmo cliente**,
**criada no mesmo mês**, **com o mesmo valor da cobrança recorrente** e **não cancelada/expirada**. A empresa vai para
`ignoradas` no JSON do lote, com o id da fatura existente.

- Compara o valor de propósito: fatura avulsa de outro serviço no mês não suprime a mensalidade.
- Se a consulta à Iugu falhar, o boleto **não** é criado e a empresa aparece em `falhas` (o cron sai com código 2).
- O `--dry-run` passou a fazer a mesma consulta, então a simulação mostra quem seria pulado.
- Não muda: `scripts/gerar_faturas_retroativas.py` (chama `criar_boleto_para_empresa` direto, de propósito).

**Validação:** `tests/test_boleto_recorrente.py`; simulação numa cópia separada na VPS — 15/12: Fipecqvida PULADA
(fatura `1170E366…`), PROCOR cobrada normalmente; 15/01/2027: as duas cobradas normalmente.

**Limite conhecido:** se a fatura antecipada tiver valor diferente da mensalidade cadastrada (desconto, reajuste), o
robô não a reconhece e cria o boleto do mês. Nesse caso, cancelar um dos dois na Iugu.
