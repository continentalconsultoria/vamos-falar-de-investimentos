#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VFI - Vamos Falar de Investimentos
Busca diaria de dados publicos e gratuitos (sem chave, sem token).

Fontes (verificadas em 11/12/2026, ver
../research_notes/vfi-fontes-dados-oficiais-20261211-1539/report.md
e a pagina fontes.html):
  - BCB SGS: https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados
    Codigos corretos: Selic meta 432, Selic diaria 11, CDI diario 12,
    CDI anualizado 4389, CDI acumulado no mes 4391, Selic acumulada
    no mes 4390, IPCA mensal 433, IPCA 12 meses 13522, IGP-M 189,
    IGP-DI 190 (NAO 226), TR 226, poupanca 195.
  - BCB Olinda (PTAX e Focus): https://olinda.bcb.gov.br/olinda/servico
    PTAX com 5 boletins: CotacaoMoedaDia (Abertura + 3 Intermediarios
    + Fechamento PTAX). Focus mensal: ExpectativaMercadoMensais,
    filtrar baseCalculo eq 0 (senao cada data vem duplicada).
  - IBGE SIDRA tabela 1737: IPCA variacao mensal (v/63) e
    acumulado 12 meses (v/2265).
  - Tesouro Transparente (CKAN): package_show
    id=taxas-dos-titulos-ofertados-pelo-tesouro-direto, recurso CSV
    PrecoTaxaTesouroDireto.csv (taxas e PUs da manha, licenca ODbL).
  - Yahoo Finance chart API: apenas FALLBACK para mercado
    (Ibovespa, dolar, S&P 500, ouro, Brent). Nao e API oficial,
    pode mudar ou bloquear; por isso a fonte fica registrada em
    cada numero e o site continua funcionando com o ultimo valor.

Regras:
  - Se uma fonte falhar, o erro vai para data.json["errors"] e o
    ultimo valor valido e mantido, com a data antiga. NUNCA se
    inventa valor.
  - O script sai com codigo 0 mesmo com fontes falhando, para o
    GitHub Actions nao quebrar o site por causa de uma fonte fora
    do ar. So falha se nao conseguir gravar data/data.json.
  - Licencas: BCB, CVM e Tesouro sao ODbL (atribuicao + share-alike
    para base derivada). Citar sempre produtor + serie + data.

