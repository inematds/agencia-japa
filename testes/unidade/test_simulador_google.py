"""Contrato v1.4 (Google: termos, palavras, regioes, negativas, lances) provado por HTTP."""
import os
import tempfile
import unittest

from testes.contrato.test_simulador import Base

CUST = {"SIM-A": "SIM-G-A1", "SIM-B": "SIM-G-B1"}
JAN = "WHERE segments.date BETWEEN '{a}' AND '{b}'"
Q_DIA = ("SELECT campaign.id, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, "
         "metrics.conversions FROM campaign " + JAN)
Q_TERMOS = ("SELECT campaign.id, ad_group.id, search_term_view.search_term, segments.keyword.ad_group_criterion, "
            "segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions "
            "FROM search_term_view " + JAN)
Q_PAL = ("SELECT campaign.id, ad_group.id, ad_group_criterion.criterion_id, segments.date, metrics.cost_micros, "
         "metrics.impressions, metrics.clicks, metrics.conversions FROM keyword_view " + JAN)
Q_REG = ("SELECT campaign.id, segments.geo_target_region, segments.date, metrics.cost_micros, "
         "metrics.impressions, metrics.clicks, metrics.conversions FROM geographic_view " + JAN)
Q_LANCE = ("SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, ad_group_criterion.keyword.text, "
           "ad_group_criterion.keyword.match_type, ad_group_criterion.negative, ad_group_criterion.status, "
           "ad_group_criterion.cpc_bid_micros FROM ad_group_criterion")
Q_PALAVRAS = ("SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, "
              "ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, "
              "ad_group_criterion.negative, ad_group_criterion.status FROM ad_group_criterion")
NUNCA = ("grátis", "como fazer", "curso de")


class Goo(Base):
    def gm(self, rec, create, cli="SIM-A", cab=None):
        return self.g({"operations": [{"create": create}]}, cli, CUST[cli], f"{rec}:mutate", cab)

    def gok(self, rec, create, cli="SIM-A"):
        st, _, j = self.gm(rec, create, cli)
        self.assertEqual(st, 200, j)
        return j["results"][0]["resourceName"]

    def upd(self, rn, campo, valor, mask=None, cli="SIM-A", cab=None):
        mask = mask or {"status": "status", "cpcBidMicros": "cpc_bid_micros"}[campo]
        return self.g({"operations": [{"update": {"resourceName": rn, campo: valor}, "updateMask": mask}]},
                      cli, CUST[cli], "adGroupCriteria:mutate", cab)

    def upd_ok(self, rn, campo, valor, **kw):
        st, _, j = self.upd(rn, campo, valor, **kw)
        self.assertEqual(st, 200, j)
        return j

    def cadeia(self, cli="SIM-A", micros="300000000", kws=(("sapato", "BROAD"),), geos=()):
        orc = self.gok("campaignBudgets", {"name": "O", "amountMicros": micros, "deliveryMethod": "STANDARD",
                                           "explicitlyShared": False}, cli)
        camp = self.gok("campaigns", {
            "name": "GC", "status": "ENABLED", "advertisingChannelType": "SEARCH", "campaignBudget": orc,
            "manualCpc": {}, "networkSettings": {"targetGoogleSearch": True, "targetSearchNetwork": False,
                                                 "targetContentNetwork": False}}, cli)
        grp = self.gok("adGroups", {"name": "G", "campaign": camp, "status": "ENABLED",
                                    "type": "SEARCH_STANDARD"}, cli)
        self.gok("adGroupAds", {"adGroup": grp, "status": "ENABLED", "ad": {
            "finalUrls": ["https://x.com"], "responsiveSearchAd": {
                "headlines": [{"text": f"h{i}"} for i in range(3)],
                "descriptions": [{"text": "d1"}, {"text": "d2"}]}}}, cli)
        pals = [self.gok("adGroupCriteria", {"adGroup": grp, "status": "ENABLED", "negative": False,
                                             "keyword": {"text": t, "matchType": m}}, cli) for t, m in kws]
        for geo in geos:
            self.gok("campaignCriteria", {"campaign": camp, "location": {"geoTargetConstant": geo}}, cli)
        return {"camp": camp, "cid": camp.split("/")[-1], "grp": grp, "gid": grp.split("/")[-1], "pals": pals}

    def neg_camp(self, camp, texto, match="EXACT", cli="SIM-A"):
        return self.gok("campaignCriteria", {"campaign": camp, "negative": True,
                                             "keyword": {"text": texto, "matchType": match}}, cli)

    def neg_grupo(self, grp, texto, match="EXACT", cli="SIM-A"):
        return self.gok("adGroupCriteria", {"adGroup": grp, "status": "ENABLED", "negative": True,
                                            "keyword": {"text": texto, "matchType": match}}, cli)

    def busca(self, q, cli="SIM-A", a="2026-12-01", b="2026-12-30", codigo=200):
        st, _, j = self.g({"query": q.format(a=a, b=b) if "{a}" in q else q}, cli, CUST[cli])
        self.assertEqual(st, codigo, j)
        return j["results"] if st == 200 else j

    def de(self, linhas, cid):
        return [l for l in linhas if l["campaign"]["id"] == cid]

    def dia(self):
        return self.ctl("GET", "/__relogio")["dia"]

    def estado(self, cli="SIM-A"):
        return self.ctl("GET", f"/__estado?cliente={cli}")["clientes"][cli]

    def soma(self, linhas, *chaves):
        out = {}
        for l in linhas:
            k = tuple(l[c] if c in l else l["segments"]["date"] for c in chaves)
            out.setdefault(l["segments"]["date"], [0, 0, 0, 0.0])
            m = l["metrics"]
            s = out[l["segments"]["date"]]
            s[0] += int(m["costMicros"])
            s[1] += int(m["impressions"])
            s[2] += int(m["clicks"])
            s[3] += m["conversions"]
        return out

    def fecha(self, cid, linhas):
        """Soma por dia das linhas == metricas_dia da campanha."""
        base = {l["segments"]["date"]: l["metrics"] for l in self.de(self.busca(Q_DIA), cid)}
        so = self.soma(self.de(linhas, cid))
        self.assertEqual(set(so), set(base))
        for dia, (c, i, k, v) in so.items():
            self.assertEqual(c, int(base[dia]["costMicros"]), dia)
            self.assertEqual(i, int(base[dia]["impressions"]), dia)
            self.assertEqual(k, int(base[dia]["clicks"]), dia)
            self.assertAlmostEqual(v, base[dia]["conversions"], delta=0.01)


