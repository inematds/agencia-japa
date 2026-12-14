#!/usr/bin/env python3
"""freio.py — as contas que o Claude NÃO deve fazer de cabeça quando cuida dos seus anúncios no Meta.

Só biblioteca padrão. Nada aqui fala com o Meta: lê números (que você ou o Claude exportam) e
devolve uma decisão com motivo. Quem age é você (ou o Claude, com o seu sim, e sempre em pausa).

Comandos
  corte      calcula o seu número de corte (custo máximo por cliente) e grava meu-numero.json
  juiz       lê o relatório de anúncios (CSV) e diz, por anúncio: PAUSAR, FADIGA, VIGIAR, VENCEDOR, CANDIDATO, MANTER ou CEDO
  funil      mostra em que passo (clique, visita, pagamento, compra…) se perde mais gente e onde mexer
  caixa      cruza o que o Meta diz que vendeu com o que entrou no seu caixa (CSV) por campanha
  diario     anota uma mudança no diário (o que, por quê, quando olhar de novo: +72 h)
  relatorio  junta juiz + caixa num relatório diário em Markdown, sempre no mesmo formato

Uso rápido
  python3 ferramentas/freio.py corte --ticket 180 --custo-servir 81 --fatia 40 --vendas-dia 5
  python3 ferramentas/freio.py juiz exemplos/anuncios.csv --hoje 2026-12-02
  python3 ferramentas/freio.py funil clique=10600 visita=3500 pagamento=500 compra=120
  python3 ferramentas/freio.py caixa exemplos/caixa.csv exemplos/anuncios.csv
  python3 ferramentas/freio.py relatorio exemplos/anuncios.csv exemplos/caixa.csv --hoje 2026-12-02
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import unicodedata

VERSAO = "1.0.0"
NUMERO_PADRAO = "meu-numero.json"

# Regras padrão (ajuste em meu-numero.json). Fonte: o protocolo de otimização que o kit segue —
# ver README "As regras do juiz". Valores são multiplicadores do custo-alvo, não números mágicos.
REGRAS_PADRAO = {
    "horas_sem_tocar": 72,               # 72 h sagradas: nem pausa, nem sobe, nem edita (CEDO)
    "pausar_gasto_sem_resultado": 2.0,   # gastou 2x o alvo sem nenhuma conversão → PAUSAR, sem exceção
    "pausar_custo_acima": 2.5,           # converte, mas caro: custo acima de 2,5x o alvo...
    "pausar_custo_min_resultados": 4,    # ...com dados suficientes (2 ou 3 conversões ainda é ruído) → PAUSAR
    "vigiar_custo_acima": 2.0,           # custo acima de 2x o alvo, sem chegar a pausar → VIGIAR
    "vencedor_min_resultados": 5,        # VENCEDOR = pelo menos 5 conversões
    "vencedor_custo_ate": 1.0,           #   + custo igual ou melhor que o alvo
    "vencedor_ctr_min": 1.0,             #   + mais de 1% de cliques sobre impressões (CTR)
    "fadiga_frequencia": 3.0,            # frequência acima de 3 em 7 dias → FADIGA (variações do mesmo ângulo)
    "subida_max_orcamento_pct": 20,      # escala: no máximo +20% de orçamento...
    "subida_intervalo_dias": 3,          # ...a cada 3 dias
    "escala_min_conversoes_conjunto": 15,  # o conjunto passa para a campanha de escala com 15-20 conversões
}


# ---------------------------------------------------------------- utilidades

def _sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def numero(txt) -> float:
    """Aceita 1.234,56 · 1,234.56 · 1234.56 · 10.600 (milhar) · R$ 300 · 12% · vazio (=0)."""
    if txt is None:
        return 0.0
    if isinstance(txt, (int, float)):
        return float(txt)
    s = str(txt).strip()
    for lixo in ("R$", "US$", "€", "$", "%", "BRL", "EUR", "USD", " ", " "):
        s = s.replace(lixo, "")
    if not s or s in ("-", "—"):
        return 0.0
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):   # 1.000 / 10.600 = milhar (PT/ES); 1.50 continua decimal
        s = s.replace(".", "")
    return float(s)


def data(txt) -> dt.date | None:
    s = (txt or "").strip()[:10]
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


# Cabeçalhos do Gerenciador de Anúncios em PT, ES e EN (e os nomes curtos do exemplo).
ALIAS = {
    "anuncio": ["anuncio", "nome do anuncio", "nombre del anuncio", "ad name", "ad"],
    "campanha": ["campanha", "nome da campanha", "nombre de la campana", "campaign name", "campaign", "campana"],
    "conjunto": ["conjunto", "nome do conjunto de anuncios", "nombre del conjunto de anuncios", "ad set name", "ad set"],
    "inicio": ["inicio", "data de inicio", "fecha de inicio", "start", "starts", "reporting starts", "inicio dos relatorios"],
    "gasto": ["gasto", "valor usado", "valor usado (brl)", "importe gastado", "importe gastado (eur)",
              "amount spent", "amount spent (usd)", "amount spent (brl)", "spend"],
    "resultados": ["resultados", "results", "conversoes", "compras", "purchases", "leads", "clientes potenciales"],
    "frequencia": ["frequencia", "frecuencia", "frequency"],
    "impressoes": ["impressoes", "impresiones", "impressions"],
    "cliques": ["cliques", "cliques no link", "clics en el enlace", "clics", "link clicks", "clicks"],
    "ctr": ["ctr", "ctr (taxa de cliques no link)", "ctr (porcentaje de clics en el enlace)", "ctr (link click-through rate)",
            "ctr (todos)", "ctr (all)"],
}


def _mapa_colunas(cabecalho: list[str]) -> dict[str, str]:
    norm = {_sem_acento(c): c for c in cabecalho}
    mapa = {}
    for campo, nomes in ALIAS.items():
        for n in nomes:
            if n in norm:
                mapa[campo] = norm[n]
                break
        else:  # começa com (ex.: "Valor usado (BRL)")
            for k, orig in norm.items():
                if any(k.startswith(n) for n in nomes):
                    mapa[campo] = orig
                    break
    return mapa


def ler_anuncios(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        amostra = f.read(4096)
        f.seek(0)
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
        r = csv.DictReader(f, delimiter=sep)
        mapa = _mapa_colunas(r.fieldnames or [])
        falta = [c for c in ("anuncio", "gasto", "resultados") if c not in mapa]
        if falta:
            raise SystemExit(f"erro: o CSV {caminho} não tem a(s) coluna(s) {', '.join(falta)} "
                             f"(achei: {', '.join(r.fieldnames or [])})")
        linhas = []
        for row in r:
            if not (row.get(mapa["anuncio"]) or "").strip():
                continue
            ctr = None
            if "ctr" in mapa and (row.get(mapa["ctr"]) or "").strip():
                ctr = numero(row.get(mapa["ctr"]))
            elif "cliques" in mapa and "impressoes" in mapa:
                imp = numero(row.get(mapa["impressoes"]))
                ctr = 100 * numero(row.get(mapa["cliques"])) / imp if imp else None
            linhas.append({
                "ctr": ctr,
                "anuncio": row[mapa["anuncio"]].strip(),
                "campanha": (row.get(mapa.get("campanha", ""), "") or "").strip(),
                "conjunto": (row.get(mapa.get("conjunto", ""), "") or "").strip(),
                "inicio": data(row.get(mapa.get("inicio", ""), "")),
                "gasto": numero(row.get(mapa["gasto"])),
                "resultados": numero(row.get(mapa["resultados"])),
                "frequencia": numero(row.get(mapa.get("frequencia", ""), 0)),
            })
        return linhas


def carregar_numero(caminho: str | None) -> dict:
    c = caminho or NUMERO_PADRAO
    if not os.path.exists(c):
        raise SystemExit(f"erro: não achei {c}. Rode antes: freio.py corte --ticket … --margem … --fatia …")
    with open(c, encoding="utf-8") as f:
        n = json.load(f)
    regras = dict(REGRAS_PADRAO)
    regras.update(n.get("regras", {}))
    n["regras"] = regras
    return n


# ---------------------------------------------------------------- corte

def calcular_corte(ticket: float, fatia_pct: float = 50, margem_pct: float | None = None,
                   vida: float | None = None, custo_servir: float | None = None,
                   fechamento_pct: float | None = None, evento: str = "compra",
                   vendas_dia: float | None = None) -> dict:
    """Teto = valor de vida do cliente − custo de servir esse cliente (ou ticket × margem, se não souber).
    Alvo = a fatia desse teto que você DECIDE pagar (pagar o teto é trabalhar de graça para o Meta)."""
    if ticket <= 0:
        raise ValueError("ticket precisa ser maior que zero")
    vida = vida if vida else ticket
    if vida < ticket:
        raise ValueError("valor de vida não pode ser menor que o ticket")
    if not 0 < fatia_pct <= 100:
        raise ValueError("fatia precisa estar entre 0 e 100")
    if custo_servir is not None:
        if custo_servir < 0:
            raise ValueError("custo de servir não pode ser negativo")
        teto = vida - custo_servir
        base = "valor de vida − custo de servir"
    elif margem_pct is not None:
        if not 0 < margem_pct <= 100:
            raise ValueError("margem precisa estar entre 0 e 100")
        teto = vida * margem_pct / 100
        base = "valor de vida × margem"
    else:
        raise ValueError("informe --custo-servir ou --margem")
    if teto <= 0:
        raise ValueError("o custo de servir come todo o valor: não há o que investir em anúncio")
    objetivo = teto * fatia_pct / 100
    alvo = objetivo
    evento_final = evento
    if fechamento_pct:
        if not 0 < fechamento_pct <= 100:
            raise ValueError("fechamento precisa estar entre 0 e 100")
        # o anúncio mede o passo anterior (lead/agenda): o alvo por lead já desconta quem não vira cliente
        alvo = objetivo * fechamento_pct / 100
        evento_final = "lead" if evento == "compra" else evento
    r = dict(REGRAS_PADRAO)
    return {
        "versao": VERSAO,
        "ticket": round(ticket, 2),
        "valor_de_vida": round(vida, 2),
        "base_do_teto": base,
        "custo_max_cliente": round(teto, 2),
        "fatia_pct": fatia_pct,
        "custo_objetivo_cliente": round(objetivo, 2),
        "evento": evento_final,
        "fechamento_pct": fechamento_pct,
        "alvo_por_resultado": round(alvo, 2),
        "pausar_se_gastar_sem_resultado": round(alvo * r["pausar_gasto_sem_resultado"], 2),
        "pausar_se_custo_passar_de": round(alvo * r["pausar_custo_acima"], 2),
        "orcamento_minimo_dia": round(alvo * vendas_dia, 2) if vendas_dia else None,
        "vendas_dia": vendas_dia,
        "regras": r,
    }


def cmd_corte(a) -> int:
    n = calcular_corte(a.ticket, a.fatia, a.margem, a.vida, a.custo_servir, a.fechamento, a.evento, a.vendas_dia)
    with open(a.saida, "w", encoding="utf-8") as f:
        json.dump(n, f, ensure_ascii=False, indent=2)
    ev, r = n["evento"], n["regras"]
    print("| Valor de vida | Teto (custo máximo por cliente) | Custo objetivo por cliente | Alvo por " + ev + " |")
    print("|---:|---:|---:|---:|")
    print(f"| {n['valor_de_vida']:.2f} | {n['custo_max_cliente']:.2f} | {n['custo_objetivo_cliente']:.2f} "
          f"({n['fatia_pct']:g}% do teto) | {n['alvo_por_resultado']:.2f} |")
    print(f"\nTeto = {n['base_do_teto']}. Pagar o teto é trabalhar de graça para o Meta; o alvo é o que você decide pagar.")
    if n["fechamento_pct"]:
        print(f"De cada 100 {ev}s, {n['fechamento_pct']:g} viram cliente: por isso o alvo por {ev} é menor.")
    print("Regras (escreva junto do número):")
    print(f"  1. 72 h sagradas: nas primeiras {r['horas_sem_tocar']} h não pausa, não sobe, não edita.")
    print(f"  2. Pausar: gastou {n['pausar_se_gastar_sem_resultado']:.2f} sem nenhuma conversão; ou custo acima de "
          f"{n['pausar_se_custo_passar_de']:.2f} com {r['pausar_custo_min_resultados']}+ conversões (com 2 ou 3 ainda é ruído).")
    print(f"  3. Vencedor: {r['vencedor_min_resultados']}+ conversões, custo até {n['alvo_por_resultado']:.2f} e CTR acima de "
          f"{r['vencedor_ctr_min']:g}%. Antes disso é candidato, e candidato não ganha mais verba.")
    if n["orcamento_minimo_dia"]:
        print(f"Orçamento mínimo por dia para o Meta aprender: {n['orcamento_minimo_dia']:.2f} "
              f"({n['alvo_por_resultado']:.2f} × {n['vendas_dia']:g} por dia).")
    print(f"gravado: {a.saida}")
    return 0


# ---------------------------------------------------------------- juiz

def julgar(anuncio: dict, n: dict, hoje: dt.date) -> tuple[str, str]:
    r = n["regras"]
    alvo = n["alvo_por_resultado"]
    g, res, freq = anuncio["gasto"], anuncio["resultados"], anuncio["frequencia"]
    ctr = anuncio.get("ctr")
    cpr = g / res if res else None
    ini = anuncio.get("inicio")
    if ini is not None:
        horas = (hoje - ini).days * 24
        if horas < r["horas_sem_tocar"]:
            return "CEDO", f"rodando há {horas} h (< {r['horas_sem_tocar']} h): não mexe, está aprendendo"
    if res == 0:
        teto = alvo * r["pausar_gasto_sem_resultado"]
        if g >= teto:
            return "PAUSAR", f"gastou {g:.2f} sem nenhuma conversão (limite {teto:.2f})"
        return "MANTER", f"gastou {g:.2f} sem conversão, ainda abaixo do limite {teto:.2f}"
    caro = alvo * r["pausar_custo_acima"]
    if res >= r["pausar_custo_min_resultados"] and cpr > caro:
        return "PAUSAR", f"converte, mas caro: {cpr:.2f} por conversão, acima de {caro:.2f}"
    if freq and freq > r["fadiga_frequencia"]:
        return "FADIGA", (f"frequência {freq:.1f} > {r['fadiga_frequencia']:g} (7 dias): o público já viu demais; "
                          "faça variações do mesmo ângulo (outro gancho, outro enquadramento), não suba verba")
    if cpr <= alvo * r["vencedor_custo_ate"]:
        if res < r["vencedor_min_resultados"]:
            return "CANDIDATO", (f"bom custo ({cpr:.2f}), mas só {res:g} conversão(ões) de "
                                 f"{r['vencedor_min_resultados']}: candidato não ganha mais verba")
        if ctr is None:
            return "CANDIDATO", f"{res:g} conversões a {cpr:.2f}, mas falta o CTR no relatório para confirmar"
        if ctr <= r["vencedor_ctr_min"]:
            return "CANDIDATO", f"{res:g} conversões a {cpr:.2f}, mas CTR {ctr:.2f}% (precisa passar de {r['vencedor_ctr_min']:g}%)"
        return "VENCEDOR", (f"{res:g} conversões a {cpr:.2f} (alvo {alvo:.2f}), CTR {ctr:.2f}%: vencedor provisório; "
                            f"faça 3-4 variações e, quando o conjunto somar {r['escala_min_conversoes_conjunto']}+ "
                            f"conversões, leve para a campanha de escala (+{r['subida_max_orcamento_pct']}% a cada "
                            f"{r['subida_intervalo_dias']} dias)")
    if cpr > alvo * r["vigiar_custo_acima"]:
        return "VIGIAR", (f"{cpr:.2f} por conversão, mais de {r['vigiar_custo_acima']:g}x o alvo, mas ainda sem dados "
                          f"para pausar ({res:g} de {r['pausar_custo_min_resultados']} conversões): fica em vigilância")
    return "MANTER", f"{res:g} conversão(ões) a {cpr:.2f} (alvo {alvo:.2f}): espere mais dados"


ORDEM = {"PAUSAR": 0, "FADIGA": 1, "VIGIAR": 2, "VENCEDOR": 3, "CANDIDATO": 4, "MANTER": 5, "CEDO": 6}


def rodar_juiz(anuncios: list[dict], n: dict, hoje: dt.date) -> list[dict]:
    saida = []
    for a in anuncios:
        v, m = julgar(a, n, hoje)
        saida.append({**a, "veredito": v, "motivo": m})
    saida.sort(key=lambda x: (ORDEM[x["veredito"]], -x["gasto"]))
    return saida


def tabela_juiz(vereditos: list[dict]) -> str:
    linhas = ["| Veredito | Anúncio | Campanha | Gasto | Result. | Motivo |", "|---|---|---|---:|---:|---|"]
    for v in vereditos:
        linhas.append(f"| **{v['veredito']}** | {v['anuncio']} | {v['campanha']} | {v['gasto']:.2f} | "
                      f"{v['resultados']:g} | {v['motivo']} |")
    return "\n".join(linhas)


def _hoje(a) -> dt.date:
    return data(a.hoje) if getattr(a, "hoje", None) else dt.date.today()


def cmd_juiz(a) -> int:
    n = carregar_numero(a.numero)
    vs = rodar_juiz(ler_anuncios(a.csv), n, _hoje(a))
    if a.json:
        print(json.dumps([{**v, "inicio": str(v["inicio"] or "")} for v in vs], ensure_ascii=False, indent=2))
    else:
        print(tabela_juiz(vs))
        cont = {k: sum(1 for v in vs if v["veredito"] == k) for k in ORDEM}
        print("\n" + " · ".join(f"{k}: {c}" for k, c in cont.items() if c))
        print("O juiz só sugere. Nada foi mudado no Meta.")
    return 0


# ---------------------------------------------------------------- caixa

def ler_caixa(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        amostra = f.read(4096)
        f.seek(0)
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
        r = csv.DictReader(f, delimiter=sep)
        cab = {_sem_acento(c): c for c in (r.fieldnames or [])}
        col_valor = next((cab[k] for k in ("valor", "importe", "amount", "total") if k in cab), None)
        col_orig = next((cab[k] for k in ("utm_campaign", "campanha", "origem", "campana", "campaign") if k in cab), None)
        if not col_valor or not col_orig:
            raise SystemExit(f"erro: {caminho} precisa das colunas valor e utm_campaign (ou campanha/origem)")
        col_data = next((cab[k] for k in ("data", "fecha", "date") if k in cab), None)
        vendas = []
        for row in r:
            v = numero(row.get(col_valor))
            if v <= 0:
                continue
            vendas.append({"valor": v, "campanha": (row.get(col_orig) or "").strip(),
                           "data": data(row.get(col_data)) if col_data else None})
        return vendas


def cruzar(vendas: list[dict], anuncios: list[dict]) -> list[dict]:
    camp: dict[str, dict] = {}
    for a in anuncios:
        c = camp.setdefault(a["campanha"] or "(sem campanha)", {"gasto": 0.0, "meta": 0.0, "vendas": 0, "receita": 0.0})
        c["gasto"] += a["gasto"]
        c["meta"] += a["resultados"]
    chave = {_sem_acento(k): k for k in camp}
    sem_origem = {"vendas": 0, "receita": 0.0}
    for v in vendas:
        k = chave.get(_sem_acento(v["campanha"]))
        if k is None:
            sem_origem["vendas"] += 1
            sem_origem["receita"] += v["valor"]
            continue
        camp[k]["vendas"] += 1
        camp[k]["receita"] += v["valor"]
    out = []
    for nome, c in camp.items():
        out.append({
            "campanha": nome,
            "gasto": round(c["gasto"], 2),
            "meta_diz": c["meta"],
            "caixa_diz": c["vendas"],
            "receita": round(c["receita"], 2),
            "custo_real_cliente": round(c["gasto"] / c["vendas"], 2) if c["vendas"] else None,
            "retorno_real": round(c["receita"] / c["gasto"], 2) if c["gasto"] else None,
            "cobertura_pct": round(100 * c["meta"] / c["vendas"]) if c["vendas"] else None,
        })
    out.sort(key=lambda x: -x["gasto"])
    if sem_origem["vendas"]:
        out.append({"campanha": "(vendas sem campanha conhecida)", "gasto": 0.0, "meta_diz": 0,
                    "caixa_diz": sem_origem["vendas"], "receita": round(sem_origem["receita"], 2),
                    "custo_real_cliente": None, "retorno_real": None, "cobertura_pct": None})
    return out


def tabela_caixa(linhas: list[dict]) -> str:
    def f(x, suf=""):
        return "—" if x is None else (f"{x:.2f}{suf}" if isinstance(x, float) else f"{x}{suf}")
    t = ["| Campanha | Gasto | Meta diz | Caixa diz | Receita | Custo real/cliente | Retorno | Cobertura |",
         "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for l in linhas:
        t.append(f"| {l['campanha']} | {l['gasto']:.2f} | {l['meta_diz']:g} | {l['caixa_diz']} | {l['receita']:.2f} | "
                 f"{f(l['custo_real_cliente'])} | {f(l['retorno_real'], 'x')} | {f(l['cobertura_pct'], '%')} |")
    return "\n".join(t)


NOTA_CAIXA = ("Fonte de verdade = o seu caixa. Cobertura = quanto das vendas reais o Meta enxergou; "
              "use como piso, não como teto: Meta mostrar menos não quer dizer que vendeu menos. "
              "Acima de 100% = o Meta contou venda que o caixa não viu (atribuição dupla ou janela longa).")


def cmd_caixa(a) -> int:
    linhas = cruzar(ler_caixa(a.caixa), ler_anuncios(a.anuncios))
    print(tabela_caixa(linhas))
    print("\n" + NOTA_CAIXA)
    return 0


# ---------------------------------------------------------------- diário

def cmd_diario(a) -> int:
    agora = dt.datetime.now().replace(second=0, microsecond=0)
    volta = agora + dt.timedelta(hours=72)
    novo = not os.path.exists(a.arquivo)
    with open(a.arquivo, "a", encoding="utf-8") as f:
        if novo:
            f.write("# Diário de mudanças\n\n| Quando | O que mudou | Por quê | Olhar de novo |\n|---|---|---|---|\n")
        f.write(f"| {agora:%Y-%m-%d %H:%M} | {a.oque} | {a.porque} | {volta:%Y-%m-%d %H:%M} |\n")
    print(f"anotado em {a.arquivo}; olhar de novo depois de {volta:%Y-%m-%d %H:%M} (72 h)")
    return 0


# ---------------------------------------------------------------- funil

# Onde mexer quando a maior perda está entre um passo e o seguinte (pelo nome do passo de chegada).
ONDE_MEXER = [
    (("clique", "click", "clic"), "no anúncio: pouca gente clica — teste outro ângulo (CTR abaixo de 1% costuma ser ângulo, não verba)"),
    (("visita", "pagina", "landing", "carregou"), "na página: o clique não vira visita — confira primeiro a velocidade de abrir no celular"),
    (("carrinho", "inicio", "checkout", "pagamento", "formulario", "cadastro", "lead"),
     "na oferta ou na página: a pessoa chega e não começa — promessa, preço, prova ou formulário"),
    (("compra", "venda", "pago", "matricula"), "no pagamento ou no fechamento: começa e não termina — frete, parcelas, meio de pagamento, quem fecha"),
    (("chamada", "ligacao", "atendida", "agenda", "cita", "consulta", "resposta"),
     "no atendimento: o contato chega e ninguém fala com ele a tempo — responda em minutos, não em horas"),
]


def _onde_mexer(passo: str) -> str:
    chave = _sem_acento(passo)
    return next((txt for nomes, txt in ONDE_MEXER if any(k in chave for k in nomes)),
                "nesse passo: descubra o que trava a pessoa entre um e outro")


def diagnostico_funil(passos: list[tuple[str, float]]) -> dict:
    """Dois olhares: onde se perde MAIS GENTE (número absoluto) e onde a passagem é MAIS ESTREITA (taxa)."""
    if len(passos) < 2:
        raise ValueError("informe pelo menos 2 passos (ex.: clique=1000 compra=20)")
    for nome, n in passos:
        if n < 0:
            raise ValueError(f"passo {nome} negativo")
    for (n1, a), (n2, b) in zip(passos, passos[1:]):
        if b > a:
            raise ValueError(f"{n2} ({b:g}) maior que {n1} ({a:g}): confira a ordem e o período dos números")
    linhas = []
    for (n1, a), (n2, b) in zip(passos, passos[1:]):
        linhas.append({"de": n1, "para": n2, "entram": a, "passam": b,
                       "taxa_pct": round(100 * b / a, 1) if a else 0.0, "perdidos": a - b})
    mais_gente = max(linhas, key=lambda l: l["perdidos"])
    mais_estreito = min(linhas, key=lambda l: l["taxa_pct"])
    total = round(100 * passos[-1][1] / passos[0][1], 2) if passos[0][1] else 0.0
    return {"passos": linhas, "mais_gente": mais_gente, "mais_estreito": mais_estreito,
            "onde_mexer_gente": _onde_mexer(mais_gente["para"]),
            "onde_mexer_estreito": _onde_mexer(mais_estreito["para"]),
            "do_primeiro_ao_ultimo_pct": total}


def cmd_funil(a) -> int:
    passos = []
    for item in a.passos:
        if "=" not in item:
            raise ValueError(f"use nome=numero (veio: {item})")
        nome, v = item.split("=", 1)
        passos.append((nome.strip(), numero(v)))
    d = diagnostico_funil(passos)
    g, e = d["mais_gente"], d["mais_estreito"]
    print("| De → para | Entram | Passam | Taxa | Perdidos |\n|---|---:|---:|---:|---:|")
    for l in d["passos"]:
        marcas = [m for m, x in (("mais gente perdida", g), ("passagem mais estreita", e)) if l is x]
        print(f"| {l['de']} → {l['para']} | {l['entram']:g} | {l['passam']:g} | {l['taxa_pct']:g}% | {l['perdidos']:g}"
              f"{' ⬅ ' + ' e '.join(marcas) if marcas else ''} |")
    print(f"\nMais gente perdida: {g['perdidos']:g} pessoas entre {g['de']} e {g['para']}. Onde mexer: {d['onde_mexer_gente']}.")
    if e is not g:
        print(f"Passagem mais estreita: de {e['de']} para {e['para']} só passam {e['taxa_pct']:g}%. "
              f"Onde mexer: {d['onde_mexer_estreito']}.")
        print("Os dois olhares apontam lugares diferentes: comece pelo que custa mais dinheiro e mexa numa mão só.")
    print(f"Do primeiro ao último passo: {d['do_primeiro_ao_ultimo_pct']:g}%. Meça de novo no mesmo período, com a mesma pergunta.")
    return 0


# ---------------------------------------------------------------- relatório

def montar_relatorio(anuncios: list[dict], vendas: list[dict] | None, n: dict, hoje: dt.date) -> str:
    vs = rodar_juiz(anuncios, n, hoje)
    gasto = sum(a["gasto"] for a in anuncios)
    res = sum(a["resultados"] for a in anuncios)
    ev = n.get("evento", "resultado")
    partes = [
        f"# Relatório do dia {hoje:%d/%m/%Y}",
        "",
        f"- Gasto no período: **{gasto:.2f}** · {ev}s (Meta): **{res:g}** · custo por {ev}: "
        f"**{(gasto / res if res else 0):.2f}** (alvo {n['alvo_por_resultado']:.2f})",
        f"- Teto por cliente: {n['custo_max_cliente']:.2f} · custo objetivo: {n['custo_objetivo_cliente']:.2f}",
        "",
        "## 1. O juiz (regra fixa, sem achismo)",
        "",
        tabela_juiz(vs),
        "",
    ]
    if vendas is not None:
        partes += ["## 2. Meta × caixa", "", tabela_caixa(cruzar(vendas, anuncios)), "", NOTA_CAIXA, ""]
    acoes = [v for v in vs if v["veredito"] in ("PAUSAR", "FADIGA", "VENCEDOR")]
    partes += ["## 3. Para você decidir (nada foi mudado)", ""]
    if hoje.weekday() >= 5:
        partes.append("- Hoje é fim de semana: só anote. Decisão com o relatório de segunda, olhando várias janelas.")
    if not acoes:
        partes.append("- Nada pede ação hoje. Não mexa por tédio.")
    for v in acoes:
        o = {"PAUSAR": "pausar", "FADIGA": "fazer variações de", "VENCEDOR": "fazer variações e preparar a escala de"}[v["veredito"]]
        partes.append(f"- [ ] {o} **{v['anuncio']}** — {v['motivo']}")
    partes += ["", "Cada mudança aprovada vai para o diário (`freio.py diario`) e só é olhada de novo depois de 72 h."]
    return "\n".join(partes) + "\n"


def cmd_relatorio(a) -> int:
    n = carregar_numero(a.numero)
    vendas = ler_caixa(a.caixa) if a.caixa else None
    txt = montar_relatorio(ler_anuncios(a.anuncios), vendas, n, _hoje(a))
    if a.saida:
        with open(a.saida, "w", encoding="utf-8") as f:
            f.write(txt)
        print(f"gravado: {a.saida}")
    else:
        print(txt)
    return 0


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="freio.py", description=__doc__.split("\n")[0])
    p.add_argument("--versao", action="version", version=VERSAO)
    sp = p.add_subparsers(dest="cmd", required=True)

    c = sp.add_parser("corte", help="calcula o seu número de corte")
    c.add_argument("--ticket", type=float, required=True, help="valor de uma venda")
    c.add_argument("--vida", type=float, help="quanto um cliente deixa em toda a relação (padrão: o ticket)")
    c.add_argument("--custo-servir", dest="custo_servir", type=float,
                   help="quanto custa servir cada cliente (sem custo fixo, como aluguel)")
    c.add_argument("--margem", type=float, help="ou: margem em %% sobre o valor (se não souber o custo de servir)")
    c.add_argument("--fatia", type=float, default=50, help="%% do teto que você decide pagar (padrão 50)")
    c.add_argument("--fechamento", type=float, help="%% de leads/agendas que viram cliente (se o anúncio mede lead)")
    c.add_argument("--evento", default="compra", help="evento que o anúncio otimiza (compra, lead, agenda…)")
    c.add_argument("--vendas-dia", dest="vendas_dia", type=float, help="conversões por dia que você quer (orçamento mínimo)")
    c.add_argument("--saida", default=NUMERO_PADRAO)
    c.set_defaults(f=cmd_corte)

    j = sp.add_parser("juiz", help="veredito por anúncio")
    j.add_argument("csv")
    j.add_argument("--numero", default=None)
    j.add_argument("--hoje", default=None, help="AAAA-MM-DD (padrão: hoje)")
    j.add_argument("--json", action="store_true")
    j.set_defaults(f=cmd_juiz)

    k = sp.add_parser("caixa", help="cruza Meta × caixa")
    k.add_argument("caixa")
    k.add_argument("anuncios")
    k.set_defaults(f=cmd_caixa)

    fu = sp.add_parser("funil", help="onde o dinheiro se perde no caminho até a venda")
    fu.add_argument("passos", nargs="+", help="nome=numero na ordem (ex.: clique=10600 visita=3500 pagamento=500 compra=120)")
    fu.set_defaults(f=cmd_funil)

    d = sp.add_parser("diario", help="anota uma mudança")
    d.add_argument("oque")
    d.add_argument("porque")
    d.add_argument("--arquivo", default="diario-de-mudancas.md")
    d.set_defaults(f=cmd_diario)

    r = sp.add_parser("relatorio", help="relatório diário em Markdown")
    r.add_argument("anuncios")
    r.add_argument("caixa", nargs="?")
    r.add_argument("--numero", default=None)
    r.add_argument("--hoje", default=None)
    r.add_argument("--saida", default=None)
    r.set_defaults(f=cmd_relatorio)

    a = p.parse_args(argv)
    try:
        return a.f(a)
    except ValueError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