Uso:  python3 scripts/fetch_data.py
Saida: data/data.json e data/tesouro.csv (CSV bruto do Tesouro)
"""

import csv
import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT_JSON = os.path.join(DATA_DIR, "data.json")
OUT_TESOURO_CSV = os.path.join(DATA_DIR, "tesouro.csv")

UA = {"User-Agent": "VFI-portal/1.0 (dados publicos BCB/IBGE/Tesouro; sem fins comerciais)"}
TIMEOUT = 30

# Fuso de Brasilia (UTC-3, sem horario de verao desde 2019)
try:
    from zoneinfo import ZoneInfo
    BRT = ZoneInfo("America/Sao_Paulo")
except Exception:  # pragma: no cover
    BRT = timezone(timedelta(hours=-3))

TODAY = datetime.now(BRT).date()


def br_date(d):
    """date -> 'dd/mm/aaaa'."""
    return d.strftime("%d/%m/%Y")


def parse_br_date(s):
    """'dd/mm/aaaa' -> date."""
    return datetime.strptime(s, "%d/%m/%Y").date()


def to_float(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def load_previous():
    if os.path.exists(OUT_JSON):
        try:
            with open(OUT_JSON, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------- SGS (BCB)
SGS_SERIES = {
    "432":   {"nome": "Selic meta", "produtor": "Banco Central do Brasil (Copom), via SGS",
              "unidade": "% a.a.", "nota": "Meta em vigor ate a proxima reuniao do Copom; a serie e projetada para frente."},
    "11":    {"nome": "Selic diaria", "produtor": "Banco Central do Brasil, via SGS",
              "unidade": "% a.d."},
    "12":    {"nome": "CDI diario", "produtor": "B3, via Banco Central (SGS)",
              "unidade": "% a.d."},
    "4389":  {"nome": "CDI anualizado (252 dias uteis)", "produtor": "B3, via Banco Central (SGS)",
              "unidade": "% a.a."},
    "4391":  {"nome": "CDI acumulado no mes", "produtor": "B3, via Banco Central (SGS)",
              "unidade": "% a.m."},
    "4390":  {"nome": "Selic acumulada no mes", "produtor": "Banco Central do Brasil, via SGS",
              "unidade": "% a.m."},
    "433":   {"nome": "IPCA variacao mensal", "produtor": "IBGE, via Banco Central (SGS)",
              "unidade": "% a.m."},
    "13522": {"nome": "IPCA acumulado em 12 meses", "produtor": "IBGE, via Banco Central (SGS)",
              "unidade": "%"},
    "189":   {"nome": "IGP-M mensal", "produtor": "FGV IBRE, via Banco Central (SGS)",
              "unidade": "% a.m."},
    "190":   {"nome": "IGP-DI mensal", "produtor": "FGV IBRE, via Banco Central (SGS)",
              "unidade": "% a.m.", "nota": "Codigo correto e 190. O 226 e a TR."},
    "226":   {"nome": "TR", "produtor": "Banco Central do Brasil, via SGS",
              "unidade": "% a.m."},
    "195":   {"nome": "Poupanca (rendimento do periodo, regra pos-04/05/2012)",
              "produtor": "Banco Central do Brasil, via SGS", "unidade": "% a.m."},
}


def get_json_with_retry(url, attempts=3):
    """GET JSON com retentativas. O SGS as vezes devolve 304/corpo vazio
    (ver relatorio de fontes); nesse caso tenta de novo."""
    import time
    last_err = None
    for i in range(attempts):
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT)
            if r.status_code == 304 or not r.content.strip():
                raise ValueError(f"resposta vazia (HTTP {r.status_code})")
            r.raise_for_status()
            data = r.json()
            if not data:
                raise ValueError("resposta vazia")
            return data
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(2 * (i + 1))
    raise last_err


def fetch_sgs(errors, previous):
    out = {}
    prev_sgs = (previous.get("sgs") or {})
    for code, meta in SGS_SERIES.items():
        url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados/ultimos/10?formato=json"
        try:
            rows = get_json_with_retry(url)
        except Exception as e:  # noqa: BLE001 - tenta janela de datas
            try:
                ini = (TODAY - timedelta(days=40)).strftime("%d/%m/%Y")
                fim = TODAY.strftime("%d/%m/%Y")
                url = (f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
                       f"?formato=json&dataInicial={ini}&dataFinal={fim}")
                rows = get_json_with_retry(url)
            except Exception as e2:  # noqa: BLE001
                errors.append({"fonte": f"BCB SGS {code} ({meta['nome']})", "erro": str(e2)})
                if code in prev_sgs:
                    kept = dict(prev_sgs[code])
                    kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
                    out[code] = kept
                continue
        try:
            # A ordem do SGS varia (ultimos vem do mais recente para o
            # mais antigo); escolhe pela data, nao pela posicao.
            parsed = []
            for row in rows:
                try:
                    parsed.append((parse_br_date(row["data"]), row))
                except Exception:  # noqa: BLE001
                    continue
            if not parsed:
                raise ValueError("nenhuma linha com data valida")
            past = [(d, row) for d, row in parsed if d <= TODAY]
            note = meta.get("nota", "")
            if past:
                chosen_date, chosen = max(past, key=lambda x: x[0])
            else:
                chosen_date, chosen = min(parsed, key=lambda x: x[0])
                note = (note + " " if note else "") + \
                    "Ultimo registro da serie e de data futura; valor em vigor na data da coleta."
            value = to_float(chosen["valor"])
            if value is None:
                raise ValueError(f"valor invalido: {chosen['valor']!r}")
            out[code] = {
                "nome": meta["nome"], "produtor": meta["produtor"],
                "serie": f"SGS {code}", "unidade": meta["unidade"],
                "valor": value, "dataReferencia": chosen["data"],
                "fonte": "BCB SGS",
                "url": f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?formato=json",
            }
            if note:
                out[code]["nota"] = note.strip()
        except Exception as e:  # noqa: BLE001
            errors.append({"fonte": f"BCB SGS {code} ({meta['nome']})", "erro": str(e)})
            if code in prev_sgs:
                kept = dict(prev_sgs[code])
                kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
                out[code] = kept
    return out


# ------------------------------------------------------- Olinda PTAX / Focus
def fetch_ptax(errors, previous):
    out = {}
    prev = previous.get("ptax") or {}
    # Tenta hoje e volta ate 7 dias (feriado/fim de semana nao tem PTAX).
    for back in range(0, 8):
        d = TODAY - timedelta(days=back)
        us = d.strftime("%m-%d-%Y")
        url = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
               f"CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)"
               f"?@moeda='USD'&@dataCotacao='{us}'&$format=json")
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT)
            r.raise_for_status()
            values = r.json().get("value") or []
            if not values:
                continue
            boletins = [{
                "tipoBoletim": b.get("tipoBoletim"),
                "cotacaoCompra": b.get("cotacaoCompra"),
                "cotacaoVenda": b.get("cotacaoVenda"),
                "dataHoraCotacao": b.get("dataHoraCotacao"),
            } for b in values]
            fechamento = boletins[-1]
            out = {
                "produtor": "Banco Central do Brasil (PTAX, via Olinda)",
                "moeda": "USD", "dataReferencia": br_date(d),
                "boletins": boletins,
                "fechamento": fechamento,
                "fonte": "BCB Olinda - CotacaoMoedaDia (5 boletins)",
                "url": url,
            }
            # Confirmacao do fechamento no endpoint de 1 boletim.
            try:
                r2 = requests.get(
                    "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
                    f"CotacaoDolarDia(dataCotacao=@dataCotacao)?@dataCotacao='{us}'&$format=json",
                    headers=UA, timeout=TIMEOUT)
                v2 = (r2.json().get("value") or [])
                if v2:
                    out["fechamentoConfirmado"] = {
                        "cotacaoCompra": v2[0].get("cotacaoCompra"),
                        "cotacaoVenda": v2[0].get("cotacaoVenda"),
                        "dataHoraCotacao": v2[0].get("dataHoraCotacao"),
                    }
            except Exception:  # noqa: BLE001 - confirmacao e opcional
                pass
            return out
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            continue
    errors.append({"fonte": "BCB Olinda PTAX (CotacaoMoedaDia USD)",
                   "erro": last_err if 'last_err' in dir() else "sem boletim nos ultimos 7 dias"})
    if prev:
        kept = dict(prev)
        kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
        return kept
    return out


def fetch_focus(errors, previous):
    out = {}
    prev = previous.get("focus") or {}
    url = ("https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
           "ExpectativaMercadoMensais?$top=10&$orderby=Data%20desc"
           "&$filter=baseCalculo%20eq%200&$format=json")
    try:
        r = requests.get(url, headers=UA, timeout=TIMEOUT)
        r.raise_for_status()
        values = r.json().get("value") or []
        if not values:
            raise ValueError("resposta vazia")
        out = {
            "produtor": "Banco Central do Brasil (Boletim Focus, via Olinda)",
            "dataPesquisa": values[0].get("Data"),
            "fonte": "BCB Olinda - ExpectativaMercadoMensais (baseCalculo eq 0)",
            "url": url,
            "expectativas": [{
                "indicador": v.get("Indicador"),
                "dataReferencia": v.get("DataReferencia"),
                "media": v.get("Media"), "mediana": v.get("Mediana"),
                "numeroRespondentes": v.get("numeroRespondentes"),
            } for v in values],
        }
    except Exception as e:  # noqa: BLE001
        errors.append({"fonte": "BCB Olinda Focus mensal", "erro": str(e)})
        if prev:
            kept = dict(prev)
            kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
            return kept
    return out


# ------------------------------------------------------------- IBGE SIDRA
def fetch_sidra(errors, previous):
    out = {}
    prev = previous.get("ibge") or {}
    base = "https://apisidra.ibge.gov.br/values/t/1737/n1/all"
    for var, key, nome in [("63", "ipcaMensal", "IPCA - Variacao mensal"),
                           ("2265", "ipca12Meses", "IPCA - Variacao acumulada em 12 meses")]:
        url = f"{base}/v/{var}/p/last%203"
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT)
            r.raise_for_status()
            rows = [x for x in r.json() if x.get("V") not in (None, "Valor")]
            if not rows:
                raise ValueError("resposta vazia")
            last = rows[-1]
            yyyymm = last.get("D3C", "")
            ref = f"{yyyymm[4:6]}/{yyyymm[0:4]}" if len(yyyymm) == 6 else last.get("D3N")
            out[key] = {
                "nome": nome, "produtor": "IBGE (SIDRA, tabela 1737)",
                "serie": f"SIDRA 1737 v/{var}", "unidade": "%",
                "valor": to_float(last.get("V")),
                "dataReferencia": ref, "mes": last.get("D3N"),
                "fonte": "IBGE SIDRA", "url": url,
            }
            if out[key]["valor"] is None:
                raise ValueError(f"valor invalido: {last.get('V')!r}")
        except Exception as e:  # noqa: BLE001
            errors.append({"fonte": f"IBGE SIDRA 1737 v/{var} ({nome})", "erro": str(e)})
            if key in prev:
                kept = dict(prev[key])
                kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
                out[key] = kept
    if out:
        out["produtor"] = "IBGE (SIDRA, tabela 1737)"
        out["fonte"] = "IBGE SIDRA"
    return out


# ------------------------------------------------- Tesouro Transparente
def fetch_tesouro(errors, previous):
    out = {}
    prev = previous.get("tesouro") or {}
    pkg_url = ("https://www.tesourotransparente.gov.br/ckan/api/3/action/"
               "package_show?id=taxas-dos-titulos-ofertados-pelo-tesouro-direto")
    try:
        r = requests.get(pkg_url, headers=UA, timeout=TIMEOUT)
        r.raise_for_status()
        result = r.json()["result"]
        licenca = result.get("license_title", "")
        csv_url = None
        for res in result.get("resources", []):
            name = (res.get("name") or "") + (res.get("url") or "")
            if res.get("format", "").upper() == "CSV" and "precotaxatesouro" in name.lower():
                csv_url = res.get("url")
                break
        if not csv_url:  # fallback: primeiro CSV do pacote
            for res in result.get("resources", []):
                if res.get("format", "").upper() == "CSV":
                    csv_url = res.get("url")
                    break
        if not csv_url:
            raise ValueError("recurso CSV nao encontrado no pacote CKAN")
        r2 = requests.get(csv_url, headers=UA, timeout=60)
        r2.raise_for_status()
        raw = r2.content
        with open(OUT_TESOURO_CSV, "wb") as f:
            f.write(raw)
        text = raw.decode("utf-8-sig", errors="replace")
        first = text.splitlines()[0] if text.splitlines() else ""
        delim = ";" if first.count(";") >= first.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        rows = [row for row in reader if any((v or "").strip() for v in row.values())]
        # O CSV traz o historico inteiro desde 2002 (ordem decrescente
        # por Data Base). Guarda so o pregao mais recente.
        def _base(row):
            try:
                return parse_br_date((row.get("Data Base") or "").strip())
            except Exception:  # noqa: BLE001
                return date(1900, 1, 1)
        max_base = max((_base(r) for r in rows), default=None)
        latest = [r for r in rows if _base(r) == max_base] if max_base else rows
        # Normaliza chaves (o CSV usa cabecalho em portugues).
        titulos = []
        for row in latest:
            clean = {str(k).strip(): (str(v).strip() if v is not None else "")
                     for k, v in row.items() if k}
            titulos.append(clean)
        out = {
            "produtor": "Secretaria do Tesouro Nacional (Tesouro Transparente)",
            "licenca": licenca, "fonte": "Tesouro Transparente (CKAN)",
            "url": csv_url, "arquivoLocal": "data/tesouro.csv",
            "dataBase": br_date(max_base) if max_base else None,
            "totalLinhasArquivo": len(rows),
            "totalTitulosPregao": len(titulos),
            "colunas": list(rows[0].keys()) if rows else [],
            "titulos": titulos,
            "nota": "Taxas e PUs indicativos da manha do pregao mais recente; nao e taxa de fechamento nem intraday.",
        }
    except Exception as e:  # noqa: BLE001
        errors.append({"fonte": "Tesouro Transparente (CKAN)", "erro": str(e)})
        if prev:
            kept = dict(prev)
            kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
            return kept
    return out


# ------------------------------------------------------- Yahoo (fallback)
YAHOO_SYMBOLS = {
    "^BVSP": {"nome": "Ibovespa", "unidade": "pts"},
    "BRL=X": {"nome": "Dolar (USD/BRL)", "unidade": "R$"},
    "^GSPC": {"nome": "S&P 500", "unidade": "pts"},
    "GC=F":  {"nome": "Ouro", "unidade": "US$/oz"},
    "BZ=F":  {"nome": "Petroleo Brent", "unidade": "US$/bbl"},
}


def fetch_market(errors, previous):
    out = {}
    prev = previous.get("mercado") or {}
    for symbol, meta in YAHOO_SYMBOLS.items():
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
               "?range=5d&interval=1d")
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=TIMEOUT)
            r.raise_for_status()
            result = r.json()["chart"]["result"][0]
            m = result["meta"]
            price = m.get("regularMarketPrice")
            prev_close = m.get("chartPreviousClose") or m.get("previousClose")
            if price is None:
                raise ValueError("sem regularMarketPrice")
            ts = m.get("regularMarketTime")
            ref = datetime.fromtimestamp(ts, tz=BRT).date() if ts else TODAY
            change = None
            if prev_close:
                change = round((price - prev_close) / prev_close * 100, 2)
            out[symbol] = {
                "nome": meta["nome"], "unidade": meta["unidade"],
                "valor": price, "variacaoDiaPct": change,
                "fechamentoAnterior": prev_close,
                "dataReferencia": br_date(ref),
                "produtor": "Yahoo Finance (chart API)",
                "fonte": "Yahoo Finance - FALLBACK, sem API oficial; conferir com a B3/COTAHIST",
                "url": url,
            }
        except Exception as e:  # noqa: BLE001
            errors.append({"fonte": f"Yahoo Finance {symbol} ({meta['nome']})", "erro": str(e)})
            if symbol in prev:
                kept = dict(prev[symbol])
                kept["nota"] = "Valor anterior mantido: fonte falhou nesta coleta."
                out[symbol] = kept
    return out


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    previous = load_previous()
    errors = []

    data = {
        "portal": "VFI - Vamos Falar de Investimentos",
        "fetchedAt": datetime.now(BRT).isoformat(),
        "dataReferencia": br_date(TODAY),
        "geradoPor": "scripts/fetch_data.py (GitHub Actions, 1x ao dia)",
        "licencas": "BCB, CVM e Tesouro: ODbL (atribuicao + share-alike para base derivada). "
                    "Yahoo Finance: apenas fallback, sem API oficial.",
        "sgs": fetch_sgs(errors, previous),
        "ptax": fetch_ptax(errors, previous),
        "focus": fetch_focus(errors, previous),
        "ibge": fetch_sidra(errors, previous),
        "tesouro": fetch_tesouro(errors, previous),
        "mercado": fetch_market(errors, previous),
        "errors": errors,
        "naoAtualizadoAutomaticamente": [
            "CVM Dados Abertos: ZIPs grandes (Informe Diario, CDA, DFP/ITR) - baixar em lote, nao por pageview.",
            "B3 COTAHIST: coleta automatizada vedada; download manual na pagina da B3, uso para conferencia.",
            "ANBIMA Feed: pago (OAuth2); ANBIMA Data so consulta manual dos ultimos 5 dias uteis.",
            "Fundamentus/Status Invest/Investidor10: sem API oficial; so conferencia visual.",
            "Fundamentos calculados (P/L, P/VP, DY, ROE) e volatilidade: calculados pelo VFI a partir de CVM + COTAHIST.",
        ],
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"OK: {OUT_JSON}")
    print(f"  SGS: {len(data['sgs'])} series | PTAX: {'ok' if data['ptax'] else 'falhou'} | "
          f"Focus: {'ok' if data['focus'] else 'falhou'} | IBGE: {len([k for k in data['ibge'] if k.startswith('ipca')])} series | "
          f"Tesouro: {data["tesouro"].get("totalTitulosPregao", 0)} titulos do pregao | Mercado: {len(data['mercado'])} ativos")
    if errors:
        print(f"  AVISOS ({len(errors)} fontes com falha, valores anteriores mantidos):")
        for e in errors:
            print(f"   - {e['fonte']}: {e['erro']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