class TestFormato(Goo):
    def setUp(self):
        super().setUp()
        self.c = self.cadeia(kws=(("sapato", "BROAD"), ("bota", "EXACT")))
        self.avancar(24 * 3)

    def test_termos(self):
        linhas = self.de(self.busca(Q_TERMOS), self.c["cid"])
        self.assertTrue(linhas)
        l = linhas[0]
        self.assertEqual(set(l), {"campaign", "adGroup", "searchTermView", "segments", "metrics"})
        self.assertEqual(l["campaign"], {"id": self.c["cid"]})
        self.assertEqual(l["adGroup"], {"id": self.c["gid"]})
        self.assertEqual(set(l["searchTermView"]), {"searchTerm"})
        self.assertEqual(set(l["segments"]), {"date", "keyword"})
        self.assertIn(l["segments"]["keyword"]["adGroupCriterion"], self.c["pals"])
        self.assertEqual(set(l["metrics"]), {"costMicros", "impressions", "clicks", "conversions"})
        for c in ("costMicros", "impressions", "clicks"):
            self.assertIsInstance(l["metrics"][c], str)
        self.assertIsInstance(l["metrics"]["conversions"], float)
        for l in linhas:
            self.assertTrue(int(l["metrics"]["costMicros"]) > 0 or int(l["metrics"]["clicks"]) > 0
                            or int(l["metrics"]["impressions"]) > 0)

    def test_palavras_metricas(self):
        linhas = self.de(self.busca(Q_PAL), self.c["cid"])
        self.assertTrue(linhas)
        l = linhas[0]
        self.assertEqual(set(l), {"campaign", "adGroup", "adGroupCriterion", "segments", "metrics"})
        self.assertEqual(set(l["adGroupCriterion"]), {"resourceName", "criterionId"})
        self.assertIn(l["adGroupCriterion"]["resourceName"], self.c["pals"])
        self.assertEqual(l["adGroupCriterion"]["resourceName"].split("~")[-1], l["adGroupCriterion"]["criterionId"])
        self.assertEqual(set(l["segments"]), {"date"})
        self.assertEqual(len({x["adGroupCriterion"]["criterionId"] for x in linhas}), 2)

    def test_regioes(self):
        linhas = self.de(self.busca(Q_REG), self.c["cid"])
        l = linhas[0]
        self.assertEqual(set(l), {"campaign", "segments", "metrics"})
        self.assertEqual(set(l["segments"]), {"geoTargetRegion", "date"})
        self.assertEqual({x["segments"]["geoTargetRegion"] for x in linhas},
                         {"geoTargetConstants/1001773", "geoTargetConstants/1001566", "geoTargetConstants/2076"})

    def test_palavras_lance(self):
        linhas = self.busca(Q_LANCE)
        self.assertEqual(len(linhas), 2)
        for l in linhas:
            self.assertNotIn("cpcBidMicros", l["adGroupCriterion"])
        base = self.busca(Q_PALAVRAS)
        self.assertEqual([{k: v for k, v in l["adGroupCriterion"].items()} for l in linhas],
                         [l["adGroupCriterion"] for l in base])

    def test_paginacao(self):
        st, _, j = self.g({"query": Q_TERMOS.format(a="2026-12-01", b="2026-12-30"), "pageSize": 5},
                          "SIM-A", CUST["SIM-A"])
        self.assertEqual(st, 200)
        self.assertEqual(len(j["results"]), 5)
        self.assertIn("nextPageToken", j)

    def test_exact_gera_um_termo(self):
        termos = {l["searchTermView"]["searchTerm"] for l in self.de(self.busca(Q_TERMOS), self.c["cid"])
                  if l["segments"]["keyword"]["adGroupCriterion"] == self.c["pals"][1]}
        self.assertEqual(termos, {"bota"})
        todos = {l["searchTermView"]["searchTerm"] for l in self.de(self.busca(Q_TERMOS), self.c["cid"])
                 if l["segments"]["keyword"]["adGroupCriterion"] == self.c["pals"][0]}
        self.assertEqual(todos, {"sapato", "sapato preço", "sapato perto de mim", "sapato grátis",
                                 "como fazer sapato", "curso de sapato"})

    def test_nunca_converte(self):
        linhas = self.de(self.busca(Q_TERMOS), self.c["cid"])
        ruins = [l for l in linhas if any(n in l["searchTermView"]["searchTerm"] for n in NUNCA)]
        self.assertTrue(ruins)
        self.assertTrue(all(l["metrics"]["conversions"] == 0 for l in ruins))
        self.assertGreater(sum(l["metrics"]["conversions"] for l in linhas), 0)

    def test_semeada_ausente(self):
        for q in (Q_TERMOS, Q_PAL, Q_REG):
            ids = {l["campaign"]["id"] for l in self.busca(q)}
            self.assertEqual(ids, {self.c["cid"]})

    def test_fechamento(self):
        for q in (Q_TERMOS, Q_PAL, Q_REG):
            self.fecha(self.c["cid"], self.busca(q))

    def test_fechamento_dois_clientes_isolados(self):
        b = self.cadeia("SIM-B")
        self.avancar(24)
        ids = {l["campaign"]["id"] for l in self.busca(Q_TERMOS, "SIM-A")}
        self.assertEqual(ids, {self.c["cid"]})
        ids_b = {l["campaign"]["id"] for l in self.busca(Q_TERMOS, "SIM-B")}
        self.assertEqual(ids_b, {b["cid"]})
        # consulta do cliente A na conta do B -> sem permissao
        st, _, j = self.g({"query": Q_TERMOS.format(a="2026-12-01", b="2026-12-30")}, "SIM-A", CUST["SIM-B"])
        self.assertEqual(st, 403, j)

    def test_intervalo_e_dia_corrente(self):
        a = self.dia()
        linhas = self.busca(Q_TERMOS, a=a, b=a)
        self.assertTrue(all(l["segments"]["date"] == a for l in linhas))
        self.assertEqual(self.busca(Q_TERMOS, a="2026-11-01", b="2026-11-30"), [])

    def test_determinismo(self):
        antes = self.busca(Q_TERMOS), self.busca(Q_PAL), self.busca(Q_REG)
        self.fechar()
        self.abrir(semente=42)
        self.cadeia(kws=(("sapato", "BROAD"), ("bota", "EXACT")))
        self.avancar(24 * 3)
        self.assertEqual((self.busca(Q_TERMOS), self.busca(Q_PAL), self.busca(Q_REG)), antes)


