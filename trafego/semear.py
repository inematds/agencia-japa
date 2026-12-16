"""Cria clientes sintéticos (SIM-*) com limites, número de corte e credenciais do simulador."""
from __future__ import annotations

import json
import os

from . import controle, criativos, limites
from .base import Bloqueado, abrir, dir_clientes, dir_segredos, gravar_json_atomico, meta_set
from .relogio import Relogio

NUMERO_PADRAO = {
    "versao": "1.0.0", "ticket": 180.0, "valor_de_vida": 180.0, "custo_max_cliente": 99.0, "fatia_pct": 40.0,
    "custo_objetivo_cliente": 39.6, "evento": "compra", "alvo_por_resultado": 39.6,
    "pausar_se_gastar_sem_resultado": 79.2, "pausar_se_custo_passar_de": 99.0,
    "regras": {"horas_sem_tocar": 72, "pausar_gasto_sem_resultado": 2.0, "pausar_custo_acima": 2.5,
               "pausar_custo_min_resultados": 4, "vigiar_custo_acima": 2.0, "vencedor_min_resultados": 5,
               "vencedor_custo_ate": 1.0, "vencedor_ctr_min": 1.0, "fadiga_frequencia": 3.0,
               "subida_max_orcamento_pct": 20, "subida_intervalo_dias": 3, "escala_min_conversoes_conjunto": 15},
}


def sufixo(cliente_id: str) -> str:
    return cliente_id.replace("SIM-", "")


def semear(cliente_id: str, relogio: Relogio, modo: str = "al4", por: str = "semente") -> None:
    if not cliente_id.startswith("SIM-"):
        raise Bloqueado("semear_so_cliente_simulado", 2)
    s = sufixo(cliente_id)
    d = dir_clientes() / cliente_id
    cfg = {
        "id": cliente_id, "nome": f"SIMULADO Loja {s}", "segmento": "varejo (sintético)",
        "plataformas": {"meta": {"conta": f"act_SIM-META-{s}1", "modo": "simulado", "pagina": f"SIM-PAGE-{s}",
                                 "pixel": f"SIM-PIXEL-{s}"},
                        "google": {"conta": f"SIM-G-{s}1", "modo": "simulado",
                                   "acao_conversao": f"customers/SIM-G-{s}1/conversionActions/9001"}},
        "numero": NUMERO_PADRAO,
        "usuarios_aprovadores": ["nei"],
        "dominios_autorizados": [f"loja-{s.lower()}.simulado.example"],
        "loja": {"modo": "simulado"},   # contrato v1.3: pedidos da loja = a verdade da receita
        "margem_pct": 35,               # margem informada pelo cliente: base do lucro ESTIMADO
    }
    lim = {
        "cliente": cliente_id, "moeda": "BRL",
        "teto_diario_centavos": 150_000, "teto_mensal_centavos": 4_000_000,
        "por_plataforma": {"meta": {"teto_diario_centavos": 80_000}, "google": {"teto_diario_centavos": 90_000}},
        "teto_campanha_diario_centavos": 30_000,
        "variacao_max_pct": 20, "intervalo_min_horas": 72, "escritas_por_dia": 5,
        "fator_estouro": {"meta": 1.75, "google": 2.0}, "dado_max_idade_horas": 3,
        "autonomia": {"pausar": "al5", "ativar": "al4", "reduzir": "al5", "aumentar": "al4"},
        "validade_aprovacao_min": 30,
    }
    gravar_json_atomico(d / "cliente.json", cfg)
    from .base import RAIZ
    import shutil
    ex = RAIZ / "exemplos" / cliente_id / "conteudo"
    if ex.exists():
        shutil.copytree(ex, d / "conteudo", dirs_exist_ok=True)
    for pasta in ("criar", "criativos"):  # especificações de campanha e imagens de exemplo (contrato v1.2)
        ex2 = RAIZ / "exemplos" / cliente_id / pasta
        if ex2.exists():
            shutil.copytree(ex2, d / pasta, dirs_exist_ok=True)
    gravar_json_atomico(d / "limites.json", lim)
    sec = dir_segredos()
    sec.mkdir(parents=True, exist_ok=True)
    os.chmod(sec, 0o700)
    gravar_json_atomico(sec / f"{cliente_id}.json", {"meta_token": f"SIMTOKEN-{cliente_id}",
                                                     "google_token": f"SIMTOKEN-{cliente_id}",
                                                     "loja_token": f"SIMLOJA-{cliente_id}"}, modo=0o600)
    con = abrir(cliente_id)
    limites.aprovar(con, relogio, cliente_id, por)
    criativos.sincronizar(con, relogio, cliente_id, aprovar_por=por)  # imagens de exemplo já vêm aprovadas
    con.execute("BEGIN IMMEDIATE")
    meta_set(con, "modo", modo)
    con.execute("COMMIT")
    con.close()
