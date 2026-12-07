# Base de conhecimento — problemas identificados e como foram resolvidos

> **Regra do projeto:** todo problema investigado/resolvido vira um documento em
> `docs/incidente_<tema>_<AAAA-MM>.md` (modelo: `incidente_tls_issnet_2026-07.md`: resumo,
> sintoma com erro exato, impacto, diagnóstico com evidências, causa-raiz, correção, validação,
> pendências, prevenção) **e** ganha uma linha na tabela abaixo. Registre também o que **não**
> foi provado (hipóteses) e o que ficou pendente.

## Como usar

Procure o **sintoma** (mensagem de erro) na tabela. Se achar, abra o documento: ele traz o
diagnóstico passo a passo e a receita de correção.

## Índice por sintoma

| Data | Sintoma / erro exato | Causa-raiz (resumo) | Resolução | Documento |
|---|---|---|---|---|
| 2026-12-07 | Fatura do mês antecipada à mão → o robô criaria um **segundo boleto** no dia programado (a NFS-e não duplica: guardrail 1 nota/CNPJ/mês) | `executar_dia` só olhava o dia configurado, sem conferir faturas do mês | `_fatura_do_mes`: pula se já existe fatura do mesmo cliente, mesmo mês e mesmo valor (não cancelada); aparece em `ignoradas` no lote | [incidente_e0008_dhemi_sefin_2026-12.md](incidente_e0008_dhemi_sefin_2026-12.md) (seção 11) |
| 2026-12-04/05 | `E0008 A data de emissão da DPS não pode ser posterior à data do seu processamento` (Sefin Nacional) | Relógio da Sefin ~1 s atrás do nosso (VPS com NTP ok); `dhEmi` ia sem folga | `dhEmi` recua 60 s em `_ajustar_dps_para_sefin`; reemitir pelo painel (número de DPS fica reservado) | [incidente_e0008_dhemi_sefin_2026-12.md](incidente_e0008_dhemi_sefin_2026-12.md) |
| 2026-12-07 | Painel, tela Empresas: `Não foi possível emitir a Nota Fiscal para esta empresa` (Fipecqvida) | O botão usa a **última fatura paga**; ela já tinha nota e o guardrail bloqueou (`nfse_duplicada_bloqueada`) | Emitir pela tela **Faturas** → "Gerar NFS-e (manual)" na fatura certa, ou aguardar o pagamento | [incidente_e0008_dhemi_sefin_2026-12.md](incidente_e0008_dhemi_sefin_2026-12.md) |
| 2026-11-05 → | `L120 Não é permitido emitir NFSe através deste serviço na data de competência informada… Simples Nacional… ≥ 01/11/2026` (+ `L039`) — **todas** as emissões | ISSnet/DF não aceita mais RPS ABRASF de optante Simples com competência ≥ 01/11/2026; exige Emissor Nacional / API do Ambiente Nacional | ✅ **Resolvido 12/11/2026** — emissão pela **API da Sefin Nacional** (ADR-0008), `NFSE_PADRAO=nacional` na MegaTeam; 4 notas reais em 12/11 (NFS-e nº 1 a 4). Das faturas paradas falta só a da ABRIG. Se a Sefin recusar com `E1235` (esquema): produção e homologação usam XSDs diferentes — seção 8.3 do doc, `NFSE_SEFIN_LEIAUTE_NOVO` | [incidente_l120_simples_nacional_2026-11.md](incidente_l120_simples_nacional_2026-11.md) |
| 2026-10-14 a 17 | `E232 Ocorreu um erro no processamento do arquivo`; `ReadTimeout`; contador de RPS disparando (99→189) | **ISSnet instável** (externo) + RPS consumido a cada reentrega do webhook + SOAP bloqueando o event loop | Reserva de RPS por fatura, SOAP em `to_thread`; ISSnet normalizou sozinha | [incidente_e232_issnet_rps_fuso_2026-10.md](incidente_e232_issnet_rps_fuso_2026-10.md) |
| 2026-10-14/15 | `E016 A data da emissão do RPS não poderá ser superior a data de hoje` (+ `L016`) à noite | VPS em UTC: entre 21h–24h (Brasília) `date.today()` já era "amanhã" | `src/tempo.py` (`hoje_br()`), incl. `nfse_guard.py:272`; fuso da VPS **não** alterado | mesmo documento acima |
| 2026-07-17 | Painel mostrava os mesmos dados nas duas empresas (MegaSuporte × MegaTeam) | `ProxyPass` do Apache apontando `/api /auth /webhook /health` para a porta 8001 | Corrigir vhost; diagnosticar **pelo domínio público autenticado**, conferir todas as linhas `ProxyPass` | [incidente_multiempresa_apache_2026-07.md](incidente_multiempresa_apache_2026-07.md) |
| 2026-06-30 a 07-14 | `[SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate in certificate chain` em **todas** as emissões | ISSnet renovou o cert TLS (cadeia GoDaddy sem âncora no `certifi`/SO) | `NFSE_CA_BUNDLE_PATH` + bundle `certifi + cadeia GoDaddy` (**nunca** `verify=False`) | [incidente_tls_issnet_2026-07.md](incidente_tls_issnet_2026-07.md) |
| 2026-06-18 | `GET /v1/customers` (Iugu) retorna só 1 cliente | Bug da listagem da Iugu | Enumerar por busca + registro local + resolução por ID | [iugu_listagem_customers_contorno.md](iugu_listagem_customers_contorno.md) |
| 2026-06 | `E160` na emissão (schema v1.01 DPS) | `opConsumServ`, `totTrib`, `nDPS` com zeros, `verAplic` longo | Ver tabela "Histórico de bugs do schema v1.01" no `CLAUDE.md` | `CLAUDE.md` + `HANDOFF_OPUS46.md` |