class TestRegioes(Goo):
    def test_brasil_45_20_35(self):
        c = self.cadeia(geos=("geoTargetConstants/2076",))
        self.avancar(24 * 5)
        tot = {}
        for l in self.de(self.busca(Q_REG), c["cid"]):
            g = l["segments"]["geoTargetRegion"]
            tot[g] = tot.get(g, 0) + int(l["metrics"]["costMicros"])
        s = sum(tot.values())
        self.assertAlmostEqual(tot["geoTargetConstants/1001773"] / s, 0.45, delta=0.05)
        self.assertAlmostEqual(tot["geoTargetConstants/1001566"] / s, 0.20, delta=0.04)
        self.assertAlmostEqual(tot["geoTargetConstants/2076"] / s, 0.35, delta=0.05)
        self.fecha(c["cid"], self.busca(Q_REG))

    def test_so_estados_divide_igual(self):
        c = self.cadeia(geos=("geoTargetConstants/1001773", "geoTargetConstants/1001566"))
        self.avancar(24 * 5)
        linhas = self.de(self.busca(Q_REG), c["cid"])
        self.assertEqual({l["segments"]["geoTargetRegion"] for l in linhas},
                         {"geoTargetConstants/1001773", "geoTargetConstants/1001566"})
        tot = {}
        for l in linhas:
            g = l["segments"]["geoTargetRegion"]
            tot[g] = tot.get(g, 0) + int(l["metrics"]["costMicros"])
        a, b = tot.values()
        self.assertAlmostEqual(a / (a + b), 0.5, delta=0.05)
        self.fecha(c["cid"], self.busca(Q_REG))


