"""Contrato v1.2 (criacao de campanhas) provado por HTTP contra o simulador."""
import base64
import json
import os
import tempfile
import unittest
import urllib.parse

from testes.contrato.test_simulador import Base

V = "/meta/v24.0"
CONTA = {"SIM-A": "act_SIM-META-A1", "SIM-B": "act_SIM-META-B1"}
CUST = {"SIM-A": "SIM-G-A1", "SIM-B": "SIM-G-B1"}
TARGET = {"geo_locations": {"countries": ["BR"]}, "age_min": 20, "age_max": 50}


class Cria(Base):
    # -- Meta
    def mpost(self, rec, corpo, cli="SIM-A", cab=None, conta=None):
        corpo = dict(corpo, access_token=f"SIMTOKEN-{cli}")
        return self.req("POST", f"{V}/{conta or CONTA[cli]}/{rec}", corpo, form=True, cab=cab)

    def campanha(self, cli="SIM-A", **kw):
        d = {"name": "C", "objective": "OUTCOME_SALES", "status": "ACTIVE", "special_ad_categories": "[]",
             "daily_budget": "10000"}
        d.update(kw)
        st, _, j = self.mpost("campaigns", d, cli)
        self.assertEqual(st, 200, j)
        return j["id"]

    def conjunto(self, camp, cli="SIM-A", **kw):
        d = {"name": "S", "campaign_id": camp, "status": "ACTIVE", "optimization_goal": "LINK_CLICKS",
             "billing_event": "IMPRESSIONS", "targeting": json.dumps(TARGET)}
        d.update(kw)
        st, _, j = self.mpost("adsets", d, cli)
        self.assertEqual(st, 200, j)
        return j["id"]

    def criativo(self, cli="SIM-A", **kw):
        s = sufixo = cli[4:]
        d = {"name": "K", "object_story_spec": json.dumps({"page_id": f"SIM-PAGE-{s}", "link_data": {
            "link": "https://x.com", "message": "m", "name": "t", "call_to_action": {"type": "SHOP_NOW"}}})}
        d.update(kw)
        st, _, j = self.mpost("adcreatives", d, cli)
        self.assertEqual(st, 200, j)
        return j["id"]

    def anuncio(self, conj, kid, cli="SIM-A", **kw):
        d = {"name": "A", "adset_id": conj, "creative": json.dumps({"creative_id": kid}), "status": "ACTIVE"}
        d.update(kw)
        st, _, j = self.mpost("ads", d, cli)
        self.assertEqual(st, 200, j)
        return j["id"]

    def cadeia_meta(self, cli="SIM-A", **kw):
        c = self.campanha(cli, **kw)
        s = self.conjunto(c, cli)
        a = self.anuncio(s, self.criativo(cli), cli)
        return c, s, a

    def invalido(self, rec, corpo, cli="SIM-A"):
        st, _, j = self.mpost(rec, corpo, cli)
        self.assertEqual((st, j["error"]["code"]), (400, 100), j)
        return j

    def estado(self, cli="SIM-A"):
        return self.ctl("GET", f"/__estado?cliente={cli}")["clientes"][cli]

    def gasto(self, eid, cli="SIM-A"):
        m = self.estado(cli)["meta"]
        for lista in (m["campanhas"], m["anuncios"]):
            for x in lista:
                if x["id"] == eid:
                    return sum(x["gasto_por_dia"].values())

    # -- Google
    def gm(self, rec, create, cli="SIM-A", cab=None, varios=None):
        ops = varios or [{"create": create}]
        return self.g({"operations": ops}, cli, CUST[cli], f"{rec}:mutate", cab)

    def gok(self, rec, create, cli="SIM-A"):
        st, _, j = self.gm(rec, create, cli)
        self.assertEqual(st, 200, j)
        return j["results"][0]["resourceName"]

    def orcamento(self, cli="SIM-A", micros="20000000"):
        return self.gok("campaignBudgets", {"name": "O", "amountMicros": micros, "deliveryMethod": "STANDARD",
                                            "explicitlyShared": False}, cli)

    def gcampanha(self, orc, cli="SIM-A", status="ENABLED", **kw):
        d = {"name": "GC", "status": status, "advertisingChannelType": "SEARCH", "campaignBudget": orc,
             "manualCpc": {}, "networkSettings": {"targetGoogleSearch": True, "targetSearchNetwork": False,
                                                  "targetContentNetwork": False}}
        d.update(kw)
        return self.gok("campaigns", d, cli)

    def grupo(self, camp, cli="SIM-A", status="ENABLED"):
        return self.gok("adGroups", {"name": "G", "campaign": camp, "status": status, "type": "SEARCH_STANDARD"}, cli)

    def ganuncio(self, grp, cli="SIM-A", status="ENABLED"):
        return self.gok("adGroupAds", {"adGroup": grp, "status": status, "ad": {
            "finalUrls": ["https://x.com"], "responsiveSearchAd": {
                "headlines": [{"text": f"h{i}"} for i in range(3)],
                "descriptions": [{"text": "d1"}, {"text": "d2"}]}}}, cli)

    def palavra(self, grp, cli="SIM-A", **kw):
        d = {"adGroup": grp, "status": "ENABLED", "keyword": {"text": "kw", "matchType": "EXACT"}, "negative": False}
        d.update(kw)
        return self.gok("adGroupCriteria", d, cli)

    def cadeia_google(self, cli="SIM-A", **kw):
        camp = self.gcampanha(self.orcamento(cli), cli, **kw)
        grp = self.grupo(camp, cli)
        self.ganuncio(grp, cli)
        self.palavra(grp, cli)
        return camp

    def busca(self, q, cli="SIM-A"):
        st, _, j = self.g({"query": q}, cli, CUST[cli])
        self.assertEqual(st, 200, j)
        return j["results"]

    def gasto_g(self, cid, cli="SIM-A"):
        for x in self.estado(cli)["google"]["campanhas"]:
            if x["id"] == cid:
                return sum(x["gasto_por_dia"].values())


