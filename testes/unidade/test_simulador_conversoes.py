"""Contrato v1.3 (conversoes, loja simulada, envio de conversoes, pagina) provado por HTTP."""
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request

from testes.contrato.test_simulador import Base

V = "/meta/v24.0"
CONTA = "act_SIM-META-A1"
Q_VALOR = ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.conversions, "
           "metrics.conversions_value FROM campaign WHERE segments.date BETWEEN '{a}' AND '{b}'")
Q_DIA = ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, "
         "metrics.conversions FROM campaign WHERE segments.date BETWEEN '{a}' AND '{b}'")
ACAO = "customers/SIM-G-A1/conversionActions/9001"


class Loja(Base):
    def grande(self, dias=6):
        """Orcamentos altos (amostra grande) e relogio adiante."""
        for oid, plat in (("SIM-MC-A-1", "meta"), ("SIM-MC-A-2", "meta"), ("1001", "google"), ("1002", "google")):
            self.ctl("POST", "/__mexer", {"plataforma": plat, "objeto_id": oid, "orcamento_centavos": 600000})
        self.avancar(24 * dias)

    def pedidos(self, cli="SIM-A", token=None, **q):
        qs = "&".join(f"{k}={v}" for k, v in q.items())
        return self.req("GET", f"/loja/{cli}/pedidos" + (f"?{qs}" if qs else ""),
                        cab={"Authorization": f"Bearer {token or 'SIMLOJA-' + cli}"})

    def lista(self, cli="SIM-A", **q):
        st, _, j = self.pedidos(cli, **q)
        self.assertEqual(st, 200, j)
        return j["pedidos"]

    def ins(self, a, b, fields, level="campaign", cli="SIM-A"):
        tr = json.dumps({"since": a, "until": b})
        st, _, j = self.meta(f"/{CONTA}/insights", cli, level=level, time_increment="1", time_range=tr,
                             fields=fields, limit=100)
        self.assertEqual(st, 200, j)
        return j["data"]

    def gsearch(self, q, a="2026-12-01", b="2026-12-30"):
        st, _, j = self.g({"query": q.format(a=a, b=b)})
        self.assertEqual(st, 200, j)
        return j["results"]

    def evento(self, eid, valor=149.0, antes=0, **kw):
        ev = {"event_name": "Purchase", "event_time": self.epoch() - antes, "event_id": eid,
              "action_source": "website", "custom_data": {"value": valor, "currency": "BRL", "order_id": eid}}
        ev.update(kw)
        return ev

    def epoch(self):
        from datetime import datetime
        return int(datetime.fromisoformat(self.ctl("GET", "/__relogio")["agora"]).timestamp())

    def capi(self, eventos, cli="SIM-A", pixel="SIM-PIXEL-A", cab=None):
        return self.req("POST", f"{V}/{pixel}/events",
                        {"data": json.dumps(eventos), "access_token": f"SIMTOKEN-{cli}"}, form=True, cab=cab)

    def conv_g(self, oid, valor=149.0, gclid="gclid-0a1b2c3d", cli="SIM-A", **kw):
        c = {"gclid": gclid, "conversionAction": ACAO, "conversionDateTime": "2026-12-01 10:00:00-03:00",
             "conversionValue": valor, "currencyCode": "BRL", "orderId": oid}
        c.update(kw)
        return c

    def upload(self, convs, parcial=True, cli="SIM-A", cust="SIM-G-A1", cab=None):
        return self.req("POST", f"/google/v22/customers/{cust}:uploadClickConversions",
                        {"conversions": convs, "partialFailure": parcial},
                        cab=dict(cab or {}, Authorization=f"Bearer SIMTOKEN-{cli}"))

    def estado(self, cli="SIM-A"):
        return self.ctl("GET", f"/__estado?cliente={cli}")["clientes"][cli]

    # ---------------------------------------------------------------- a loja
    def test_pedidos_nascem_das_conversoes_com_proporcoes(self):
        self.grande(6)
        ps = self.lista()
        pag = [p for p in ps if p["utm_source"]]
        self.assertGreater(len(pag), 400)
        v = [p["valor_centavos"] for p in ps]
        self.assertTrue(set(v) <= {11900, 14900, 23900})
        for preco, peso in ((11900, .3), (14900, .5), (23900, .2)):
            self.assertAlmostEqual(v.count(preco) / len(v), peso, delta=0.06)
        st = [p["status"] for p in ps]
        self.assertAlmostEqual(st.count("pago") / len(st), 0.94, delta=0.04)  # devolvidos recentes ainda "pago"
        self.assertAlmostEqual(st.count("cancelado") / len(st), 0.06, delta=0.04)
        cons = [p["consentimento"] for p in ps]
        self.assertAlmostEqual(sum(cons) / len(cons), 0.80, delta=0.06)
        self.assertTrue(any(p["email_sha256"] is None for p in ps))
        self.assertTrue(all(len(p["email_sha256"]) == 64 for p in ps if p["email_sha256"]))
        self.assertEqual([p["criado_em"] for p in ps], sorted(p["criado_em"] for p in ps))
        self.assertTrue(all(p["criado_em"].endswith("-03:00") for p in ps))
        self.assertEqual(len({p["id"] for p in ps}), len(ps))
        self.assertTrue(all(p["id"].startswith("SIM-P-A-") for p in ps))

    def test_utm_e_clique_id(self):
        self.grande(3)
        ps = self.lista()
        camps_meta = {"SIM-MC-A-1", "SIM-MC-A-2"}
        for p in ps:
            if p["utm_source"] == "meta":
                self.assertIn(p["utm_campaign"], camps_meta)
                self.assertRegex(p["clique_id"], r"^fbclid-[0-9a-f]{8}$")
            elif p["utm_source"] == "google":
                self.assertIn(p["utm_campaign"], {"1001", "1002"})
                self.assertRegex(p["clique_id"], r"^gclid-[0-9a-f]{8}$")
            else:
                self.assertIsNone(p["utm_campaign"])
                self.assertIsNone(p["clique_id"])
        self.assertEqual({p["utm_source"] for p in ps}, {"meta", "google", None})

    def test_pedidos_numero_coerente_com_conversoes_da_v1(self):
        self.grande(4)
        ps = self.lista()
        por_camp = {}
        for p in ps:
            if p["utm_source"] == "meta":
                por_camp[(p["utm_campaign"], p["criado_em"][:10])] = por_camp.get((p["utm_campaign"], p["criado_em"][:10]), 0) + 1
        for l in self.ins("2026-12-01", "2026-12-04", "campaign_id,actions"):
            n = por_camp.get((l["campaign_id"], l["date_start"]), 0)
            self.assertGreaterEqual(n, int(l["actions"][0]["value"]))

    def test_organicos_sem_utm_zero_a_tres_por_dia(self):
        self.avancar(24 * 10)
        ps = self.lista()
        org = [p for p in ps if p["utm_source"] is None]
        dias = {}
        for p in org:
            dias[p["criado_em"][:10]] = dias.get(p["criado_em"][:10], 0) + 1
        self.assertTrue(org and max(dias.values()) <= 3)
        self.assertTrue(all(p["clique_id"] is None and p["utm_campaign"] is None for p in org))
        self.assertGreaterEqual(len(dias), 5)

    def test_devolucao_apos_tres_dias(self):
        self.grande(2)
        ps = self.lista()
        self.assertEqual([p for p in ps if p["status"] == "devolvido"], [])
        self.avancar(24 * 6)
        ps2 = {p["id"]: p for p in self.lista()}
        dev = [p for p in ps2.values() if p["status"] == "devolvido"]
        self.assertTrue(dev)
        # um pedido devolvido so aparece como devolvido depois de 3 dias do criado_em
        from datetime import datetime, timedelta
        agora = datetime.fromisoformat(self.ctl("GET", "/__relogio")["agora"])
        for p in dev:
            self.assertGreaterEqual(agora - datetime.fromisoformat(p["criado_em"]), timedelta(days=3))
            antigo = [q for q in ps if q["id"] == p["id"]]
            if antigo:
                self.assertEqual(antigo[0]["status"], "pago")  # 2 dias depois ainda aparecia como pago

    def test_filtro_de_datas_e_validacao(self):
        self.avancar(24 * 5)
        dia = self.lista(desde="2026-12-02", ate="2026-12-02")
        self.assertTrue(all(p["criado_em"].startswith("2026-12-02") for p in dia))
        self.assertEqual(self.pedidos(desde="lixo")[0], 400)

    def test_isolamento_de_token(self):
        self.avancar(48)
        self.assertEqual(self.pedidos("SIM-A", token="SIMLOJA-SIM-B")[0:1], (403,))
        st, _, j = self.pedidos("SIM-A", token="SIMLOJA-SIM-B")
        self.assertEqual(j, {"erro": "sem-permissao"})
        self.assertEqual(self.req("GET", "/loja/SIM-A/pedidos")[0], 401)
        self.assertEqual(self.pedidos("SIM-A", token="SIMTOKEN-SIM-A")[0], 401)
        self.assertEqual(self.pedidos("SIM-B")[0], 200)
        self.assertEqual(self.req("GET", "/loja/SIM-Z/pedidos")[0], 404)

    def test_pagina(self):
        for _ in range(2):
            with urllib.request.urlopen(self.url + "/loja/SIM-A/pagina") as r:
                corpo = r.read().decode()
                self.assertEqual(r.status, 200)
                self.assertTrue(r.headers["Content-Type"].startswith("text/html"))
                self.assertIn("<!-- SIMULADO pixel SIM-PIXEL-A -->", corpo)
                self.assertTrue(300 <= int(r.headers["X-Tempo-Ms"]) <= 900)
                self.assertEqual(r.headers["X-Simulado"], "1")
        with urllib.request.urlopen(self.url + "/loja/SIM-B/pagina") as r:
            self.assertIn("SIM-PIXEL-B", r.read().decode())

    # ---------------------------------------------------------------- valores nas plataformas
    def test_action_values_com_atraso_e_so_quando_pedido(self):
        self.grande(3)
        sem = self.ins("2026-12-01", "2026-12-03", "campaign_id,actions")
        self.assertTrue(all("action_values" not in l for l in sem))
        todos = self.req("GET", f"{V}/{CONTA}/insights?access_token=SIMTOKEN-SIM-A&level=campaign&time_range="
                         + urllib.parse.quote(json.dumps({"since": "2026-12-01", "until": "2026-12-03"})))[2]["data"]
        self.assertTrue(all("action_values" not in l for l in todos))
        com = self.ins("2026-12-01", "2026-12-03", "campaign_id,actions,action_values")
        self.assertTrue(all(l["action_values"][0]["action_type"] == "purchase" for l in com))
        self.assertEqual([l["actions"] for l in com], [l["actions"] for l in sem])  # contagem v1 intacta
        ontem = {l["campaign_id"]: float(l["action_values"][0]["value"]) for l in com if l["date_start"] == "2026-12-03"}
        self.avancar(24)  # o numero de um dia passado SOBE (atraso 60/30/10)
        depois = {l["campaign_id"]: float(l["action_values"][0]["value"])
                  for l in self.ins("2026-12-01", "2026-12-03", "campaign_id,action_values") if l["date_start"] == "2026-12-03"}
        for k, v in ontem.items():
            self.assertGreaterEqual(depois[k], v)
        self.assertTrue(any(depois[k] > ontem[k] for k in ontem))

    def test_visualizacao_so_nos_campos_novos(self):
        self.grande(5)
        self.avancar(72)  # atribuicao completa
        ads = self.ins("2026-12-01", "2026-12-05", "ad_id,campaign_id,actions,action_values", level="ad")
        pedidos = self.lista()
        n_v1 = sum(int(l["actions"][0]["value"]) for l in ads)
        valor_rep = sum(float(l["action_values"][0]["value"]) for l in ads)
        # valor "verdadeiro" dos pedidos meta dos dias 1..5
        verd = sum(p["valor_centavos"] for p in pedidos if p["utm_source"] == "meta" and "2026-12-01" <= p["criado_em"][:10] <= "2026-12-05") / 100
        self.assertGreater(n_v1, 300)
        self.assertGreater(valor_rep, verd * 0.98)         # ao menos o verdadeiro (com 1,15x)
        self.assertLess(valor_rep / verd, 1.25)
        self.assertGreater(valor_rep / verd, 1.05)
        # por linha: nunca abaixo do valor dos pedidos atribuidos
        for l in ads:
            if int(l["actions"][0]["value"]) == 0:
                self.assertEqual(l["action_values"][0]["value"], "0.00")
            else:
                self.assertGreaterEqual(float(l["action_values"][0]["value"]), 119.0)

    def test_google_conversions_value_e_consulta_nova(self):
        self.grande(4)
        antes = {(r["campaign"]["id"], r["segments"]["date"]): r["metrics"]
                 for r in self.gsearch(Q_VALOR, b="2026-12-04")}
        v1 = {(r["campaign"]["id"], r["segments"]["date"]): r["metrics"]
              for r in self.gsearch(Q_DIA, b="2026-12-04")}
        self.assertEqual(set(antes), set(v1))
        for k, m in antes.items():
            self.assertEqual(m["conversions"], v1[k]["conversions"])  # sem visualizacao (1,0x)
            self.assertEqual(set(m), {"costMicros", "conversions", "conversionsValue"})
            self.assertIsInstance(m["conversionsValue"], float)
        self.assertTrue(all("conversionsValue" not in m for m in v1.values()))
        self.assertGreater(sum(m["conversionsValue"] for m in antes.values()), 1000)
        # com atraso: o valor de um dia passado sobe
        dia1 = {k: m["conversionsValue"] for k, m in antes.items() if k[1] == "2026-12-04"}
        self.avancar(48)
        depois = {(r["campaign"]["id"], r["segments"]["date"]): r["metrics"]["conversionsValue"]
                  for r in self.gsearch(Q_VALOR, b="2026-12-04")}
        for k, v in dia1.items():
            self.assertGreater(depois[k], v)
        # metricas_dia aceita tambem o campo novo
        q = Q_DIA.replace("metrics.conversions FROM", "metrics.conversions, metrics.conversions_value FROM")
        r = self.gsearch(q, b="2026-12-04")
        self.assertIn("conversionsValue", r[0]["metrics"])
        self.assertIn("impressions", r[0]["metrics"])

    def test_meta_levanta_com_atribuicao_inflada(self):
        self.grande(5)
        self.avancar(72)
        base = self.ins("2026-12-01", "2026-12-05", "campaign_id,actions,action_values")
        self.cenario("atribuicao-inflada", params={"plataforma": "meta", "fator": 2.0})
        inf = self.ins("2026-12-01", "2026-12-05", "campaign_id,actions,action_values")
        self.assertEqual([l["actions"] for l in inf], [l["actions"] for l in base])  # v1 nao muda
        s0 = sum(float(l["action_values"][0]["value"]) for l in base)
        s1 = sum(float(l["action_values"][0]["value"]) for l in inf)
        self.assertAlmostEqual(s1 / s0, 2.0 / 1.15, delta=0.15)
        # Google inflado: fator exato nos campos novos, v1 intacto
        g0 = {(r["campaign"]["id"], r["segments"]["date"]): r["metrics"]["conversionsValue"]
              for r in self.gsearch(Q_VALOR, b="2026-12-05")}
        self.cenario("atribuicao-inflada", params={"plataforma": "google", "fator": 1.5})
        g1 = {(r["campaign"]["id"], r["segments"]["date"]): r["metrics"]["conversionsValue"]
              for r in self.gsearch(Q_VALOR, b="2026-12-05")}
        for k, v in g0.items():
            self.assertAlmostEqual(g1[k], v * 1.5, delta=0.02)
        v1 = self.gsearch(Q_DIA, b="2026-12-05")
        self.ctl("DELETE", "/__cenario")
        self.assertEqual(v1, self.gsearch(Q_DIA, b="2026-12-05"))

    def test_pixel_parado(self):
        self.grande(2)
        antes = self.ins("2026-12-01", "2026-12-02", "campaign_id,actions,action_values")
        self.assertTrue(any(int(l["actions"][0]["value"]) > 0 for l in antes))
        n0 = len(self.lista())
        self.cenario("pixel-parado", params={"cliente": "SIM-A"})
        self.avancar(48)
        novos = self.ins("2026-12-03", "2026-12-04", "campaign_id,actions,action_values")
        self.assertTrue(novos)
        for l in novos:
            self.assertEqual(l["actions"][0]["value"], "0")
            self.assertEqual(l["action_values"][0]["value"], "0.00")
        self.assertGreater(len(self.lista()), n0)  # a loja continua vendendo
        # outro cliente nao e afetado
        st, _, j = self.meta("/act_SIM-META-B1/insights", "SIM-B", level="campaign", fields="campaign_id,actions",
                             time_range=json.dumps({"since": "2026-12-03", "until": "2026-12-04"}))
        self.assertEqual(st, 200)
        self.assertTrue(any(int(l["actions"][0]["value"]) > 0 for l in j["data"]))

    def test_cenarios_da_loja(self):
        self.avancar(48)
        self.cenario("pedidos-fora", params={"cliente": "SIM-A"})
        self.assertEqual(self.pedidos()[0], 503)
        self.assertEqual(self.pedidos("SIM-B")[0], 200)
        self.cenario("pagina-fora", params={"cliente": "SIM-A"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.url + "/loja/SIM-A/pagina")
        self.assertEqual(cm.exception.code, 503)
        with urllib.request.urlopen(self.url + "/loja/SIM-B/pagina") as r:
            self.assertEqual(r.status, 200)
        self.ctl("DELETE", "/__cenario")
        self.assertEqual(self.pedidos()[0], 200)
        self.cenario("pagina-lenta", params={"cliente": "SIM-A", "ms": 6000})
        with urllib.request.urlopen(self.url + "/loja/SIM-A/pagina") as r:
            self.assertEqual(r.headers["X-Tempo-Ms"], "6000")
        with urllib.request.urlopen(self.url + "/loja/SIM-B/pagina") as r:
            self.assertLessEqual(int(r.headers["X-Tempo-Ms"]), 900)
        for nome in ("pagina-fora", "pagina-lenta", "pixel-parado", "pedidos-fora"):
            self.assertEqual(self.req("POST", "/__cenario", {"nome": nome})[0], 400)
        self.assertEqual(self.req("POST", "/__cenario", {"nome": "atribuicao-inflada", "params": {"fator": 2}})[0], 400)
        nomes = [c["nome"] for c in self.ctl("GET", "/__estado")["cenarios"]]
        self.assertIn("pagina-lenta", nomes)

    # ---------------------------------------------------------------- envio: Meta CAPI
    def test_capi_dedup_por_event_id_em_48h(self):
        st, _, j = self.capi([self.evento("SIM-P-A-1"), self.evento("SIM-P-A-2")])
        self.assertEqual((st, j["events_received"]), (200, 2))
        self.assertTrue(j["fbtrace_id"].startswith("SIM"))
        self.capi([self.evento("SIM-P-A-1"), self.evento("SIM-P-A-3")])
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"], {"unicos": 3, "repetidos": 1})
        self.avancar(47)
        self.capi([self.evento("SIM-P-A-2")])
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"], {"unicos": 3, "repetidos": 2})
        self.avancar(2)  # 49 h depois do primeiro envio: o id volta a contar
        self.capi([self.evento("SIM-P-A-1")])
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"], {"unicos": 4, "repetidos": 2})
        # repetido dentro da mesma chamada
        self.capi([self.evento("SIM-X"), self.evento("SIM-X")])
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"], {"unicos": 5, "repetidos": 3})

    def test_capi_validacoes(self):
        def erro(evs, **kw):
            st, _, j = self.capi(evs, **kw)
            self.assertEqual((st, j["error"]["code"]), (400, 100), j)
        self.avancar(24 * 9)
        erro([self.evento("a", antes=8 * 86400)])
        self.assertEqual(self.capi([self.evento("a", antes=6 * 86400)])[0], 200)
        erro([self.evento("b", valor=-1)])
        erro([])
        erro([self.evento("c")] * 1001)
        st, _, j = self.capi([self.evento("d")], pixel="SIM-PIXEL-B")
        self.assertEqual((st, j["error"]["code"]), (400, 200))   # sem-permissao da Meta
        st, _, j = self.capi([self.evento("d")], pixel="SIM-PIXEL-Z")
        self.assertEqual((st, j["error"]["code"]), (400, 100))
        st, _, j = self.capi([self.evento("d")], cli="SIM-B", pixel="SIM-PIXEL-A")
        self.assertEqual((st, j["error"]["code"]), (400, 200))
        # nada foi aplicado nas chamadas invalidas (atomico)
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"]["unicos"], 1)
        st, _, j = self.capi([self.evento("e"), self.evento("f", valor=-5)])
        self.assertEqual(st, 400)
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"]["unicos"], 1)
        st, _, j = self.req("POST", f"{V}/SIM-PIXEL-A/events", {"data": "nao-json", "access_token": "SIMTOKEN-SIM-A"}, form=True)
        self.assertEqual(st, 400)

    def test_capi_idempotencia_contada(self):
        self.capi([self.evento("i1")], cab={"X-Idempotencia": "k1"})
        self.capi([self.evento("i1")], cab={"X-Idempotencia": "k1"})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=k1")["total"], 2)

    # ---------------------------------------------------------------- envio: Google
    def test_google_dedup_por_order_id_com_partial_failure(self):
        st, _, j = self.upload([self.conv_g("SIM-P-A-1"), self.conv_g("SIM-P-A-2", gclid="gclid-ffff0000")])
        self.assertEqual(st, 200, j)
        self.assertEqual(j["results"], [{"orderId": "SIM-P-A-1", "gclid": "gclid-0a1b2c3d"},
                                        {"orderId": "SIM-P-A-2", "gclid": "gclid-ffff0000"}])
        self.assertNotIn("partialFailureError", j)
        st, _, j = self.upload([self.conv_g("SIM-P-A-1"), self.conv_g("SIM-P-A-3")])
        self.assertEqual(st, 200)
        self.assertEqual(j["results"][0], {})
        self.assertEqual(j["results"][1]["orderId"], "SIM-P-A-3")
        pf = j["partialFailureError"]
        self.assertIn("DUPLICATE_ORDER_ID", pf["message"])
        self.assertEqual(pf["details"][0]["errors"][0]["location"]["fieldPathElements"][0]["index"], 0)
        # duplicado dentro da mesma chamada
        st, _, j = self.upload([self.conv_g("N1"), self.conv_g("N1")])
        self.assertEqual(j["results"][1], {})
        self.assertEqual(self.estado()["conversoes_recebidas"]["google"], {"unicos": 4, "duplicados": 2})
        # sem partialFailure, duplicado derruba a chamada inteira
        st, _, j = self.upload([self.conv_g("SIM-P-A-9"), self.conv_g("SIM-P-A-1")], parcial=False)
        self.assertEqual((st, j["error"]["status"]), (400, "INVALID_ARGUMENT"))
        self.assertEqual(self.estado()["conversoes_recebidas"]["google"], {"unicos": 4, "duplicados": 2})

    def test_google_validacoes(self):
        def erro(st_esp, convs, **kw):
            st, _, j = self.upload(convs, **kw)
            self.assertEqual(st, st_esp, j)
            return j
        erro(400, [self.conv_g("a", gclid="fbclid-1234")])
        erro(400, [self.conv_g("a", valor=-1)])
        erro(400, [self.conv_g("a", conversionDateTime="ontem")])
        erro(400, [self.conv_g("a", conversionAction="customers/SIM-G-B1/conversionActions/9001")])
        erro(400, [])
        erro(400, [self.conv_g("ok"), self.conv_g("b", valor=-3)])
        j = erro(403, [self.conv_g("a")], cust="SIM-G-B1")
        self.assertEqual(j["error"]["status"], "PERMISSION_DENIED")
        erro(403, [self.conv_g("a")], cli="SIM-B")
        self.assertEqual(self.estado()["conversoes_recebidas"]["google"], {"unicos": 0, "duplicados": 0})
        self.assertEqual(self.upload([self.conv_g("sem-valor", valor=None)])[0], 200)

    def test_google_idempotencia_contada(self):
        self.upload([self.conv_g("z1")], cab={"X-Idempotencia": "g1"})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=g1")["total"], 1)

    # ---------------------------------------------------------------- estado e persistencia
    def test_estado_chaves_novas(self):
        self.grande(2)
        e = self.estado()
        self.assertEqual(set(e["loja"]), {"pedidos", "pagos", "receita_paga_centavos"})
        ps = self.lista()
        self.assertEqual(e["loja"]["pedidos"], len(ps))
        pagos = [p for p in ps if p["status"] == "pago"]
        self.assertEqual(e["loja"]["pagos"], len(pagos))
        self.assertEqual(e["loja"]["receita_paga_centavos"], sum(p["valor_centavos"] for p in pagos))
        self.assertEqual(e["conversoes_recebidas"], {"meta": {"unicos": 0, "repetidos": 0},
                                                      "google": {"unicos": 0, "duplicados": 0}})
        self.assertIn("meta", e)
        self.assertIn("google", e)
        self.assertEqual(self.estado("SIM-B")["loja"]["pedidos"], len(self.lista("SIM-B")))

    def test_determinismo(self):
        self.avancar(24 * 3)
        a = self.lista()
        self.fechar()
        self.abrir()
        self.avancar(24 * 3)
        self.assertEqual(a, self.lista())

    def test_persistencia(self):
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "estado.json")
            self.fechar()
            self.abrir(estado=arq)
            self.avancar(24 * 4)
            self.capi([self.evento("p1"), self.evento("p1")])
            self.upload([self.conv_g("po1"), self.conv_g("po1")])
            antes = (self.lista(), self.estado())
            self.fechar()
            self.abrir(estado=arq)
            self.assertEqual((self.lista(), self.estado()), antes)
            # a deduplicacao continua valendo depois de recarregar
            self.capi([self.evento("p1")])
            self.upload([self.conv_g("po1")])
            c = self.estado()["conversoes_recebidas"]
            self.assertEqual(c, {"meta": {"unicos": 1, "repetidos": 2}, "google": {"unicos": 1, "duplicados": 2}})
            # pedidos novos continuam a numeracao
            n0 = len(self.lista())
            self.avancar(24)
            ids = [p["id"] for p in self.lista()]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertGreaterEqual(len(ids), n0)

    def test_avancar_em_passos_pequenos_gera_pedidos_sem_duplicar(self):
        for _ in range(48):
            self.avancar(1)
        ps = self.lista()
        self.assertEqual(len({p["id"] for p in ps}), len(ps))
        self.assertTrue(ps)
        agora = self.ctl("GET", "/__relogio")["agora"]
        self.assertTrue(all(p["criado_em"] <= agora for p in ps))

    def test_reset_zera_a_loja(self):
        self.avancar(48)
        self.capi([self.evento("r1")])
        self.ctl("POST", "/__reset", {"semente": 42, "clientes": ["SIM-A", "SIM-B"]})
        self.assertEqual(self.lista(), [])
        self.assertEqual(self.estado()["conversoes_recebidas"]["meta"]["unicos"], 0)


if __name__ == "__main__":
    unittest.main()