class TestNegativas(Goo):
    def comeca(self, **kw):
        c = self.cadeia(**kw)
        self.avancar(24 * 2 + 6)  # dias 01 e 02 inteiros e 6 h do dia 03
        return c

    def termos(self, c, a=None, b=None):
        q = self.busca(Q_TERMOS, a=a or "2026-12-01", b=b or "2026-12-30")
        out = {}
        for l in self.de(q, c["cid"]):
            out.setdefault(l["segments"]["date"], set()).add(l["searchTermView"]["searchTerm"])
        return out

    def test_vale_so_de_d_mais_1_sem_mudar_passado(self):
        c = self.comeca()
        antes = self.busca(Q_TERMOS)
        hoje = self.dia()
        self.neg_camp(c["camp"], "sapato grátis")
        self.avancar(6)  # ainda no mesmo dia
        mesmo = self.termos(c)
        self.assertIn("sapato grátis", mesmo[hoje])  # no dia da criacao ainda aparece
        self.avancar(24)
        depois = self.termos(c)
        amanha = self.dia()
        self.assertNotIn("sapato grátis", depois[amanha])
        self.assertIn("sapato", depois[amanha])
        # dias passados (antes da criacao) identicos
        def sem_conv(ls):  # conversoes amadurecem com o tempo (v1); o resto nao muda
            return [{**l, "metrics": {k: v for k, v in l["metrics"].items() if k != "conversions"}}
                    for l in ls if l["segments"]["date"] < hoje]
        self.assertEqual(sem_conv(self.busca(Q_TERMOS)), sem_conv(antes))
        self.fecha(c["cid"], self.busca(Q_TERMOS))

    def test_exata_acento_e_maiuscula(self):
        c = self.comeca()
        self.neg_camp(c["camp"], "SAPATO GRATIS", "EXACT")
        self.avancar(24)
        t = self.termos(c)[self.dia()]
        self.assertNotIn("sapato grátis", t)
        self.assertIn("sapato", t)  # exata nao pega o termo inteiro "sapato"
        self.assertIn("sapato preço", t)

    def test_frase(self):
        c = self.comeca()
        self.neg_camp(c["camp"], "Perto DE", "PHRASE")
        self.neg_camp(c["camp"], "fazer sapato", "PHRASE")  # "como fazer sapato" tem a frase
        self.avancar(24)
        t = self.termos(c)[self.dia()]
        self.assertNotIn("sapato perto de mim", t)
        self.assertNotIn("como fazer sapato", t)
        self.assertIn("sapato preço", t)

    def test_frase_exige_ordem(self):
        c = self.comeca()
        self.neg_camp(c["camp"], "sapato como", "PHRASE")  # nenhum termo tem "sapato como" na ordem
        self.avancar(24)
        t = self.termos(c)[self.dia()]
        self.assertIn("como fazer sapato", t)

    def test_ampla_qualquer_ordem_e_palavra_inteira(self):
        c = self.comeca()
        self.neg_camp(c["camp"], "sapato fazer", "BROAD")  # pega "como fazer sapato"
        self.neg_camp(c["camp"], "preco sapat", "BROAD")  # "sapat" nao e palavra inteira: nao pega
        self.avancar(24)
        t = self.termos(c)[self.dia()]
        self.assertNotIn("como fazer sapato", t)
        self.assertIn("sapato preço", t)
        self.assertIn("sapato", t)

    def test_negativa_de_grupo(self):
        c = self.comeca()
        self.neg_grupo(c["grp"], "curso", "BROAD")
        self.avancar(24)
        t = self.termos(c)[self.dia()]
        self.assertNotIn("curso de sapato", t)

    def test_negativa_de_grupo_nao_afeta_outro_grupo(self):
        c = self.comeca()
        g2 = self.gok("adGroups", {"name": "G2", "campaign": c["camp"], "status": "ENABLED",
                                   "type": "SEARCH_STANDARD"})
        self.gok("adGroupCriteria", {"adGroup": g2, "status": "ENABLED", "negative": False,
                                     "keyword": {"text": "bota", "matchType": "BROAD"}})
        self.neg_grupo(c["grp"], "preço", "BROAD")
        self.avancar(24)
        linhas = [l for l in self.de(self.busca(Q_TERMOS), c["cid"]) if l["segments"]["date"] == self.dia()]
        g1 = {l["searchTermView"]["searchTerm"] for l in linhas if l["adGroup"]["id"] == c["gid"]}
        outro = {l["searchTermView"]["searchTerm"] for l in linhas if l["adGroup"]["id"] == g2.split("/")[-1]}
        self.assertNotIn("sapato preço", g1)
        self.assertIn("bota preço", outro)

    def test_todos_bloqueados_vira_outros(self):
        c = self.comeca(kws=(("sapato", "BROAD"), ("bota", "BROAD")))
        self.neg_camp(c["camp"], "sapato", "BROAD")
        self.neg_camp(c["camp"], "bota", "BROAD")
        self.avancar(24)
        dia = self.dia()
        termos = [l for l in self.de(self.busca(Q_TERMOS), c["cid"]) if l["segments"]["date"] == dia]
        self.assertEqual([l["searchTermView"]["searchTerm"] for l in termos], ["(outros)"])
        o = termos[0]
        self.assertEqual(o["metrics"]["conversions"], 0)
        self.assertNotIn("keyword", o["segments"])
        self.assertGreater(int(o["metrics"]["costMicros"]), 0)
        base = [l for l in self.de(self.busca(Q_DIA), c["cid"]) if l["segments"]["date"] == dia][0]
        self.assertEqual(o["metrics"]["costMicros"], base["metrics"]["costMicros"])
        # palavras_metricas: tudo para a palavra de menor criterionId
        pm = [l for l in self.de(self.busca(Q_PAL), c["cid"]) if l["segments"]["date"] == dia]
        self.assertEqual(len(pm), 1)
        self.assertEqual(pm[0]["adGroupCriterion"]["resourceName"], c["pals"][0])
        self.assertEqual(pm[0]["metrics"]["costMicros"], base["metrics"]["costMicros"])

    def test_pausar_palavra(self):
        c = self.comeca(kws=(("sapato", "BROAD"), ("bota", "BROAD")))
        hoje = self.dia()
        self.upd_ok(c["pals"][1], "status", "PAUSED")
        # no dia do pedido a palavra ainda aparece (vale de D+1)
        self.avancar(6)
        mesmo = {l["adGroupCriterion"]["resourceName"] for l in self.de(self.busca(Q_PAL), c["cid"])
                 if l["segments"]["date"] == hoje}
        self.assertEqual(mesmo, set(c["pals"]))
        self.avancar(24)
        amanha = self.dia()
        ids = {l["adGroupCriterion"]["resourceName"] for l in self.de(self.busca(Q_PAL), c["cid"])
               if l["segments"]["date"] == amanha}
        self.assertEqual(ids, {c["pals"][0]})
        # reativar vale de D+1 tambem
        self.upd_ok(c["pals"][1], "status", "ENABLED")
        self.avancar(24)
        ids = {l["adGroupCriterion"]["resourceName"] for l in self.de(self.busca(Q_PAL), c["cid"])
               if l["segments"]["date"] == self.dia()}
        self.assertEqual(ids, set(c["pals"]))
        self.fecha(c["cid"], self.busca(Q_PAL))
        self.fecha(c["cid"], self.busca(Q_TERMOS))

    def test_pausar_unica_palavra_para_gasto(self):
        c = self.comeca()
        self.upd_ok(c["pals"][0], "status", "PAUSED")
        hoje = self.dia()
        self.avancar(24 * 2)
        dias = {l["segments"]["date"] for l in self.de(self.busca(Q_DIA), c["cid"])}
        self.assertEqual(max(dias), hoje)  # sem palavra ativa nao ha gasto (v1.2), na hora
        self.assertIn(hoje, {l["segments"]["date"] for l in self.de(self.busca(Q_TERMOS), c["cid"])})

    def test_fechamento_com_negativas(self):
        c = self.comeca()
        self.neg_camp(c["camp"], "sapato grátis")
        self.neg_camp(c["camp"], "curso", "BROAD")
        self.avancar(24 * 3)
        for q in (Q_TERMOS, Q_PAL):
            lin = self.busca(q)
            base = {l["segments"]["date"]: l["metrics"] for l in self.de(self.busca(Q_DIA), c["cid"])}
            so = self.soma(self.de(lin, c["cid"]))
            for dia, (cs, im, ck, _) in so.items():
                self.assertEqual(cs, int(base[dia]["costMicros"]))
                self.assertEqual(im, int(base[dia]["impressions"]))
                self.assertEqual(ck, int(base[dia]["clicks"]))