class TestMeta(Cria):
    def test_cadeia_completa_e_ids(self):
        c = self.campanha()
        self.assertEqual(c, "SIM-MC-A-3")
        self.assertEqual(self.campanha(), "SIM-MC-A-4")
        s = self.conjunto(c)
        self.assertEqual(s, "SIM-MS-A-3")
        png = base64.b64encode(b"\x89PNGfake").decode()
        st, _, j = self.mpost("adimages", {"name": "foto", "bytes": png})
        self.assertEqual(st, 200)
        h = j["images"]["foto"]["hash"]
        self.assertRegex(h, r"^SIMHASH-[0-9a-f]{8}$")
        self.assertEqual(j["images"]["foto"]["url"], f"sim://imagem/{h}")
        spec = {"page_id": "SIM-PAGE-A", "link_data": {"link": "https://x.com", "message": "m", "name": "t",
                                                       "image_hash": h, "call_to_action": {"type": "LEARN_MORE"}}}
        k = self.criativo(object_story_spec=json.dumps(spec))
        self.assertEqual(k, "SIM-MK-A-1")
        a = self.anuncio(s, k)
        self.assertEqual(a, "SIM-MA-A-7")
        st, _, j = self.meta(f"/{a}", fields="id,effective_status,adset_id")
        self.assertEqual((st, j["effective_status"], j["adset_id"]), (200, "PENDING_REVIEW", s))
        for oid in (c, s, k):
            self.assertEqual(self.meta(f"/{oid}")[0], 200)
        e = self.estado()["meta"]
        self.assertEqual([x["id"] for x in e["conjuntos"]], [s])
        self.assertEqual([x["id"] for x in e["criativos"]], [k])
        self.assertEqual(e["imagens"], [h])

    def test_listas_incluem_criadas(self):
        c, s, a = self.cadeia_meta()
        _, _, j = self.meta(f"/{CONTA['SIM-A']}/campaigns", fields="id,name")
        self.assertIn(c, [x["id"] for x in j["data"]])
        _, _, j = self.meta(f"/{CONTA['SIM-A']}/ads", fields="id")
        self.assertIn(a, [x["id"] for x in j["data"]])
        _, _, j = self.meta(f"/{CONTA['SIM-A']}/adsets", fields="id,name,campaign_id,status,effective_status")
        self.assertEqual(j["data"][0], {"id": s, "name": "S", "campaign_id": c, "status": "ACTIVE",
                                        "effective_status": "ACTIVE"})
        _, _, j = self.meta(f"/{CONTA['SIM-A']}/adcreatives", fields="id,name", limit="1")
        self.assertEqual(j["data"], [{"id": "SIM-MK-A-1", "name": "K"}])

    def test_validacoes(self):
        base = {"name": "C", "objective": "OUTCOME_SALES", "status": "PAUSED", "special_ad_categories": "[]",
                "daily_budget": "10000"}
        for campo in base:
            d = dict(base)
            del d[campo]
            self.assertIn(campo, self.invalido("campaigns", d)["error"]["message"])
        self.invalido("campaigns", dict(base, objective="X"))
        self.invalido("campaigns", dict(base, status="DELETED"))
        self.invalido("campaigns", dict(base, daily_budget="499"))
        self.invalido("campaigns", dict(base, daily_budget="10.5"))
        self.invalido("campaigns", dict(base, name="x" * 401))
        c = self.campanha()
        s = {"name": "S", "campaign_id": c, "status": "PAUSED", "optimization_goal": "REACH",
             "billing_event": "IMPRESSIONS", "targeting": json.dumps(TARGET)}
        self.invalido("adsets", dict(s, campaign_id="SIM-MC-A-999"))
        self.invalido("adsets", dict(s, campaign_id="SIM-MC-A-1"))  # semeada nao ganha filhos
        self.invalido("adsets", dict(s, optimization_goal="X"))
        self.invalido("adsets", dict(s, billing_event="CLICKS"))
        self.invalido("adsets", dict(s, targeting=json.dumps(dict(TARGET, age_min=60, age_max=30))))
        self.invalido("adsets", dict(s, targeting=json.dumps(dict(TARGET, age_min=10))))
        self.invalido("adsets", dict(s, targeting="nao json"))
        cb = self.campanha("SIM-B")
        self.invalido("adsets", dict(s, campaign_id=cb))  # de outro cliente
        sid = self.conjunto(c)
        self.invalido("adimages", {"name": "x", "bytes": "%%%"})
        self.invalido("adimages", {"name": "x", "bytes": base64.b64encode(b"a" * (2 * 1024 * 1024 + 1)).decode()})
        spec = {"page_id": "SIM-PAGE-A", "link_data": {"link": "https://x.com", "message": "m", "name": "t",
                                                       "call_to_action": {"type": "SHOP_NOW"}}}

        def com(**ch):
            sp = json.loads(json.dumps(spec))
            for k, v in ch.items():
                (sp if k == "page_id" else sp["link_data"]).update({k: v})
            return {"name": "K", "object_story_spec": json.dumps(sp)}
        self.invalido("adcreatives", com(page_id="SIM-PAGE-B"))
        self.invalido("adcreatives", com(link="http://x.com"))
        self.invalido("adcreatives", com(image_hash="SIMHASH-00000000"))
        self.invalido("adcreatives", com(call_to_action={"type": "BUY"}))
        k = self.criativo()
        a = {"name": "A", "adset_id": sid, "creative": json.dumps({"creative_id": k}), "status": "PAUSED"}
        self.invalido("ads", dict(a, adset_id="SIM-MS-A-1"))
        self.invalido("ads", dict(a, creative=json.dumps({"creative_id": "SIM-MK-A-9"})))
        self.invalido("ads", dict(a, status="X"))
        kb = self.criativo("SIM-B")
        self.invalido("ads", dict(a, creative=json.dumps({"creative_id": kb})))
        # conta de outro cliente
        st, _, j = self.req("POST", f"{V}/{CONTA['SIM-B']}/campaigns", dict(base, access_token="SIMTOKEN-A"), form=True)
        self.assertEqual(j["error"]["code"], 200)

    def test_isolamento(self):
        c, s, a = self.cadeia_meta("SIM-A")
        self.assertEqual(self.meta(f"/{c}", "SIM-B")[2]["error"]["code"], 200)
        self.assertEqual(self.meta(f"/{CONTA['SIM-B']}/ads", "SIM-B")[2]["data"][0]["id"], "SIM-MA-B-1")
        self.assertEqual(self.campanha("SIM-B"), "SIM-MC-B-3")
        self.assertEqual(self.estado("SIM-B")["meta"]["conjuntos"], [])

    def test_revisao_e_gasto(self):
        c, s, a = self.cadeia_meta()
        self.avancar(1)
        self.assertEqual(self.meta(f"/{a}", fields="effective_status")[2]["effective_status"], "PENDING_REVIEW")
        self.assertEqual(self.estado()["meta"]["anuncios"][-1]["revisao"], "pendente")
        self.assertEqual(self.gasto(a), 0)
        self.avancar(1)
        self.assertEqual(self.meta(f"/{a}", fields="effective_status")[2]["effective_status"], "ACTIVE")
        self.assertEqual(self.estado()["meta"]["anuncios"][-1]["revisao"], "aprovado")
        self.avancar(24)
        g = self.gasto(a)
        self.assertGreater(g, 0)
        self.assertLessEqual(g, 100 * 1.75)  # budget 10000 centavos = R$ 100
        self.assertAlmostEqual(self.gasto(c), g, places=3)

    def test_gasto_exige_cadeia_ativa(self):
        c, s, a = self.cadeia_meta(status="PAUSED")
        pausada = c
        c2 = self.campanha()
        s2 = self.conjunto(c2, status="PAUSED")
        a2 = self.anuncio(s2, self.criativo())
        c3 = self.campanha()
        s3 = self.conjunto(c3)
        a3 = self.anuncio(s3, self.criativo(), status="PAUSED")
        self.avancar(30)
        for x in (pausada, c2, c3, a, a2, a3):
            self.assertEqual(self.gasto(x), 0, x)
        self.assertEqual(self.meta(f"/{a2}", fields="effective_status")[2]["effective_status"], "ADSET_PAUSED")
        self.assertEqual(self.meta(f"/{a}", fields="effective_status")[2]["effective_status"], "CAMPAIGN_PAUSED")
        # ativar a cadeia pausada passa a gastar
        self.assertEqual(self.meta_post(pausada, {"status": "ACTIVE"})[0], 200)
        self.assertEqual(self.meta_post(s2, {"status": "ACTIVE"})[0], 200)
        self.avancar(30)
        self.assertGreater(self.gasto(a), 0)
        self.assertGreater(self.gasto(a2), 0)
        self.assertEqual(self.gasto(a3), 0)

    def test_post_em_criadas(self):
        c, s, a = self.cadeia_meta()
        self.assertEqual(self.meta_post(c, {"daily_budget": "20000", "status": "PAUSED"})[0], 200)
        self.assertEqual(self.meta(f"/{c}", fields="daily_budget,status")[2]["daily_budget"], "20000")
        self.assertEqual(self.meta_post(s, {"status": "PAUSED"})[0], 200)
        self.assertEqual(self.meta(f"/{s}", fields="status")[2]["status"], "PAUSED")
        self.assertEqual(self.meta_post(s, {"daily_budget": "900"})[2]["error"]["code"], 100)
        self.assertEqual(self.meta_post(a, {"status": "PAUSED"})[0], 200)

    def test_revisao_reprova(self):
        self.cenario("revisao-reprova", params={"plataforma": "meta", "n": 1})
        c, s, a = self.cadeia_meta()
        a2 = self.anuncio(s, self.criativo())
        self.assertEqual(self.meta_post(a, {"status": "ACTIVE"})[0], 200)  # ainda em revisao
        self.avancar(2)
        self.assertEqual(self.meta(f"/{a}", fields="effective_status")[2]["effective_status"], "DISAPPROVED")
        self.assertEqual(self.meta(f"/{a2}", fields="effective_status")[2]["effective_status"], "ACTIVE")
        self.assertEqual(self.estado()["meta"]["anuncios"][-2]["revisao"], "reprovado")
        self.assertEqual(self.meta_post(a, {"status": "ACTIVE"})[2]["error"]["code"], 100)
        self.avancar(24)
        self.assertEqual(self.gasto(a), 0)
        self.assertGreater(self.gasto(a2), 0)