## Códigos de retorno da ISSnet já vistos (ABRASF 2.04)

| Código | Mensagem | O que fazer |
|---|---|---|
| `L120` | Competência ≥ 01/11/2026 não permitida no serviço ABRASF p/ Simples Nacional | Não reemitir (não adianta). Ver `incidente_l120_simples_nacional_2026-11.md`. |
| `L039` | Prestador sem autorização p/ essa natureza de operação | Costuma vir junto do L120; tratar o L120. |
| `E1235` (Sefin Nacional) | Falha no esquema XML da DPS. Nada foi emitido. | Ler `nfse_emitidas/dps_<n>_retorno_*.json`: a mensagem diz o campo. Se for `finNFSe`/`cNBS`: leiaute de produção × homologação — seção 8.3 de `incidente_l120_simples_nacional_2026-11.md`. |
| `E0008` (Sefin Nacional) | Data de emissão da DPS posterior ao processamento. Nada foi emitido. | Relógio: conferir `dhEmi` × `dataHoraProcessamento` no `dps_<n>_retorno_*.json`. Corrigido com folga de 60 s — `incidente_e0008_dhemi_sefin_2026-12.md`. |
| `E2400` (Sefin Nacional) | ID da DPS mal formado no `GET /dps` | A consulta leva só os 42 dígitos, sem o prefixo `DPS` (homologação exige desde 12/2026) — `incidente_e0008_dhemi_sefin_2026-12.md`. |
| `E232` | Erro no processamento do arquivo | Se o XML é igual ao de uma nota aceita → externo; aguardar/abrir chamado. Não reemitir em loop. |
| `E016` | Data de emissão do RPS maior que hoje | Fuso (ver `src/tempo.py`). |
| `E010` | RPS já informado | A ISSnet já aceitou esse RPS → **conferir a nota no portal** e usar "Marcar como emitida"; não reemitir. |
| `E090` | Número do RPS inválido | Visto no RPS 51, quando a faixa autorizada era 1–50 → provável RPS fora da faixa (solicitar mais faixa no ISSnet). |
| `E160` | Erro de schema | Comparar com o XSD (`scripts/validar_dps_xsd.py`). |

## Modelo para um novo incidente

```markdown
# Incidente — <título curto> (<AAAA-MM-DD>)
- **Status / Severidade / Componente / Commits**
## 1. Resumo   ## 2. Sintoma (erro exato)   ## 3. Impacto
## 4. Diagnóstico (passo a passo, com evidências)   ## 5. Causa-raiz (separar externa × nossa; marcar hipóteses)
## 6. Correção aplicada   ## 7. Deploy e validação   ## 8. Pendências   ## 9. Como diagnosticar de novo   ## 10. Prevenção
```
