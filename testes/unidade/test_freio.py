"""Testes do freio.py — rodar: python3 -m unittest discover -s testes -v"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RAIZ, "trafego"))
import freio  # noqa: E402

EX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exemplos_freio")
HOJE = dt.date(2026, 12, 2)


def roda(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = freio.main(list(args))
    return rc, buf.getvalue()


class Numeros(unittest.TestCase):
    def test_formatos_de_numero(self):
        self.assertEqual(freio.numero("1.234,56"), 1234.56)
        self.assertEqual(freio.numero("1,234.56"), 1234.56)
        self.assertEqual(freio.numero("R$ 300"), 300)
        self.assertEqual(freio.numero("12,5%"), 12.5)
        self.assertEqual(freio.numero(""), 0)
        self.assertEqual(freio.numero("—"), 0)
        self.assertEqual(freio.numero("10.600"), 10600)
        self.assertEqual(freio.numero("1.50"), 1.5)
        self.assertEqual(freio.numero("1.234.567"), 1234567)

    def test_datas(self):
        self.assertEqual(freio.data("2026-11-20"), dt.date(2026, 11, 20))
        self.assertEqual(freio.data("20/11/2026"), dt.date(2026, 11, 20))
        self.assertIsNone(freio.data(""))


class Corte(unittest.TestCase):
    def test_exemplo_da_academia(self):
        # curso de 300, aluno fica 2 cursos (600), servir custa 240 → teto 360; investe metade → 180
        n = freio.calcular_corte(300, 50, vida=600, custo_servir=240)
        self.assertEqual(n["custo_max_cliente"], 360.0)
        self.assertEqual(n["custo_objetivo_cliente"], 180.0)
        self.assertEqual(n["pausar_se_gastar_sem_resultado"], 360.0)  # o dobro de 180

    def test_orcamento_minimo(self):
        n = freio.calcular_corte(100, 50, custo_servir=60, vendas_dia=5)   # alvo 20 x 5/dia
        self.assertEqual(n["alvo_por_resultado"], 20.0)
        self.assertEqual(n["orcamento_minimo_dia"], 100.0)

    def test_por_margem(self):
        n = freio.calcular_corte(180, 40, margem_pct=55)
        self.assertEqual(n["custo_max_cliente"], 99.0)
        self.assertEqual(n["alvo_por_resultado"], 39.6)
        self.assertEqual(n["pausar_se_custo_passar_de"], 99.0)  # 2,5x

    def test_lead_desconta_fechamento(self):
        n = freio.calcular_corte(1000, 30, margem_pct=50, fechamento_pct=20)
        self.assertEqual(n["custo_objetivo_cliente"], 150.0)
        self.assertEqual(n["alvo_por_resultado"], 30.0)
        self.assertEqual(n["evento"], "lead")

    def test_entradas_invalidas(self):
        casos = [dict(ticket=0, margem_pct=50), dict(ticket=100, margem_pct=0), dict(ticket=100, margem_pct=150),
                 dict(ticket=100, fatia_pct=0, margem_pct=50), dict(ticket=100), dict(ticket=100, custo_servir=100),
                 dict(ticket=100, vida=50, margem_pct=50), dict(ticket=100, margem_pct=50, fechamento_pct=120)]
        for kw in casos:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                freio.calcular_corte(**kw)

    def test_cli_grava_json(self):
        with tempfile.TemporaryDirectory() as d:
            saida = os.path.join(d, "n.json")
            rc, out = roda("corte", "--ticket", "300", "--vida", "600", "--custo-servir", "240", "--saida", saida)
            self.assertEqual(rc, 0)
            self.assertIn("360.00", out)
            self.assertIn("72 h sagradas", out)
            with open(saida, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["custo_objetivo_cliente"], 180.0)

    def test_cli_erro_sai_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            rc, _ = roda("corte", "--ticket", "100", "--saida", os.devnull)
        self.assertEqual(rc, 2)


class Juiz(unittest.TestCase):
    def setUp(self):
        self.n = freio.calcular_corte(180, 40, custo_servir=81)   # alvo 39,60

    def anuncio(self, **kw):
        base = {"anuncio": "x", "campanha": "c", "conjunto": "", "inicio": dt.date(2026, 11, 20),
                "gasto": 0.0, "resultados": 0.0, "frequencia": 1.0, "ctr": 1.5}
        base.update(kw)
        return base

    def v(self, **kw):
        return freio.julgar(self.anuncio(**kw), self.n, HOJE)[0]

    def test_72h_sagradas(self):
        self.assertEqual(self.v(inicio=dt.date(2026, 11, 30), gasto=500, resultados=0), "CEDO")
        self.assertEqual(self.v(inicio=dt.date(2026, 11, 29), gasto=500, resultados=0), "PAUSAR")  # 72 h exatas

    def test_pausar_sem_conversao_no_dobro(self):
        self.assertEqual(self.v(gasto=79.19), "MANTER")
        self.assertEqual(self.v(gasto=79.20), "PAUSAR")

    def test_pausar_caro_precisa_de_dados(self):
        self.assertEqual(self.v(gasto=440, resultados=4), "PAUSAR")    # 110 > 99 (2,5x) com 4 conversões
        self.assertEqual(self.v(gasto=396, resultados=4), "VIGIAR")    # 99 no limite: não apaga, vigia (> 2x)
        self.assertEqual(self.v(gasto=220, resultados=2), "VIGIAR")    # 2 conversões ainda é ruído
        self.assertEqual(self.v(gasto=316, resultados=4), "MANTER")    # 79 < 2x (79,20)

    def test_vencedor_tres_condicoes(self):
        self.assertEqual(self.v(gasto=150, resultados=5, ctr=1.2), "VENCEDOR")
        self.assertEqual(self.v(gasto=150, resultados=4, ctr=1.2), "CANDIDATO")   # faltam conversões
        self.assertEqual(self.v(gasto=150, resultados=5, ctr=1.0), "CANDIDATO")   # CTR tem de PASSAR de 1%
        self.assertEqual(self.v(gasto=150, resultados=5, ctr=None), "CANDIDATO")  # sem CTR não confirma
        self.assertEqual(self.v(gasto=200, resultados=5, ctr=2.0), "MANTER")      # 40 > alvo

    def test_fadiga(self):
        self.assertEqual(self.v(gasto=150, resultados=5, frequencia=3.5), "FADIGA")
        self.assertEqual(self.v(gasto=440, resultados=4, frequencia=4), "PAUSAR")  # custo ruim pesa mais

    def test_sem_data_nao_e_cedo(self):
        self.assertEqual(self.v(inicio=None, gasto=150, resultados=5), "VENCEDOR")

    def test_regra_ajustavel(self):
        self.n["regras"]["horas_sem_tocar"] = 24 * 20
        self.assertEqual(self.v(gasto=500), "CEDO")

    def test_exemplo_completo(self):
        vs = freio.rodar_juiz(freio.ler_anuncios(os.path.join(EX, "anuncios.csv")), self.n, HOJE)
        cont = {}
        for x in vs:
            cont[x["veredito"]] = cont.get(x["veredito"], 0) + 1
        self.assertEqual(cont, {"PAUSAR": 2, "FADIGA": 1, "VIGIAR": 1, "VENCEDOR": 1, "CANDIDATO": 2, "MANTER": 1, "CEDO": 1})
        self.assertEqual(vs[0]["veredito"], "PAUSAR")  # o que pede ação vem primeiro


class Leitura(unittest.TestCase):
    def test_cabecalho_espanhol_e_ponto_e_virgula(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("Nombre de la campaña;Nombre del anuncio;Importe gastado (EUR);Resultados;Frecuencia;Impresiones;Clics en el enlace\n")
            f.write("C1;A1;12,50;1;1,2;1000;15\n;\n")
            p = f.name
        try:
            ls = freio.ler_anuncios(p)
            self.assertEqual(len(ls), 1)
            self.assertEqual(ls[0]["gasto"], 12.5)
            self.assertEqual(ls[0]["campanha"], "C1")
            self.assertEqual(ls[0]["ctr"], 1.5)   # calculado de cliques / impressões
        finally:
            os.unlink(p)

    def test_coluna_faltando_explica(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("a,b\n1,2\n")
            p = f.name
        try:
            with self.assertRaises(SystemExit) as e:
                freio.ler_anuncios(p)
            self.assertIn("não tem a(s) coluna(s)", str(e.exception))
        finally:
            os.unlink(p)


class Caixa(unittest.TestCase):
    def test_cruzamento_exemplo(self):
        linhas = freio.cruzar(freio.ler_caixa(os.path.join(EX, "caixa.csv")),
                              freio.ler_anuncios(os.path.join(EX, "anuncios.csv")))
        por = {l["campanha"]: l for l in linhas}
        self.assertEqual(por["LAB_cosmeticos"]["caixa_diz"], 18)
        self.assertEqual(por["LAB_cosmeticos"]["meta_diz"], 16)
        self.assertEqual(por["LAB_cosmeticos"]["cobertura_pct"], 89)
        self.assertEqual(por["RET_cosmeticos"]["custo_real_cliente"], 15.0)
        self.assertEqual(por["ESC_cosmeticos"]["cobertura_pct"], 113)
        self.assertEqual(por["(vendas sem campanha conhecida)"]["caixa_diz"], 3)

    def test_campanha_sem_venda(self):
        linhas = freio.cruzar([], [{"campanha": "X", "gasto": 50.0, "resultados": 2.0}])
        self.assertIsNone(linhas[0]["custo_real_cliente"])
        self.assertIsNone(linhas[0]["cobertura_pct"])


class Funil(unittest.TestCase):
    def test_exemplo_loja(self):
        d = freio.diagnostico_funil([("clique", 10600), ("visita", 3500), ("pagamento", 500), ("compra", 120)])
        self.assertEqual(d["mais_gente"]["para"], "visita")          # 7.100 pessoas: 2 de cada 3 cliques
        self.assertIn("velocidade", d["onde_mexer_gente"])
        self.assertEqual(d["mais_estreito"]["para"], "pagamento")
        self.assertEqual(d["do_primeiro_ao_ultimo_pct"], 1.13)

    def test_servico_com_chamada(self):
        d = freio.diagnostico_funil([("clique", 900), ("visita", 700), ("formulario", 120), ("chamada", 20), ("matricula", 12)])
        self.assertEqual(d["mais_estreito"]["para"], "chamada")
        self.assertIn("atendimento", d["onde_mexer_estreito"])

    def test_ordem_errada_explica(self):
        with self.assertRaises(ValueError) as e:
            freio.diagnostico_funil([("visita", 100), ("compra", 200)])
        self.assertIn("confira a ordem", str(e.exception))

    def test_cli(self):
        rc, out = roda("funil", "clique=1.000", "compra=20")
        self.assertEqual(rc, 0)
        self.assertIn("980 pessoas", out)


class Relatorio(unittest.TestCase):
    def test_fim_de_semana_so_anota(self):
        n = freio.calcular_corte(180, 40, custo_servir=81)
        an = freio.ler_anuncios(os.path.join(EX, "anuncios.csv"))
        self.assertIn("fim de semana", freio.montar_relatorio(an, None, n, dt.date(2026, 12, 5)))   # sábado
        self.assertNotIn("fim de semana", freio.montar_relatorio(an, None, n, HOJE))             # quarta

    def test_relatorio_sempre_igual(self):
        n = freio.calcular_corte(180, 40, custo_servir=81)
        an = freio.ler_anuncios(os.path.join(EX, "anuncios.csv"))
        cx = freio.ler_caixa(os.path.join(EX, "caixa.csv"))
        a = freio.montar_relatorio(an, cx, n, HOJE)
        b = freio.montar_relatorio(an, cx, n, HOJE)
        self.assertEqual(a, b)
        for trecho in ("# Relatório do dia 02/12/2026", "## 1. O juiz", "## 2. Meta × caixa",
                       "## 3. Para você decidir (nada foi mudado)", "- [ ] pausar **LAB_depoimento_video5**", "- [ ] fazer variações e preparar a escala de **LAB_dor-pele-seca_video1**"):
            self.assertIn(trecho, a)

    def test_dia_calmo(self):
        n = freio.calcular_corte(180, 40, custo_servir=81)
        an = [{"anuncio": "a", "campanha": "c", "conjunto": "", "inicio": dt.date(2026, 12, 1),
               "gasto": 10.0, "resultados": 0.0, "frequencia": 1.0}]
        self.assertIn("Não mexa por tédio", freio.montar_relatorio(an, None, n, HOJE))


class Diario(unittest.TestCase):
    def test_anota_com_72h(self):
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "diario.md")
            roda("diario", "pausei A", "custo 60 > 59,40", "--arquivo", arq)
            roda("diario", "subi B 20%", "vencedor", "--arquivo", arq)
            with open(arq, encoding="utf-8") as f:
                txt = f.read()
            self.assertEqual(txt.count("# Diário de mudanças"), 1)
            self.assertIn("| pausei A | custo 60 > 59,40 |", txt)
            self.assertEqual(txt.count("\n| 20"), 2)


if __name__ == "__main__":
    unittest.main()