class TestGoogle(Cria):
    def test_cadeia_completa_ids_e_leituras(self):
        orc = self.orcamento()
        self.assertEqual(orc, "customers/SIM-G-A1/campaignBudgets/2003")
        camp = self.gcampanha(orc, status="PAUSED")
        self.assertEqual(camp, "customers/SIM-G-A1/campaigns/1003")
        grp = self.grupo(camp)
        self.assertEqual(grp, "customers/SIM-G-A1/adGroups/3001")
        ad = self.ganuncio(grp)
        self.assertEqual(ad, "customers/SIM-G-A1/adGroupAds/3001~4001")
        pal = self.palavra(grp)
        self.assertEqual(pal, "customers/SIM-G-A1/adGroupCriteria/3001~5001")
        reg = self.gok("campaignCriteria", {"campaign": camp, "location": {"geoTargetConstant": "geoTargetConstants/2076"}})
        self.assertEqual(reg, "customers/SIM-G-A1/campaignCriteria/1003~5002")
        neg = self.gok("campaignCriteria", {"campaign": camp, "negative": True,
                                            "keyword": {"text": "gratis", "matchType": "BROAD"}})
        self.assertTrue(neg.endswith("1003~5003"))
        self.assertEqual(self.orcamento("SIM-B").split("/")[-1], "2103")
        q = "SELECT campaign.id, campaign.name, campaign.status, campaign.campaign_budget, " \
            "campaign_budget.amount_micros FROM campaign WHERE campaign.status != 'REMOVED'"
        ids = [r["campaign"]["id"] for r in self.busca(q)]
        self.assertEqual(ids, ["1001", "1002", "1003"])
        r = self.busca("SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group")
        self.assertEqual(r[0]["adGroup"], {"resourceName": grp, "id": "3001", "name": "G", "status": "ENABLED",
                                           "campaign": camp})
        r = self.busca("SELECT ad_group_ad.ad.id, ad_group_ad.ad_group, ad_group_ad.status, "
                       "ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status "
                       "FROM ad_group_ad")
        self.assertEqual(r[0]["adGroupAd"]["policySummary"],
                         {"approvalStatus": "UNKNOWN", "reviewStatus": "REVIEW_IN_PROGRESS"})
        self.assertEqual(r[0]["adGroupAd"]["ad"], {"id": "4001"})
        r = self.busca("SELECT ad_group_criterion.criterion_id, ad_group_criterion.ad_group, "
                       "ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, "
                       "ad_group_criterion.negative, ad_group_criterion.status FROM ad_group_criterion")
        self.assertEqual(r[0]["adGroupCriterion"]["keyword"], {"text": "kw", "matchType": "EXACT"})
        r = self.busca("SELECT campaign_budget.id, campaign_budget.name, campaign_budget.amount_micros FROM campaign_budget")
        self.assertIn({"campaignBudget": {"resourceName": orc, "id": "2003", "name": "O", "amountMicros": "20000000"}}, r)
        r = self.busca("SELECT campaign_criterion.criterion_id, campaign_criterion.campaign, "
                       "campaign_criterion.negative, campaign_criterion.location.geo_target_constant, "
                       "campaign_criterion.keyword.text, campaign_criterion.keyword.match_type FROM campaign_criterion")
        self.assertEqual(r[0]["campaignCriterion"]["location"], {"geoTargetConstant": "geoTargetConstants/2076"})
        self.assertEqual(r[1]["campaignCriterion"]["keyword"], {"text": "gratis", "matchType": "BROAD"})
        e = self.estado()["google"]
        self.assertEqual([x["tipo"] for x in e["criterios"]], ["palavra", "regiao", "negativa"])
        self.assertEqual(e["orcamentos"][0]["campanha_id"], "1003")
        self.assertEqual(e["anuncios"][0]["aprovacao"], "UNKNOWN")

    def test_validacoes(self):
        def inv(rec, create, cli="SIM-A"):
            st, _, j = self.gm(rec, create, cli)
            self.assertEqual((st, j["error"]["status"]), (400, "INVALID_ARGUMENT"), j)

        o = {"name": "O", "amountMicros": "20000000", "deliveryMethod": "STANDARD", "explicitlyShared": False}
        inv("campaignBudgets", dict(o, amountMicros="999999"))
        inv("campaignBudgets", dict(o, amountMicros="abc"))
        inv("campaignBudgets", dict(o, name=""))
        inv("campaignBudgets", dict(o, deliveryMethod="ACCELERATED"))
        orc = self.orcamento()
        rede = {"targetGoogleSearch": True, "targetSearchNetwork": False, "targetContentNetwork": False}
        c = {"name": "GC", "status": "PAUSED", "advertisingChannelType": "SEARCH", "campaignBudget": orc,
             "manualCpc": {}, "networkSettings": rede}
        inv("campaigns", dict(c, advertisingChannelType="DISPLAY"))
        inv("campaigns", dict(c, status="REMOVED"))
        inv("campaigns", dict(c, maximizeConversions={}))
        inv("campaigns", dict(c, campaignBudget="customers/SIM-G-B1/campaignBudgets/2003"))
        inv("campaigns", dict(c, campaignBudget="customers/SIM-G-A1/campaignBudgets/2099"))
        camp = self.gcampanha(orc, status="PAUSED")
        inv("campaigns", c)  # orcamento ja usado
        inv("adGroups", {"name": "G", "campaign": "customers/SIM-G-A1/campaigns/1001", "status": "ENABLED",
                         "type": "SEARCH_STANDARD"})  # semeada nao ganha filhos
        inv("adGroups", {"name": "G", "campaign": camp, "status": "ENABLED", "type": "DISPLAY"})
        grp = self.grupo(camp)
        inv("adGroups", {"name": "G", "campaign": camp.replace("A1", "B1"), "status": "ENABLED",
                         "type": "SEARCH_STANDARD"})
        h3 = [{"text": "a"}] * 3
        d2 = [{"text": "d"}] * 2

        def ad(**ch):
            rsa = {"headlines": h3, "descriptions": d2}
            rsa.update(ch.pop("rsa", {}))
            return dict({"adGroup": grp, "status": "ENABLED",
                         "ad": {"finalUrls": ["https://x.com"], "responsiveSearchAd": rsa}}, **ch)
        inv("adGroupAds", ad(rsa={"headlines": h3[:2]}))
        inv("adGroupAds", ad(rsa={"headlines": [{"text": "a"}] * 16}))
        inv("adGroupAds", ad(rsa={"headlines": [{"text": "x" * 31}] * 3}))
        inv("adGroupAds", ad(rsa={"descriptions": d2[:1]}))
        inv("adGroupAds", ad(rsa={"descriptions": [{"text": "x" * 91}] * 2}))
        inv("adGroupAds", ad(adGroup="customers/SIM-G-A1/adGroups/3099"))
        a = ad()
        a["ad"]["finalUrls"] = ["http://x.com"]
        inv("adGroupAds", a)
        k = {"adGroup": grp, "status": "ENABLED", "keyword": {"text": "kw", "matchType": "EXACT"}}
        inv("adGroupCriteria", dict(k, keyword={"text": "x" * 81, "matchType": "EXACT"}))
        inv("adGroupCriteria", dict(k, keyword={"text": "kw", "matchType": "FUZZY"}))
        inv("adGroupCriteria", dict(k, keyword={"text": "", "matchType": "EXACT"}))
        inv("campaignCriteria", {"campaign": camp, "location": {"geoTargetConstant": "geoTargetConstants/1"}})
        inv("campaignCriteria", {"campaign": camp, "keyword": {"text": "x", "matchType": "BROAD"}})
        # atomica: segunda operacao ruim desfaz a primeira
        antes = len(self.busca("SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group"))
        st, _, _ = self.gm("adGroups", None, varios=[
            {"create": {"name": "G2", "campaign": camp, "status": "ENABLED", "type": "SEARCH_STANDARD"}},
            {"create": {"name": "", "campaign": camp, "status": "ENABLED", "type": "SEARCH_STANDARD"}}])
        self.assertEqual(st, 400)
        depois = len(self.busca("SELECT ad_group.id, ad_group.name, ad_group.status, ad_group.campaign FROM ad_group"))
        self.assertEqual(antes, depois)
        self.assertEqual(self.grupo(camp), "customers/SIM-G-A1/adGroups/3002")  # id nao queimou

    def test_isolamento(self):
        camp = self.cadeia_google("SIM-A")
        st, _, j = self.gm("adGroups", {"name": "G", "campaign": camp, "status": "ENABLED",
                                        "type": "SEARCH_STANDARD"}, "SIM-B")
        self.assertEqual(st, 400)
        st, _, j = self.g({"operations": []}, "SIM-B", CUST["SIM-A"], "adGroups:mutate")
        self.assertEqual(st, 403)
        self.assertEqual(self.estado("SIM-B")["google"]["grupos"], [])
        self.assertEqual(self.orcamento("SIM-B").split("/")[-1], "2103")

    def test_limite_por_tipo(self):
        for _ in range(98):
            self.orcamento()
        st, _, j = self.gm("campaignBudgets", {"name": "O", "amountMicros": "2000000",
                                               "deliveryMethod": "STANDARD", "explicitlyShared": False})
        self.assertEqual(st, 400)

    def test_revisao_e_gasto(self):
        camp = self.cadeia_google()
        cid = camp.split("/")[-1]
        self.avancar(1)
        self.assertEqual(self.estado()["google"]["anuncios"][0]["aprovacao"], "UNKNOWN")
        self.assertEqual(self.gasto_g(cid), 0)
        self.avancar(1)
        self.assertEqual(self.estado()["google"]["anuncios"][0]["aprovacao"], "APPROVED")
        r = self.busca("SELECT ad_group_ad.ad.id, ad_group_ad.ad_group, ad_group_ad.status, "
                       "ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status "
                       "FROM ad_group_ad")
        self.assertEqual(r[0]["adGroupAd"]["policySummary"], {"approvalStatus": "APPROVED", "reviewStatus": "REVIEWED"})
        self.avancar(24)
        g = self.gasto_g(cid)
        self.assertGreater(g, 0)
        self.assertLessEqual(g, 20 * 2.0)

    def test_gasto_exige_cadeia(self):
        # sem palavra, sem anuncio, campanha pausada, grupo pausado
        c1 = self.gcampanha(self.orcamento())
        g1 = self.grupo(c1)
        self.ganuncio(g1)  # sem palavra
        c2 = self.gcampanha(self.orcamento())
        self.palavra(self.grupo(c2))  # sem anuncio
        c3 = self.gcampanha(self.orcamento(), status="PAUSED")
        g3 = self.grupo(c3)
        self.ganuncio(g3)
        self.palavra(g3)
        c4 = self.gcampanha(self.orcamento())
        g4 = self.grupo(c4, status="PAUSED")
        self.ganuncio(g4)
        self.palavra(g4)
        c5 = self.gcampanha(self.orcamento())
        g5 = self.grupo(c5)
        self.ganuncio(g5)
        self.palavra(g5, negative=True)  # so negativa
        self.avancar(30)
        for c in (c1, c2, c3, c4, c5):
            self.assertEqual(self.gasto_g(c.split("/")[-1]), 0, c)
        # ativar a pausada com cadeia pronta gasta
        st, _, _ = self.g({"operations": [{"update": {"resourceName": c3, "status": "ENABLED"}}]}, "SIM-A",
                          CUST["SIM-A"], "campaigns:mutate")
        self.assertEqual(st, 200)
        self.avancar(24)
        self.assertGreater(self.gasto_g(c3.split("/")[-1]), 0)

    def test_update_orcamento_criado(self):
        camp = self.cadeia_google()
        orc = self.estado()["google"]["orcamentos"][0]
        st, _, _ = self.g({"operations": [{"update": {
            "resourceName": f"customers/SIM-G-A1/campaignBudgets/{orc['id']}", "amountMicros": "50000000"}}]},
            "SIM-A", CUST["SIM-A"], "campaignBudgets:mutate")
        self.assertEqual(st, 200)
        self.assertEqual(self.estado()["google"]["orcamentos"][0]["orcamento_centavos"], 5000)

    def test_revisao_reprova(self):
        self.cenario("revisao-reprova", params={"plataforma": "google", "n": 1})
        camp = self.cadeia_google()
        self.avancar(2)
        self.assertEqual(self.estado()["google"]["anuncios"][0]["aprovacao"], "DISAPPROVED")
        self.avancar(24)
        self.assertEqual(self.gasto_g(camp.split("/")[-1]), 0)