class TestLance(Goo):
    def setUp(self):
        super().setUp()
        self.c = self.cadeia()
        self.pal = self.c["pals"][0]

    def lance(self):
        return [l for l in self.busca(Q_LANCE) if l["adGroupCriterion"]["resourceName"] == self.pal][0]

    def test_define_e_le_lance(self):
        j = self.upd_ok(self.pal, "cpcBidMicros", "1500000")
        self.assertEqual(j, {"results": [{"resourceName": self.pal}]})
        self.assertEqual(self.lance()["adGroupCriterion"]["cpcBidMicros"], "1500000")
        cr = [x for x in self.estado()["google"]["criterios"] if x["tipo"] == "palavra"][0]
        self.assertEqual((cr["status"], cr["lance_centavos"]), ("ENABLED", 150))

    def test_estado_sem_lance(self):
        cr = [x for x in self.estado()["google"]["criterios"] if x["tipo"] == "palavra"][0]
        self.assertIsNone(cr["lance_centavos"])

    def test_lance_nao_muda_gasto(self):
        self.avancar(24 * 2)
        antes = self.busca(Q_DIA)
        self.fechar()
        self.abrir()
        c = self.cadeia()
        self.upd_ok(c["pals"][0], "cpcBidMicros", "9000000")
        self.avancar(24 * 2)
        self.assertEqual(self.busca(Q_DIA), antes)

    def test_status_no_estado(self):
        self.upd_ok(self.pal, "status", "PAUSED")
        cr = [x for x in self.estado()["google"]["criterios"] if x["tipo"] == "palavra"][0]
        self.assertEqual(cr["status"], "PAUSED")
        self.assertEqual([l for l in self.busca(Q_PALAVRAS)][0]["adGroupCriterion"]["status"], "PAUSED")

    def test_erros_de_validacao(self):
        def inv(rn=None, campo="status", valor="PAUSED", mask=None, cli="SIM-A", extra=None):
            u = {"resourceName": rn or self.pal, campo: valor}
            u.update(extra or {})
            st, _, j = self.g({"operations": [{"update": u, "updateMask": mask or "status"}]}, cli,
                              CUST[cli], "adGroupCriteria:mutate")
            self.assertEqual((st, j["error"]["status"]), (400, "INVALID_ARGUMENT"), j)
        gid, kid = self.pal.split("/")[-1].split("~")
        inv(rn=f"customers/SIM-G-A1/adGroupCriteria/{gid}~99999")           # inexistente
        inv(rn="customers/SIM-G-B1/adGroupCriteria/" + f"{gid}~{kid}")        # de outro cliente
        inv(valor="REMOVED")                                                  # valor invalido
        inv(mask="cpc_bid_micros")                                            # mascara errada
        inv(campo="cpcBidMicros", valor="9999", mask="cpc_bid_micros")        # abaixo do minimo
        inv(campo="cpcBidMicros", valor="abc", mask="cpc_bid_micros")
        inv(campo="cpcBidMicros", valor="2000000", mask="status")             # mascara de outro campo
        inv(extra={"cpcBidMicros": "2000000"})                                # dois campos
        # negativo nao aceita update
        neg = self.neg_grupo(self.c["grp"], "x")
        inv(rn=neg)

    def test_outro_cliente_nao_mexe(self):
        b = self.cadeia("SIM-B")
        st, _, j = self.upd(b["pals"][0], "status", "PAUSED", cli="SIM-A")  # conta A, criterio de B
        self.assertEqual(st, 400, j)
        st, _, j = self.g({"operations": [{"update": {"resourceName": self.pal, "status": "PAUSED"},
                                           "updateMask": "status"}]}, "SIM-B", CUST["SIM-A"],
                          "adGroupCriteria:mutate")                         # token B na conta de A
        self.assertEqual(st, 403, j)
        self.assertEqual(self.busca(Q_PALAVRAS)[0]["adGroupCriterion"]["status"], "ENABLED")

    def test_atomico_e_nao_mistura(self):
        gid, kid = self.pal.split("/")[-1].split("~")
        ops = [{"update": {"resourceName": self.pal, "status": "PAUSED"}, "updateMask": "status"},
               {"update": {"resourceName": f"customers/SIM-G-A1/adGroupCriteria/{gid}~99999", "status": "PAUSED"},
                "updateMask": "status"}]
        st, _, j = self.g({"operations": ops}, "SIM-A", CUST["SIM-A"], "adGroupCriteria:mutate")
        self.assertEqual(st, 400, j)
        self.assertEqual(self.busca(Q_PALAVRAS)[0]["adGroupCriterion"]["status"], "ENABLED")
        mix = [{"create": {"adGroup": self.c["grp"], "status": "ENABLED", "negative": False,
                           "keyword": {"text": "z", "matchType": "EXACT"}}}, ops[0]]
        n = len(self.busca(Q_PALAVRAS))
        st, _, j = self.g({"operations": mix}, "SIM-A", CUST["SIM-A"], "adGroupCriteria:mutate")
        self.assertEqual(st, 400, j)
        self.assertEqual(len(self.busca(Q_PALAVRAS)), n)

    def test_palavra_inexistente(self):
        st, _, j = self.upd("customers/SIM-G-A1/adGroupCriteria/3050~5050", "status", "PAUSED")
        self.assertEqual(st, 400, j)

    def test_idempotencia_contada(self):
        for _ in range(2):
            self.upd_ok(self.pal, "cpcBidMicros", "2000000", cab={"X-Idempotencia": "op-lance-1"})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=op-lance-1")["total"], 2)

    def test_cenarios_da_v1_valem_no_update(self):
        self.cenario("erro-recurso", params={"plataforma": "google", "recurso": "adGroupCriteria", "n": 1})
        st, _, j = self.upd(self.pal, "status", "PAUSED")
        self.assertEqual(st, 500, j)
        self.assertEqual(self.busca(Q_PALAVRAS)[0]["adGroupCriterion"]["status"], "ENABLED")
        self.upd_ok(self.pal, "status", "PAUSED")
        self.cenario("timeout-pos-escrita", params={"plataforma": "google", "n": 1})
        with self.assertRaises(Exception):
            self._timeout_upd()
        self.assertEqual(self.busca(Q_PALAVRAS)[0]["adGroupCriterion"]["status"], "ENABLED")
        self.cenario("limite-frequencia", params={"plataforma": "google", "n": 1})
        st, _, j = self.upd(self.pal, "status", "PAUSED")
        self.assertEqual(st, 429, j)

    def _timeout_upd(self):
        self.req("POST", "/google/v22/customers/SIM-G-A1/adGroupCriteria:mutate", {"operations": [{"update": {
                "resourceName": self.pal, "status": "ENABLED"}, "updateMask": "status"}]},
            cab={"Authorization": "Bearer SIMTOKEN-SIM-A"}, timeout=3)


