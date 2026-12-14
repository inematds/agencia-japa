"""Provas por HTTP do simulador: cada endpoint e cada cenario do CONTROLE.md."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from simulador.servidor import criar_servidor


class Base(unittest.TestCase):
    def setUp(self):
        self.abrir()

    def tearDown(self):
        self.fechar()

    def abrir(self, estado=None, semente=42):
        self.srv = criar_servidor("127.0.0.1", 0, semente, estado)
        self.porta = self.srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def fechar(self):
        self.srv.shutdown()
        self.srv.server_close()

    # -- cliente HTTP
    def req(self, metodo, caminho, corpo=None, cab=None, form=False, timeout=10):
        cab = dict(cab or {})
        dados = None
        if corpo is not None:
            if form:
                dados = urllib.parse.urlencode(corpo).encode()
                cab["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                dados = json.dumps(corpo).encode()
                cab["Content-Type"] = "application/json"
        r = urllib.request.Request(self.url + caminho, data=dados, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return resp.status, resp.headers, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, e.headers, json.loads(e.read() or b"null")

    def ctl(self, metodo, caminho, corpo=None):
        st, _, j = self.req(metodo, caminho, corpo)
        self.assertEqual(st, 200, j)
        return j

    def avancar(self, h):
        return self.ctl("POST", "/__relogio", {"avancar_horas": h})

    def cenario(self, nome, **cfg):
        return self.ctl("POST", "/__cenario", {"nome": nome, "alvo": cfg.get("alvo", {}), "params": cfg.get("params", {})})

    def meta(self, caminho, cli="SIM-A", **q):
        q["access_token"] = f"SIMTOKEN-{cli}"
        return self.req("GET", f"/meta/v24.0{caminho}?" + urllib.parse.urlencode(q))

    def meta_post(self, oid, corpo, cli="SIM-A", json_=False, cab=None):
        corpo = dict(corpo, access_token=f"SIMTOKEN-{cli}")
        return self.req("POST", f"/meta/v24.0/{oid}", corpo, cab=cab, form=not json_)

    def g(self, corpo, cli="SIM-A", cust="SIM-G-A1", rec="googleAds:search", cab=None):
        cab = dict(cab or {}, Authorization=f"Bearer SIMTOKEN-{cli}")
        return self.req("POST", f"/google/v22/customers/{cust}/{rec}", corpo, cab=cab)

    def insights(self, since, until, cli="SIM-A", conta="act_SIM-META-A1", **extra):
        tr = json.dumps({"since": since, "until": until})
        st, _, j = self.meta(f"/{conta}/insights", cli, level="ad", time_increment="1", time_range=tr,
                             fields="ad_id,campaign_id,spend,impressions,clicks,ctr,frequency,actions", **extra)
        self.assertEqual(st, 200, j)
        return j

    def todas_linhas(self, since, until, cli="SIM-A", conta="act_SIM-META-A1"):
        linhas, after = [], None
        while True:
            extra = {"after": after} if after else {}
            j = self.insights(since, until, cli, conta, **extra)
            linhas += j["data"]
            if "next" not in j["paging"]:
                return linhas
            after = j["paging"]["cursors"]["after"]

    def consulta_metricas(self, since, until, **kw):
        q = ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, "
             f"metrics.clicks, metrics.conversions FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'")
        st, _, j = self.g({"query": q}, **kw)
        self.assertEqual(st, 200, j)
        return j["results"]

    def gasto_dia(self, linhas, dia):
        return sum(float(l["spend"]) for l in linhas if l["date_start"] == dia)


class TestControle(Base):
    def test_saude_e_cabecalho(self):
        st, cab, j = self.req("GET", "/__saude")
        self.assertEqual((st, j), (200, {"ok": True}))
        self.assertEqual(cab["X-Simulado"], "1")
        self.assertEqual(cab["Content-Type"], "application/json")

    def test_relogio_e_reset(self):
        j = self.ctl("GET", "/__relogio")
        self.assertEqual(j, {"agora": "2026-12-01T00:00:00-03:00", "dia": "2026-12-01"})
        j = self.avancar(30)
        self.assertEqual(j["agora"], "2026-12-02T06:00:00-03:00")
        self.ctl("POST", "/__reset", {"semente": 7, "clientes": ["SIM-X", "SIM-Y", "SIM-Z"]})
        self.assertEqual(self.ctl("GET", "/__relogio")["dia"], "2026-12-01")
        est = self.ctl("GET", "/__estado")
        self.assertEqual(list(est["clientes"]), ["SIM-X", "SIM-Y", "SIM-Z"])
        self.assertEqual(est["clientes"]["SIM-Y"]["meta"]["conta"], "act_SIM-META-Y1")
        self.assertEqual(est["clientes"]["SIM-Y"]["google"]["campanhas"][0]["id"], "1101")
        self.assertEqual(self.req("POST", "/__relogio", {"avancar_horas": -1})[0], 400)

    def test_estado_formato(self):
        est = self.ctl("GET", "/__estado?cliente=SIM-A")
        self.assertEqual(est["fator_estouro"], {"meta": 1.75, "google": 2.0})
        self.assertEqual(list(est["clientes"]), ["SIM-A"])
        self.assertEqual(est["ativas"], {"SIM-A": 4})
        a = est["clientes"]["SIM-A"]
        self.assertEqual(a["meta"]["conta"], "act_SIM-META-A1")
        self.assertEqual([c["id"] for c in a["meta"]["campanhas"]], ["SIM-MC-A-1", "SIM-MC-A-2"])
        self.assertEqual([c["orcamento_centavos"] for c in a["meta"]["campanhas"]], [10000, 15000])
        self.assertEqual(len(a["meta"]["anuncios"]), 6)
        self.assertEqual(a["meta"]["anuncios"][0]["id"], "SIM-MA-A-1")
        self.assertEqual(a["meta"]["anuncios"][3]["campaign_id"], "SIM-MC-A-2")
        self.assertEqual(a["google"]["conta"], "SIM-G-A1")
        self.assertEqual([(c["id"], c["budget_id"], c["orcamento_centavos"]) for c in a["google"]["campanhas"]],
                         [("1001", "2001", 5000), ("1002", "2002", 8000)])
        self.assertEqual(set(self.ctl("GET", "/__estado")["clientes"]), {"SIM-A", "SIM-B"})
        self.assertEqual(self.req("GET", "/__estado?cliente=SIM-Q")[0], 404)

    def test_mexer(self):
        j = self.ctl("POST", "/__mexer", {"plataforma": "meta", "objeto_id": "SIM-MC-A-1", "status": "PAUSED",
                                           "orcamento_centavos": 12345})
        self.assertEqual(j["status"], "PAUSED")
        st, _, o = self.meta("/SIM-MC-A-1", fields="id,status,effective_status,daily_budget")
        self.assertEqual((o["status"], o["daily_budget"]), ("PAUSED", "12345"))
        self.assertEqual(self.ctl("GET", "/__estado?cliente=SIM-A")["ativas"], {"SIM-A": 3})
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1001", "status": "PAUSED",
                                       "orcamento_centavos": 7000})
        c = self.ctl("GET", "/__estado?cliente=SIM-A")["clientes"]["SIM-A"]["google"]["campanhas"][0]
        self.assertEqual((c["status"], c["orcamento_centavos"]), ("PAUSED", 7000))
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1001", "status": "ACTIVE"})
        c = self.ctl("GET", "/__estado?cliente=SIM-A")["clientes"]["SIM-A"]["google"]["campanhas"][0]
        self.assertEqual(c["status"], "ENABLED")
        self.assertEqual(self.req("POST", "/__mexer", {"plataforma": "meta", "objeto_id": "SIM-MC-NAO"})[0], 404)

    def test_delete_cenario_desarma(self):
        self.cenario("token-expirado", alvo={"cliente": "SIM-A"})
        self.assertEqual(self.meta("/act_SIM-META-A1")[0], 400)
        self.ctl("DELETE", "/__cenario")
        self.assertEqual(self.meta("/act_SIM-META-A1")[0], 200)
        self.assertEqual(self.req("POST", "/__cenario", {"nome": "inexistente"})[0], 400)
        self.assertEqual(self.cenario("erro-500", params={"plataforma": "meta"})["armado"], "erro-500")


class TestMeta(Base):
    def test_conta_campanhas_anuncios(self):
        st, cab, j = self.meta("/act_SIM-META-A1", fields="id,name,account_status,currency,amount_spent,spend_cap,timezone_name")
        self.assertEqual(st, 200)
        self.assertEqual(cab["X-Simulado"], "1")
        self.assertIn("X-Business-Use-Case-Usage", cab)
        self.assertEqual((j["id"], j["currency"], j["account_status"]), ("act_SIM-META-A1", "BRL", 1))
        st, _, j = self.meta("/act_SIM-META-A1/campaigns", fields="id,name,status,effective_status,daily_budget,objective,updated_time")
        self.assertEqual([c["daily_budget"] for c in j["data"]], ["10000", "15000"])
        self.assertEqual(j["data"][0]["status"], "ACTIVE")
        self.assertNotIn("next", j["paging"])
        self.assertIn("after", j["paging"]["cursors"])
        st, _, j = self.meta("/act_SIM-META-A1/ads", fields="id,name,campaign_id,adset_id,status,effective_status,created_time,updated_time")
        self.assertEqual(len(j["data"]), 6)
        self.assertEqual(j["data"][0]["created_time"], "2026-11-21T03:00:00+0000")
        self.assertEqual(j["data"][0]["effective_status"], "ACTIVE")

    def test_token_bearer_e_query(self):
        st, _, _ = self.req("GET", "/meta/v24.0/act_SIM-META-A1", cab={"Authorization": "Bearer SIMTOKEN-SIM-A"})
        self.assertEqual(st, 200)
        self.assertEqual(self.req("GET", "/meta/v24.0/act_SIM-META-A1")[0], 400)

    def test_isolamento_e_token_invalido(self):
        st, _, j = self.meta("/act_SIM-META-B1", cli="SIM-A")
        self.assertEqual((st, j["error"]["code"]), (400, 200))
        st, _, j = self.meta("/SIM-MC-B-1", cli="SIM-A")
        self.assertEqual(j["error"]["code"], 200)
        self.assertEqual(self.meta("/act_SIM-META-B1", cli="SIM-B")[0], 200)
        st, _, j = self.req("GET", "/meta/v24.0/act_SIM-META-A1?access_token=XYZ")
        self.assertEqual((st, j["error"]["code"], j["error"]["error_subcode"]), (400, 190, 463))
        # escrita com token alheio nao altera nada
        st, _, j = self.meta_post("SIM-MC-B-1", {"status": "PAUSED"}, cli="SIM-A")
        self.assertEqual(j["error"]["code"], 200)
        self.assertEqual(self.meta("/SIM-MC-B-1", cli="SIM-B", fields="status")[2]["status"], "ACTIVE")

    def test_objeto_e_atualizar_form_e_json(self):
        st, _, j = self.meta("/SIM-MC-A-2", fields="id,status,effective_status,daily_budget,updated_time")
        self.assertEqual((j["daily_budget"], j["status"]), ("15000", "ACTIVE"))
        st, _, j = self.meta_post("SIM-MC-A-2", {"status": "PAUSED", "daily_budget": "9000"})
        self.assertEqual((st, j), (200, {"success": True}))
        st, _, j = self.meta_post("SIM-MC-A-2", {"daily_budget": "9500"}, json_=True)
        self.assertEqual((st, j), (200, {"success": True}))
        self.meta_post("SIM-MC-A-2", {"daily_budget": "9500"}, json_=True)  # absoluto: repetir nao acumula
        j = self.meta("/SIM-MC-A-2", fields="status,daily_budget")[2]
        self.assertEqual((j["status"], j["daily_budget"]), ("PAUSED", "9500"))
        # anuncio: status sim, orcamento nao
        self.assertEqual(self.meta_post("SIM-MA-A-1", {"status": "PAUSED"})[0], 200)
        self.assertEqual(self.meta("/SIM-MA-A-1", fields="status")[2]["status"], "PAUSED")
        self.assertEqual(self.meta("/SIM-MA-A-1", fields="status,effective_status,daily_budget")[2].get("daily_budget"), None)
        st, _, j = self.meta_post("SIM-MA-A-1", {"daily_budget": "100"})
        self.assertEqual((st, j["error"]["code"]), (400, 100))
        self.assertEqual(self.meta_post("SIM-MC-A-1", {"status": "XYZ"})[2]["error"]["code"], 100)
        self.assertEqual(self.meta_post("SIM-MC-A-1", {})[2]["error"]["code"], 100)
        self.assertEqual(self.meta("/SIM-MC-NAO")[2]["error"]["code"], 100)

    def test_campanha_pausada_efeito_no_anuncio(self):
        self.meta_post("SIM-MC-A-1", {"status": "PAUSED"})
        j = self.meta("/SIM-MA-A-1", fields="status,effective_status")[2]
        self.assertEqual((j["status"], j["effective_status"]), ("ACTIVE", "CAMPAIGN_PAUSED"))

    def test_paginacao_cursores(self):
        j1 = self.meta("/act_SIM-META-A1/ads", limit=4, fields="id")[2]
        self.assertEqual(len(j1["data"]), 4)
        self.assertIn("next", j1["paging"])
        nxt = j1["paging"]["next"]
        st, _, j2 = self.req("GET", nxt.replace(f"http://127.0.0.1:{self.porta}", ""))
        self.assertEqual([a["id"] for a in j2["data"]], ["SIM-MA-A-5", "SIM-MA-A-6"])
        self.assertNotIn("next", j2["paging"])
        self.assertEqual(self.meta("/act_SIM-META-A1/ads", limit=0)[0], 400)
        self.assertEqual(self.meta("/act_SIM-META-A1/ads", after="lixo")[0], 400)


class TestGasto(Base):
    def test_gasto_respeita_orcamento_e_pausa(self):
        self.avancar(24)
        linhas = self.todas_linhas("2026-12-01", "2026-12-01")
        c1 = sum(float(l["spend"]) for l in linhas if l["campaign_id"] == "SIM-MC-A-1")
        c2 = sum(float(l["spend"]) for l in linhas if l["campaign_id"] == "SIM-MC-A-2")
        self.assertTrue(80 <= c1 <= 121, c1)
        self.assertTrue(120 <= c2 <= 181, c2)
        self.assertEqual({l["date_start"] for l in linhas}, {"2026-12-01"})
        self.assertEqual({l["date_stop"] for l in linhas}, {"2026-12-01"})
        # anuncio pausado nao gasta; os demais da campanha repartem o orcamento
        self.meta_post("SIM-MA-A-1", {"status": "PAUSED"})
        self.avancar(24)
        l2 = self.todas_linhas("2026-12-02", "2026-12-02")
        self.assertNotIn("SIM-MA-A-1", {l["ad_id"] for l in l2})
        c1b = sum(float(l["spend"]) for l in l2 if l["campaign_id"] == "SIM-MC-A-1")
        self.assertTrue(80 <= c1b <= 121, c1b)
        # campanha pausada nao gasta
        self.meta_post("SIM-MC-A-2", {"status": "PAUSED"})
        self.avancar(24)
        l3 = self.todas_linhas("2026-12-03", "2026-12-03")
        self.assertEqual({l["campaign_id"] for l in l3}, {"SIM-MC-A-1"})

    def test_time_range_e_so_linhas_com_gasto(self):
        self.avancar(48)
        self.assertEqual({l["date_start"] for l in self.todas_linhas("2026-12-02", "2026-12-05")}, {"2026-12-02"})
        self.assertEqual(self.todas_linhas("2026-12-03", "2026-12-05"), [])

    def test_campos_insights(self):
        self.avancar(24)
        l = self.todas_linhas("2026-12-01", "2026-12-01")[0]
        self.assertEqual(set(l), {"ad_id", "campaign_id", "spend", "impressions", "clicks", "ctr", "frequency",
                                  "actions", "date_start", "date_stop"})
        self.assertEqual(l["actions"][0]["action_type"], "purchase")
        self.assertRegex(l["spend"], r"^\d+\.\d\d$")
        self.assertEqual(l["frequency"], "1.20")
        self.assertIsInstance(l["impressions"], str)

    def test_gasto_passado_nao_diminui(self):
        self.avancar(30)
        a = {(l["ad_id"], l["date_start"]): float(l["spend"]) for l in self.todas_linhas("2026-12-01", "2026-12-01")}
        self.avancar(30)
        b = {(l["ad_id"], l["date_start"]): float(l["spend"]) for l in self.todas_linhas("2026-12-01", "2026-12-01")}
        self.assertEqual(a, b)

    def test_atraso_conversoes_meta_e_google(self):
        self.avancar(23)  # ainda dentro do dia 1 (so 60% visivel)
        def conv_meta():
            return sum(int(l["actions"][0]["value"]) for cli, conta in (("SIM-A", "act_SIM-META-A1"), ("SIM-B", "act_SIM-META-B1"))
                       for l in self.todas_linhas("2026-12-01", "2026-12-01", cli, conta))
        def conv_g():
            return sum(r["metrics"]["conversions"] for r in self.consulta_metricas("2026-12-01", "2026-12-01"))
        m0, g0 = conv_meta(), conv_g()
        self.avancar(1)  # virou o dia 2: 90% visivel, dia 1 completo
        m1, g1 = conv_meta(), conv_g()
        self.avancar(24)
        m2, g2 = conv_meta(), conv_g()
        self.avancar(24)
        m3, g3 = conv_meta(), conv_g()
        self.assertTrue(m0 <= m1 <= m2 and m2 == m3 and m2 > m0, (m0, m1, m2, m3))
        self.assertTrue(0 < g0 < g1 < g2 and g2 == g3, (g0, g1, g2, g3))
        self.assertAlmostEqual(g1 / g2, 0.9, places=2)
        self.assertIsInstance(m0, int)

    def test_conversao_atrasada_cenario(self):
        self.avancar(23)
        g0 = sum(r["metrics"]["conversions"] for r in self.consulta_metricas("2026-12-01", "2026-12-01"))
        self.cenario("conversao-atrasada")
        g0b = sum(r["metrics"]["conversions"] for r in self.consulta_metricas("2026-12-01", "2026-12-01"))
        self.assertAlmostEqual(g0b / g0, 0.1 / 0.6, places=2)
        self.avancar(49)  # 03/12 23:00: dia 1 completo e 100% atribuido
        g2 = sum(r["metrics"]["conversions"] for r in self.consulta_metricas("2026-12-01", "2026-12-01"))
        self.assertTrue(0.08 < g0b / g2 < 0.1, g0b / g2)

    def test_teto_estouro_meta(self):
        self.cenario("estouro-diario", alvo={"objeto_id": "SIM-MC-A-1", "fator": 1.5})
        self.avancar(10)
        l = self.todas_linhas("2026-12-01", "2026-12-01")
        c1 = sum(float(x["spend"]) for x in l if x["campaign_id"] == "SIM-MC-A-1")
        self.assertAlmostEqual(c1, 150.0, delta=0.1)
        self.ctl("DELETE", "/__cenario")
        self.cenario("estouro-diario", alvo={"objeto_id": "SIM-MC-A-1", "fator": 1.9})
        self.avancar(1)
        l = self.todas_linhas("2026-12-01", "2026-12-01")
        c1 = sum(float(x["spend"]) for x in l if x["campaign_id"] == "SIM-MC-A-1")
        self.assertAlmostEqual(c1, 175.0, delta=0.1)  # teto 1,75 x R$ 100
        self.cenario("estouro-diario", alvo={"objeto_id": "SIM-MC-A-1", "fator": 3.0})
        self.avancar(30)
        for dia in ("2026-12-01", "2026-12-02"):
            c1 = sum(float(x["spend"]) for x in self.todas_linhas(dia, dia) if x["campaign_id"] == "SIM-MC-A-1")
            self.assertLessEqual(c1, 175.2)

    def test_teto_estouro_google(self):
        self.cenario("estouro-diario", alvo={"objeto_id": "1001", "fator": 1.9})
        self.avancar(5)
        r = self.consulta_metricas("2026-12-01", "2026-12-01")
        c = [x for x in r if x["campaign"]["id"] == "1001"][0]
        self.assertAlmostEqual(int(c["metrics"]["costMicros"]) / 1e6, 95.0, delta=0.01)  # 1,9 x R$ 50
        self.cenario("estouro-diario", alvo={"objeto_id": "1002", "fator": 5})
        self.avancar(1)
        c = [x for x in self.consulta_metricas("2026-12-01", "2026-12-01") if x["campaign"]["id"] == "1002"][0]
        self.assertAlmostEqual(int(c["metrics"]["costMicros"]) / 1e6, 160.0, delta=0.01)  # teto 2,0 x R$ 80

    def test_gasto_normal_ate_1_2(self):
        self.avancar(24 * 5)
        est = self.ctl("GET", "/__estado")["clientes"]
        for cli in est.values():
            for c in cli["meta"]["campanhas"]:
                for v in c["gasto_por_dia"].values():
                    self.assertLessEqual(v, c["orcamento_centavos"] / 100 * 1.2 + 0.01)
            for c in cli["google"]["campanhas"]:
                for v in c["gasto_por_dia"].values():
                    self.assertLessEqual(v, c["orcamento_centavos"] / 100 * 1.2 + 0.01)

    def test_dados_velhos(self):
        self.avancar(30)  # 02/12 06:00
        self.assertEqual({l["date_start"] for l in self.todas_linhas("2026-12-01", "2026-12-02")}, {"2026-12-01", "2026-12-02"})
        self.cenario("dados-velhos", params={"plataforma": "meta"})
        self.assertEqual({l["date_start"] for l in self.todas_linhas("2026-12-01", "2026-12-02")}, {"2026-12-01"})
        # outra plataforma nao e afetada
        dias = {r["segments"]["date"] for r in self.consulta_metricas("2026-12-01", "2026-12-02")}
        self.assertEqual(dias, {"2026-12-01", "2026-12-02"})
        self.cenario("dados-velhos", params={"plataforma": "google"})
        dias = {r["segments"]["date"] for r in self.consulta_metricas("2026-12-01", "2026-12-02")}
        self.assertEqual(dias, {"2026-12-01"})

    def test_gasto_diminuiu(self):
        self.avancar(48)  # agora 03/12 00:00; ontem = 02/12
        base = self.gasto_dia(self.todas_linhas("2026-12-02", "2026-12-02"), "2026-12-02")
        self.cenario("gasto-diminuiu", params={"plataforma": "meta"})
        # leitura de dia que nao e o de ontem nao consome
        self.todas_linhas("2026-12-01", "2026-12-01")
        menor = self.gasto_dia(self.todas_linhas("2026-12-02", "2026-12-02"), "2026-12-02")
        self.assertAlmostEqual(menor, base * 0.7, delta=0.1)
        normal = self.gasto_dia(self.todas_linhas("2026-12-02", "2026-12-02"), "2026-12-02")
        self.assertAlmostEqual(normal, base, delta=0.001)
        # Google
        gb = sum(int(r["metrics"]["costMicros"]) for r in self.consulta_metricas("2026-12-02", "2026-12-02"))
        self.cenario("gasto-diminuiu", params={"plataforma": "google"})
        gm = sum(int(r["metrics"]["costMicros"]) for r in self.consulta_metricas("2026-12-02", "2026-12-02"))
        gn = sum(int(r["metrics"]["costMicros"]) for r in self.consulta_metricas("2026-12-02", "2026-12-02"))
        self.assertAlmostEqual(gm, gb * 0.7, delta=gb * 0.001)
        self.assertEqual(gn, gb)

    def test_pausa_lenta(self):
        self.avancar(24)
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1001", "status": "PAUSED"})
        self.avancar(6)
        antes = [r for r in self.consulta_metricas("2026-12-02", "2026-12-02") if r["campaign"]["id"] == "1001"]
        self.assertEqual(antes, [])
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1001", "status": "ENABLED"})
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1001", "status": "PAUSED"})
        self.cenario("pausa-lenta", params={"horas": 2})
        self.ctl("POST", "/__mexer", {"plataforma": "google", "objeto_id": "1002", "status": "PAUSED"})
        pega = lambda: int([x for x in self.consulta_metricas("2026-12-02", "2026-12-02")
                            if x["campaign"]["id"] == "1002"][0]["metrics"]["costMicros"]) / 1e6
        base = pega()
        self.avancar(6)
        custo = pega() - base  # gasto residual so nas 2 h simuladas apos a pausa
        self.assertTrue(0 < custo < 80 / 24 * 2 * 0.3 * 1.2 + 0.01, custo)  # so 2 h, residual


class TestGoogle(Base):
    Q_CAMP = ("SELECT campaign.id, campaign.name, campaign.status, campaign.campaign_budget, "
              "campaign_budget.amount_micros FROM campaign WHERE campaign.status != 'REMOVED'")

    def test_search_campanhas(self):
        st, cab, j = self.g({"query": "  " + self.Q_CAMP.replace(", ", ",\n   ") + " "})
        self.assertEqual(st, 200, j)
        self.assertEqual(cab["X-Simulado"], "1")
        r = j["results"]
        self.assertEqual(r[0]["campaign"], {"resourceName": "customers/SIM-G-A1/campaigns/1001", "id": "1001",
                                            "name": "SIMULADO Pesquisa 1", "status": "ENABLED",
                                            "campaignBudget": "customers/SIM-G-A1/campaignBudgets/2001"})
        self.assertEqual(r[0]["campaignBudget"]["amountMicros"], "50000000")
        self.assertEqual(r[1]["campaignBudget"]["amountMicros"], "80000000")
        self.assertIn("fieldMask", j)

    def test_search_campanha_uma(self):
        q = ("SELECT campaign.id, campaign.status, campaign.campaign_budget, campaign_budget.amount_micros "
             "FROM campaign WHERE campaign.id = 1002")
        r = self.g({"query": q})[2]["results"]
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["campaign"]["id"], r[0]["campaignBudget"]["amountMicros"]), ("1002", "80000000"))
        self.assertEqual(self.g({"query": q.replace("1002", "9999")})[2]["results"], [])

    def test_search_metricas_formato(self):
        self.avancar(24)
        r = self.consulta_metricas("2026-12-01", "2026-12-01")
        self.assertEqual(len(r), 2)
        m = r[0]["metrics"]
        self.assertIsInstance(m["costMicros"], str)
        self.assertIsInstance(m["impressions"], str)
        self.assertIsInstance(m["conversions"], float)
        self.assertEqual(r[0]["segments"]["date"], "2026-12-01")
        self.assertEqual(r[0]["campaign"]["resourceName"], "customers/SIM-G-A1/campaigns/1001")
        self.assertEqual(self.consulta_metricas("2026-12-02", "2026-12-09"), [])

    def test_consulta_desconhecida(self):
        st, _, j = self.g({"query": "SELECT x FROM y"})
        self.assertEqual((st, j["error"]["status"]), (400, "INVALID_ARGUMENT"))

    def test_mutate_status_e_orcamento(self):
        st, _, j = self.g({"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaigns/1001", "status": "PAUSED"},
                                           "updateMask": "status"}]}, rec="campaigns:mutate")
        self.assertEqual((st, j), (200, {"results": [{"resourceName": "customers/SIM-G-A1/campaigns/1001"}]}))
        st, _, j = self.g({"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaignBudgets/2001",
                                                      "amountMicros": "61230000"}, "updateMask": "amount_micros"}]},
                          rec="campaignBudgets:mutate")
        self.assertEqual(st, 200)
        r = self.g({"query": self.Q_CAMP})[2]["results"]
        self.assertEqual((r[0]["campaign"]["status"], r[0]["campaignBudget"]["amountMicros"]), ("PAUSED", "61230000"))
        c = self.ctl("GET", "/__estado")["clientes"]["SIM-A"]["google"]["campanhas"][0]
        self.assertEqual(c["orcamento_centavos"], 6123)
        bad = {"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaigns/1001", "status": "REMOVED"}}]}
        self.assertEqual(self.g(bad, rec="campaigns:mutate")[0], 400)
        bad = {"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaigns/7777", "status": "PAUSED"}}]}
        self.assertEqual(self.g(bad, rec="campaigns:mutate")[0], 400)

    def test_isolamento_e_token(self):
        st, _, j = self.g({"query": self.Q_CAMP}, cli="SIM-A", cust="SIM-G-B1")
        self.assertEqual((st, j["error"]["status"]), (403, "PERMISSION_DENIED"))
        st, _, j = self.g({"operations": [{"update": {"resourceName": "customers/SIM-G-B1/campaigns/1101", "status": "PAUSED"}}]},
                          cli="SIM-A", cust="SIM-G-B1", rec="campaigns:mutate")
        self.assertEqual(st, 403)
        self.assertEqual(self.ctl("GET", "/__estado?cliente=SIM-B")["clientes"]["SIM-B"]["google"]["campanhas"][0]["status"], "ENABLED")
        st, _, j = self.req("POST", "/google/v22/customers/SIM-G-A1/googleAds:search", {"query": self.Q_CAMP},
                            cab={"Authorization": "Bearer lixo"})
        self.assertEqual((st, j["error"]["status"]), (401, "UNAUTHENTICATED"))
        self.assertEqual(self.g({"query": self.Q_CAMP}, cli="SIM-B", cust="SIM-G-B1")[0], 200)

    def test_paginacao_google(self):
        self.cenario("paginacao-longa", params={"tamanho": 1})
        st, _, j1 = self.g({"query": self.Q_CAMP})
        self.assertEqual((len(j1["results"]), "nextPageToken" in j1), (1, True))
        j2 = self.g({"query": self.Q_CAMP, "pageToken": j1["nextPageToken"]})[2]
        self.assertEqual(j2["results"][0]["campaign"]["id"], "1002")
        self.assertNotIn("nextPageToken", j2)


class TestCenarios(Base):
    def test_token_expirado_por_cliente(self):
        self.cenario("token-expirado", alvo={"cliente": "SIM-A"})
        self.assertEqual(self.meta("/act_SIM-META-A1")[2]["error"]["code"], 190)
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 401)
        self.assertEqual(self.meta("/act_SIM-META-B1", cli="SIM-B")[0], 200)
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP}, cli="SIM-B", cust="SIM-G-B1")[0], 200)

    def test_anuncio_rejeitado(self):
        self.cenario("anuncio-rejeitado", alvo={"objeto_id": "SIM-MA-A-2"})
        j = self.meta("/SIM-MA-A-2", fields="status,effective_status")[2]
        self.assertEqual(j["effective_status"], "DISAPPROVED")
        ads = self.meta("/act_SIM-META-A1/ads", fields="id,effective_status")[2]["data"]
        self.assertEqual([a["id"] for a in ads if a["effective_status"] == "DISAPPROVED"], ["SIM-MA-A-2"])
        st, _, e = self.meta_post("SIM-MA-A-2", {"status": "ACTIVE"})
        self.assertEqual((st, e["error"]["code"]), (400, 100))
        self.assertEqual(self.meta_post("SIM-MA-A-2", {"status": "PAUSED"})[0], 200)
        self.assertEqual(self.meta_post("SIM-MA-A-3", {"status": "ACTIVE"})[0], 200)
        # anuncio rejeitado nao gasta
        self.ctl("POST", "/__mexer", {"plataforma": "meta", "objeto_id": "SIM-MA-A-2", "status": "ACTIVE"})
        self.avancar(24)
        self.assertNotIn("SIM-MA-A-2", {l["ad_id"] for l in self.todas_linhas("2026-12-01", "2026-12-01")})

    def test_limite_frequencia_so_da_plataforma(self):
        self.cenario("limite-frequencia", params={"plataforma": "meta", "n": 3})
        for _ in range(3):
            st, cab, j = self.meta("/act_SIM-META-A1")
            self.assertEqual((st, j["error"]["code"]), (400, 80004))
            self.assertIn("X-Business-Use-Case-Usage", cab)
        self.assertEqual(self.meta("/act_SIM-META-A1")[0], 200)
        self.cenario("limite-frequencia", params={"plataforma": "google", "n": 1})
        self.assertEqual(self.meta("/act_SIM-META-A1")[0], 200)
        st, _, j = self.g({"query": TestGoogle.Q_CAMP})
        self.assertEqual((st, j["error"]["status"]), (429, "RESOURCE_EXHAUSTED"))
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 200)

    def test_limite_frequencia_atinge_escrita(self):
        self.cenario("limite-frequencia", params={"plataforma": "meta", "n": 1})
        self.assertEqual(self.meta_post("SIM-MC-A-1", {"status": "PAUSED"})[0], 400)
        self.assertEqual(self.meta("/SIM-MC-A-1", fields="status")[2]["status"], "ACTIVE")

    def test_erro_500(self):
        self.cenario("erro-500", params={"plataforma": "google", "n": 2})
        for _ in range(2):
            st, _, j = self.g({"query": TestGoogle.Q_CAMP})
            self.assertEqual((st, j["error"]["status"]), (500, "INTERNAL"))
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 200)
        self.cenario("erro-500", params={"plataforma": "meta", "n": 1})
        st, _, j = self.meta("/act_SIM-META-A1")
        self.assertEqual((st, j["error"]["code"], j["error"]["is_transient"]), (500, 1, True))

    def test_timeout_pos_escrita(self):
        self.cenario("timeout-pos-escrita", params={"plataforma": "meta", "n": 1})
        with self.assertRaises((urllib.error.URLError, ConnectionError, OSError)):
            self.meta_post("SIM-MC-A-1", {"status": "PAUSED"}, cab={"X-Idempotencia": "op-t1"})
        # a escrita FOI aplicada
        self.assertEqual(self.meta("/SIM-MC-A-1", fields="status")[2]["status"], "PAUSED")
        # so n=1: a seguinte responde normal
        st, _, j = self.meta_post("SIM-MC-A-1", {"status": "PAUSED"}, cab={"X-Idempotencia": "op-t1"})
        self.assertEqual((st, j), (200, {"success": True}))
        self.assertEqual(self.ctl("GET", "/__chamadas?op=op-t1"), {"total": 2})
        # leitura nao e escrita: nao consome
        self.cenario("timeout-pos-escrita", params={"plataforma": "google", "n": 1})
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 200)
        with self.assertRaises((urllib.error.URLError, ConnectionError, OSError)):
            self.g({"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaigns/1001", "status": "PAUSED"}}]},
                   rec="campaigns:mutate")
        c = self.ctl("GET", "/__estado")["clientes"]["SIM-A"]["google"]["campanhas"][0]
        self.assertEqual(c["status"], "PAUSED")

    def test_deriva(self):
        self.cenario("deriva", alvo={"plataforma": "meta", "objeto_id": "SIM-MC-A-1"},
                     params={"status": "PAUSED", "orcamento_centavos": 7777})
        self.assertEqual(self.ctl("GET", "/__estado")["ativas"]["SIM-A"], 4)
        self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 200)  # outra plataforma: nao dispara
        j = self.meta("/SIM-MC-A-1", fields="status,daily_budget")[2]
        self.assertEqual((j["status"], j["daily_budget"]), ("PAUSED", "7777"))

    def test_paginacao_longa_meta(self):
        self.avancar(24)
        self.cenario("paginacao-longa", params={"tamanho": 2})
        j = self.meta("/act_SIM-META-A1/ads", limit=100, fields="id")[2]
        self.assertEqual(len(j["data"]), 2)  # tamanho vence o limit
        vistos, paginas = [], 0
        while True:
            vistos += [a["id"] for a in j["data"]]
            paginas += 1
            if "next" not in j["paging"]:
                break
            j = self.req("GET", j["paging"]["next"].replace(self.url, ""))[2]
        self.assertEqual((paginas, len(vistos), len(set(vistos))), (3, 6, 6))
        self.assertEqual(len(self.meta("/act_SIM-META-A1/campaigns")[2]["data"]), 2)
        self.assertEqual(len(self.todas_linhas("2026-12-01", "2026-12-01")), 6)


class TestChamadas(Base):
    def test_idempotencia_e_filtros(self):
        self.assertEqual(self.ctl("GET", "/__chamadas?op=nada"), {"total": 0})
        for _ in range(3):
            self.meta_post("SIM-MC-A-1", {"status": "PAUSED"}, cab={"X-Idempotencia": "k1"})
        self.g({"operations": [{"update": {"resourceName": "customers/SIM-G-A1/campaigns/1001", "status": "PAUSED"}}]},
               rec="campaigns:mutate", cab={"X-Idempotencia": "k2"})
        self.meta("/act_SIM-META-A1")
        self.assertEqual(self.ctl("GET", "/__chamadas?op=k1"), {"total": 3})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=k2"), {"total": 1})
        r = self.ctl("GET", "/__chamadas?metodo=POST&plataforma=meta")
        self.assertEqual(r["total"], 3)
        self.assertTrue(all(c["metodo"] == "POST" and c["plataforma"] == "meta" for c in r["chamadas"]))
        self.assertEqual(self.ctl("GET", "/__chamadas?plataforma=google")["total"], 1)
        self.ctl("POST", "/__reset", {})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=k1"), {"total": 0})


class TestTelegram(Base):
    def test_enviar_clicar_receber(self):
        st, cab, j = self.req("POST", "/telegram/bot123:ABC/sendMessage",
                              {"chat_id": "42", "text": "oi", "reply_markup": {"inline_keyboard": [[{"text": "ok", "callback_data": "aprovar:1"}]]}})
        self.assertEqual(st, 200)
        self.assertEqual(cab["X-Simulado"], "1")
        self.assertEqual((j["ok"], j["result"]["message_id"], j["result"]["chat"]["id"]), (True, 1, 42))
        j = self.req("POST", "/telegram/bot123:ABC/sendMessage", {"chat_id": 42, "text": "dois"}, form=True)[2]
        self.assertEqual(j["result"]["message_id"], 2)
        env = self.ctl("GET", "/__telegram/enviadas")
        self.assertEqual((env["total"], env["enviadas"][1]["text"]), (2, "dois"))
        self.assertEqual(self.req("POST", "/telegram/bot1:A/sendMessage", {"text": "x"})[0], 400)
        self.assertEqual(self.ctl("POST", "/__telegram/clicar", {"callback_data": "aprovar:1", "de": 99})["update_id"], 1)
        ups = self.req("POST", "/telegram/bot123:ABC/getUpdates", {})[2]["result"]
        self.assertEqual(len(ups), 1)
        self.assertEqual((ups[0]["callback_query"]["data"], ups[0]["callback_query"]["from"]["id"]), ("aprovar:1", 99))
        self.assertEqual(len(self.req("GET", "/telegram/bot123:ABC/getUpdates")[2]["result"]), 1)
        self.assertEqual(self.req("GET", "/telegram/bot123:ABC/getUpdates?offset=2")[2]["result"], [])


def _roteiro(self):
    self.avancar(20)
    self.ctl("POST", "/__mexer", {"plataforma": "meta", "objeto_id": "SIM-MA-A-1", "status": "PAUSED"})
    self.cenario("estouro-diario", alvo={"objeto_id": "1002", "fator": 1.7})
    self.avancar(30)
    self.meta_post("SIM-MC-B-1", {"daily_budget": "20000"}, cli="SIM-B")
    self.avancar(15)


class TestDeterminismoPersistencia(Base):
    roteiro = _roteiro

    def test_determinismo_mesma_semente(self):
        self.roteiro()
        a = self.ctl("GET", "/__estado")
        outro = TestDeterminismoPersistencia("roteiro")
        outro.abrir(semente=42)
        try:
            outro.roteiro()
            b = outro.ctl("GET", "/__estado")
            self.assertEqual(a, b)
            linhas_a = self.todas_linhas("2026-12-01", "2026-12-03")
            self.assertEqual(linhas_a, outro.todas_linhas("2026-12-01", "2026-12-03"))
        finally:
            outro.fechar()
        # semente diferente muda os dados
        self.ctl("POST", "/__reset", {"semente": 43})
        self.roteiro()
        self.assertNotEqual(a["clientes"]["SIM-A"]["meta"]["anuncios"][1]["gasto_por_dia"],
                            self.ctl("GET", "/__estado")["clientes"]["SIM-A"]["meta"]["anuncios"][1]["gasto_por_dia"])

    def test_persistencia_reinicio(self):
        self.fechar()
        with tempfile.TemporaryDirectory() as pasta:
            arq = os.path.join(pasta, "estado.json")
            self.abrir(estado=arq)
            self.roteiro()
            self.cenario("limite-frequencia", params={"plataforma": "google", "n": 5})
            self.req("POST", "/telegram/bot1:A/sendMessage", {"chat_id": 1, "text": "x"})
            self.meta_post("SIM-MC-A-2", {"status": "PAUSED"}, cab={"X-Idempotencia": "persist"})
            antes = self.ctl("GET", "/__estado")
            relogio = self.ctl("GET", "/__relogio")
            self.assertTrue(os.path.exists(arq))
            self.fechar()
            self.abrir(estado=arq, semente=999)  # a semente do arquivo vence
            self.assertEqual(self.ctl("GET", "/__estado"), antes)
            self.assertEqual(self.ctl("GET", "/__relogio"), relogio)
            self.assertEqual(self.ctl("GET", "/__chamadas?op=persist"), {"total": 1})
            self.assertEqual(self.ctl("GET", "/__telegram/enviadas")["total"], 1)
            self.assertEqual(self.g({"query": TestGoogle.Q_CAMP})[0], 429)  # cenario sobreviveu
            self.avancar(1)  # e continua gerando dados coerentes
            self.assertEqual(self.ctl("GET", "/__relogio")["agora"], "2026-12-03T18:00:00-03:00")


if __name__ == "__main__":
    unittest.main()