class TestCenarios(Cria):
    def test_nasce_ativa(self):
        self.cenario("nasce-ativa", params={"plataforma": "meta", "n": 1})
        c1 = self.campanha(status="PAUSED")
        c2 = self.campanha(status="PAUSED")
        self.assertEqual(self.meta(f"/{c1}", fields="status")[2]["status"], "ACTIVE")
        self.assertEqual(self.meta(f"/{c2}", fields="status")[2]["status"], "PAUSED")
        self.cenario("nasce-ativa", params={"plataforma": "google", "n": 1})
        g = self.gcampanha(self.orcamento(), status="PAUSED")
        self.assertEqual(self.busca("SELECT campaign.id, campaign.status, campaign.campaign_budget, "
                                    "campaign_budget.amount_micros FROM campaign WHERE campaign.id = 1003")[0]
                         ["campaign"]["status"], "ENABLED")

    def test_sem_permissao_criacao(self):
        self.cenario("sem-permissao-criacao", params={"cliente": "SIM-A"})
        st, _, j = self.mpost("campaigns", {"name": "C", "objective": "OUTCOME_SALES", "status": "PAUSED",
                                            "special_ad_categories": "[]", "daily_budget": "1000"})
        self.assertEqual(j["error"]["code"], 200)
        st, _, j = self.gm("campaignBudgets", {"name": "O", "amountMicros": "2000000",
                                               "deliveryMethod": "STANDARD", "explicitlyShared": False})
        self.assertEqual(j["error"]["status"], "PERMISSION_DENIED")
        # leituras e escritas da v1 continuam; outro cliente cria
        self.assertEqual(self.meta(f"/{CONTA['SIM-A']}/campaigns")[0], 200)
        self.assertEqual(self.meta_post("SIM-MC-A-1", {"status": "PAUSED"})[0], 200)
        self.assertEqual(self.campanha("SIM-B"), "SIM-MC-B-3")
        self.assertEqual(self.estado()["meta"]["campanhas"][-1]["id"], "SIM-MC-A-2")

    def test_erro_recurso(self):
        self.cenario("erro-recurso", params={"plataforma": "meta", "recurso": "adsets", "n": 1})
        c = self.campanha()  # outro recurso: normal
        st, _, j = self.mpost("adsets", {"name": "S", "campaign_id": c, "status": "ACTIVE",
                                         "optimization_goal": "REACH", "billing_event": "IMPRESSIONS",
                                         "targeting": json.dumps(TARGET)})
        self.assertEqual(st, 500)
        self.assertEqual(self.estado()["meta"]["conjuntos"], [])
        self.assertEqual(self.conjunto(c), "SIM-MS-A-3")  # n=1 consumido; id nao queimou
        self.cenario("erro-recurso", params={"plataforma": "google", "recurso": "adGroups", "n": 1})
        camp = self.gcampanha(self.orcamento())
        st, _, j = self.gm("adGroups", {"name": "G", "campaign": camp, "status": "ENABLED",
                                        "type": "SEARCH_STANDARD"})
        self.assertEqual(st, 500)
        self.assertEqual(self.grupo(camp), "customers/SIM-G-A1/adGroups/3001")

    def test_timeout_pos_escrita_aplica(self):
        self.cenario("timeout-pos-escrita", params={"plataforma": "meta", "n": 1})
        with self.assertRaises(Exception):
            self.mpost("campaigns", {"name": "C", "objective": "OUTCOME_SALES", "status": "PAUSED",
                                     "special_ad_categories": "[]", "daily_budget": "1000"})
        self.assertEqual([x["id"] for x in self.estado()["meta"]["campanhas"]][-1], "SIM-MC-A-3")
        self.cenario("timeout-pos-escrita", params={"plataforma": "google", "n": 1})
        with self.assertRaises(Exception):
            self.gm("campaignBudgets", {"name": "O", "amountMicros": "2000000",
                                        "deliveryMethod": "STANDARD", "explicitlyShared": False})
        self.assertEqual(len(self.estado()["google"]["orcamentos"]), 1)

    def test_cenarios_v1_valem_na_criacao(self):
        self.cenario("erro-500", params={"plataforma": "meta", "n": 1})
        st, _, _ = self.mpost("campaigns", {"name": "C"})
        self.assertEqual(st, 500)
        self.cenario("limite-frequencia", params={"plataforma": "google", "n": 1})
        st, _, _ = self.gm("campaignBudgets", {})
        self.assertEqual(st, 429)
        self.cenario("token-expirado", params={})
        st, _, j = self.mpost("campaigns", {"name": "C"})
        self.assertEqual(j["error"]["code"], 190)

    def test_idempotencia_contada(self):
        corpo = {"name": "C", "objective": "OUTCOME_SALES", "status": "PAUSED",
                 "special_ad_categories": "[]", "daily_budget": "1000"}
        self.mpost("campaigns", corpo, cab={"X-Idempotencia": "op-1"})
        self.mpost("campaigns", {"name": "ruim"}, cab={"X-Idempotencia": "op-1"})
        self.gm("campaignBudgets", {"name": "O", "amountMicros": "2000000", "deliveryMethod": "STANDARD",
                                    "explicitlyShared": False}, cab={"X-Idempotencia": "op-2"})
        self.assertEqual(self.ctl("GET", "/__chamadas?op=op-1")["total"], 2)
        self.assertEqual(self.ctl("GET", "/__chamadas?op=op-2")["total"], 1)

    def test_armar_invalidos(self):
        for corpo in ({"nome": "erro-recurso", "params": {"plataforma": "meta", "recurso": "x"}},
                      {"nome": "nasce-ativa"}, {"nome": "sem-permissao-criacao"}):
            st, _, _ = self.req("POST", "/__cenario", corpo)
            self.assertEqual(st, 400, corpo)