class TestCenarios(Goo):
    def test_termo_ruim(self):
        c = self.cadeia(kws=(("sapato", "BROAD"), ("bota", "EXACT"), ("tenis", "PHRASE")))
        self.avancar(24)
        ini = self.dia()
        self.cenario("termo-ruim", params={"cliente": "SIM-A", "termo": "usado"})
        self.avancar(24 * 2)
        linhas = self.de(self.busca(Q_TERMOS), c["cid"])
        ruins = [l for l in linhas if l["searchTermView"]["searchTerm"].endswith(" usado")]
        self.assertEqual({l["searchTermView"]["searchTerm"] for l in ruins}, {"sapato usado", "tenis usado"})
        self.assertTrue(all(l["segments"]["date"] >= ini for l in ruins))
        self.assertTrue(all(l["metrics"]["conversions"] == 0 for l in ruins))
        self.assertGreater(sum(int(l["metrics"]["costMicros"]) for l in ruins), 0)
        for q in (Q_TERMOS, Q_PAL):
            self.fecha(c["cid"], self.busca(q))

    def test_termo_ruim_com_negativa(self):
        c = self.cadeia()
        self.cenario("termo-ruim", params={"cliente": "SIM-A", "termo": "usado"})
        self.neg_camp(c["camp"], "usado", "BROAD")
        self.avancar(24 * 2)
        t = {l["searchTermView"]["searchTerm"] for l in self.de(self.busca(Q_TERMOS), c["cid"])
             if l["segments"]["date"] > "2026-12-01"}
        self.assertFalse(any(x.endswith("usado") for x in t))

    def test_termo_ruim_so_do_cliente(self):
        a, b = self.cadeia("SIM-A"), self.cadeia("SIM-B")
        self.cenario("termo-ruim", params={"cliente": "SIM-A", "termo": "usado"})
        self.avancar(24)
        self.assertTrue(any(l["searchTermView"]["searchTerm"].endswith("usado")
                            for l in self.busca(Q_TERMOS, "SIM-A")))
        self.assertFalse(any(l["searchTermView"]["searchTerm"].endswith("usado")
                             for l in self.busca(Q_TERMOS, "SIM-B")))
        self.assertTrue(a and b)

    def test_armar_invalidos(self):
        for corpo in ({"nome": "termo-ruim", "params": {"cliente": "SIM-A"}},
                      {"nome": "termo-ruim", "params": {"termo": "x"}},
                      {"nome": "termo-ruim", "params": {"cliente": "SIM-Z", "termo": "x"}},
                      {"nome": "sem-termos", "params": {}}):
            st, _, j = self.req("POST", "/__cenario", corpo)
            self.assertEqual(st, 400, corpo)

    def test_sem_termos(self):
        c = self.cadeia()
        b = self.cadeia("SIM-B")
        self.avancar(24)
        self.cenario("sem-termos", params={"cliente": "SIM-A"})
        for _ in range(2):  # transitorio persistente enquanto armado
            err = self.busca(Q_TERMOS, codigo=500)
            self.assertEqual(err["error"]["status"], "INTERNAL")
        self.assertTrue(self.busca(Q_PAL))
        self.assertTrue(self.busca(Q_REG))
        self.assertTrue(self.busca(Q_DIA))
        self.assertTrue(self.busca(Q_TERMOS, "SIM-B"))
        self.req("DELETE", "/__cenario")
        self.assertTrue(self.busca(Q_TERMOS))
        self.assertTrue(c and b)