class TestPersistencia(Cria):
    def test_recarga_igual(self):
        self.fechar()
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "e.json")
            self.abrir(estado=arq)
            self.cadeia_meta()
            self.cadeia_google()
            self.cenario("revisao-reprova", params={"plataforma": "meta", "n": 2})
            self.avancar(30)
            antes = self.ctl("GET", "/__estado")
            self.fechar()
            self.abrir(estado=arq)
            self.assertEqual(self.ctl("GET", "/__estado"), antes)
            self.assertEqual(self.campanha(), "SIM-MC-A-4")  # contadores recarregados
            self.assertEqual(self.orcamento().split("/")[-1], "2004")
            self.avancar(24)
            self.assertGreater(self.gasto_g("1003"), 0)

    def test_estado_chaves_novas(self):
        e = self.estado()
        self.assertEqual({"conjuntos", "criativos", "imagens"} - set(e["meta"]), set())
        self.assertEqual({"orcamentos", "grupos", "anuncios", "criterios"} - set(e["google"]), set())
        self.assertEqual(e["meta"]["campanhas"][0]["id"], "SIM-MC-A-1")
        self.assertEqual(self.ctl("GET", "/__estado")["ativas"], {"SIM-A": 4, "SIM-B": 4})


if __name__ == "__main__":
    unittest.main()