class TestPersistencia(Goo):
    def test_recarga_e_estados_antigos(self):
        self.fechar()
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "e.json")
            self.abrir(estado=arq)
            c = self.cadeia(kws=(("sapato", "BROAD"), ("bota", "BROAD")))
            self.avancar(24 * 2)
            self.neg_camp(c["camp"], "sapato grátis")
            self.upd_ok(c["pals"][1], "status", "PAUSED")
            self.upd_ok(c["pals"][0], "cpcBidMicros", "2500000")
            self.cenario("termo-ruim", params={"cliente": "SIM-A", "termo": "usado"})
            self.avancar(24)
            antes = (self.busca(Q_TERMOS), self.busca(Q_PAL), self.busca(Q_REG), self.busca(Q_LANCE),
                     self.ctl("GET", "/__estado"))
            self.fechar()
            self.abrir(estado=arq)
            self.assertEqual((self.busca(Q_TERMOS), self.busca(Q_PAL), self.busca(Q_REG), self.busca(Q_LANCE),
                              self.ctl("GET", "/__estado")), antes)
            self.fechar()
            # estado antigo: sem as chaves novas das palavras
            import json
            with open(arq, encoding="utf-8") as f:
                m = json.load(f)
            for cli in m["clientes"].values():
                for k in cli["google"].get("palavras", []):
                    k.pop("hist", None)
                    k.pop("cpc_micros", None)
            with open(arq, "w", encoding="utf-8") as f:
                json.dump(m, f)
            self.abrir(estado=arq)
            self.assertTrue(self.busca(Q_TERMOS))
            self.assertTrue(self.busca(Q_LANCE))
            self.upd_ok(c["pals"][0], "cpcBidMicros", "3000000")
            self.upd_ok(c["pals"][0], "status", "PAUSED")
            self.avancar(24)
            self.fecha(c["cid"], self.busca(Q_TERMOS))

    def test_reset_limpa(self):
        c = self.cadeia()
        self.avancar(24)
        self.ctl("POST", "/__reset", {})
        self.assertEqual(self.busca(Q_TERMOS), [])
        self.assertEqual(len(self.busca(Q_LANCE)), 0)
        c2 = self.cadeia()
        self.assertEqual(c2["cid"], c["cid"])  # ids recomecam
        self.assertEqual(self.estado()["google"]["criterios"][0]["lance_centavos"], None)


if __name__ == "__main__":
    unittest.main()
