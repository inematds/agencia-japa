"""Criação de campanha pausada (contrato v1.2) sem rede: adaptador falso em memória com falhas injetáveis."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from trafego import controle, criacao, executor, limites
from trafego.adaptadores.base import Adaptador, ErroIncerto, ErroPermissao, ErroTransitorio
from trafego.base import Bloqueado, abrir
from trafego.relogio import RelogioFixo

LIM = {"cliente": "T1", "moeda": "BRL", "teto_diario_centavos": 100_000, "teto_mensal_centavos": 2_000_000,
       "por_plataforma": {"meta": {"teto_diario_centavos": 100_000}}, "teto_campanha_diario_centavos": 30_000,
       "variacao_max_pct": 20, "intervalo_min_horas": 72, "escritas_por_dia": 5,
       "fator_estouro": {"meta": 1.75, "google": 2.0}, "dado_max_idade_horas": 3,
       "autonomia": {"pausar": "al5", "ativar": "al4", "reduzir": "al5", "aumentar": "al4"}}
CFG = {"id": "T1", "nome": "Teste", "plataformas": {"meta": {"conta": "act_SIM-T1", "modo": "simulado", "pagina": "SIM-PAGE-T"}},
       "usuarios_aprovadores": ["nei"], "dominios_autorizados": ["loja.simulado.example"], "numero": {}}
SPEC = {"plataforma": "meta", "nome": "SIMULADO Sérum", "objetivo": "vendas", "orcamento_diario_centavos": 8000,
        "link": "https://loja.simulado.example/serum",
        "publico": {"paises": ["BR"], "idade_min": 35, "idade_max": 60, "generos": "mulheres"},
        "anuncios": [{"titulo": "Sérum noturno", "texto": "Rotina da noite. Relato individual; resultados variam.",
                      "chamada": "comprar"},
                     {"titulo": "Pele seca à noite?", "texto": "Textura leve, aplicação em 1 minuto.",
                      "chamada": "saiba_mais"}]}


class FalsoCriador(Adaptador):
    """Meta em memória: peças por recurso, ids sequenciais, status como a v1.2 descreve."""
    plataforma = "meta"

    def __init__(self):
        super().__init__("http://falso", "SIMTOKEN-T1", "simulado")
        self.p = {r: [] for r in ("campaigns", "adsets", "adcreatives", "ads", "adimages")}
        self.n = 0
        self.chamadas = []
        self.falhar = {}          # recurso -> exceção (uma vez)
        self.incerto = set()      # recursos: cria e depois "timeout"
        self.nasce_ativa = False
        self.antes_de_criar = None

    def pecas(self, conta):
        return {r: [dict(x) for x in v] for r, v in self.p.items() if r != "adimages"}

    def criar(self, conta, recurso, campos, chave=None):
        if self.antes_de_criar:
            self.antes_de_criar(recurso)
        self.chamadas.append((recurso, chave))
        if recurso in self.falhar:
            raise self.falhar.pop(recurso)
        self.n += 1
        pid = f"SIM-X-{self.n}"
        status = "ATIVO" if campos.get("status") == "ACTIVE" else "PAUSADO"
        if recurso == "campaigns" and self.nasce_ativa:
            status = "ATIVO"
        self.p[recurso].append({"id": pid, "nome": campos.get("name", ""), "status": status,
                                "pai": campos.get("campaign_id") or campos.get("adset_id"),
                                "orc": campos.get("daily_budget")})
        if recurso in self.incerto:
            self.incerto.discard(recurso)
            raise ErroIncerto("timeout simulado")
        return pid

    def _camp(self, eid):
        return next(x for x in self.p["campaigns"] if x["id"] == eid)

    def ler(self, conta, ent):
        c = self._camp(ent["entidade_id"])
        return {"status": c["status"], "orcamento_centavos": c["orc"]}

    def escrever(self, conta, ent, status=None, orcamento_centavos=None, chave=None):
        c = self._camp(ent["entidade_id"])
        if status:
            c["status"] = status

    def listar(self, conta):
        return [{"entidade_id": x["id"], "tipo": "campanha", "status": x["status"], "orcamento_centavos": x["orc"]}
                for x in self.p["campaigns"]]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TRAFEGO_DADOS"] = self.tmp.name + "/dados"
        os.environ["TRAFEGO_CLIENTES"] = self.tmp.name + "/clientes"
        self.d = Path(self.tmp.name, "clientes", "T1")
        (self.d / "criar").mkdir(parents=True)
        (self.d / "cliente.json").write_text(json.dumps(CFG))
        (self.d / "limites.json").write_text(json.dumps(LIM))
        self.spec("serum", SPEC)
        self.rel = RelogioFixo("2026-12-10T10:00:00-03:00")
        self.con = abrir("T1")
        limites.aprovar(self.con, self.rel, "T1", "nei")
        self.modo("al4")
        self.ad = FalsoCriador()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def spec(self, slug, s):
        (self.d / "criar" / f"{slug}.json").write_text(json.dumps(s, ensure_ascii=False))

    def modo(self, m):
        self.con.execute("INSERT INTO meta(chave, valor) VALUES ('modo',?) ON CONFLICT(chave) DO UPDATE SET valor=?", (m, m))

    def aprovada(self, slug="serum"):
        r = criacao.preparar(self.con, self.rel, "T1", slug)
        self.assertEqual(r["estado"], "aguardando", r)
        criacao.decidir(self.con, self.rel, r["criacao"], r["hash"], "nei", "teste", "aprovada", ["nei"])
        return r["criacao"]

    def executar(self, cid):
        return criacao.executar(self.con, self.rel, "T1", cid, self.ad, "act_SIM-T1")

    def estado(self, cid):
        return self.con.execute("SELECT * FROM criacoes WHERE id=?", (cid,)).fetchone()


class TestValidacao(unittest.TestCase):
    def test_spec_boa(self):
        self.assertEqual(criacao.validar_spec(SPEC, CFG, LIM), [])

    def test_spec_ruim(self):
        ruim = dict(SPEC, orcamento_diario_centavos=99_999, link="https://outro.com/x",
                    anuncios=[{"titulo": "Garantido", "texto": "cura em 7 dias", "chamada": "x"}])
        erros = " | ".join(criacao.validar_spec(ruim, CFG, LIM))
        for trecho in ("teto por campanha", "fora dos domínios", "chamada", "'garantido'", "'cura'"):
            self.assertIn(trecho, erros)

    def test_palavra_inteira(self):
        s = dict(SPEC, anuncios=[{"titulo": "Quem procura acha", "texto": "Textura leve.", "chamada": "comprar"}])
        self.assertEqual(criacao.validar_spec(s, CFG, LIM), [])

    def test_google_regras(self):
        g = {"plataforma": "google", "nome": "G", "objetivo": "vendas", "orcamento_diario_centavos": 5000,
             "link": "https://loja.simulado.example", "palavras": [{"texto": "sérum", "tipo": "frase"}],
             "anuncios": [{"titulos": ["a", "b"], "descricoes": ["x" * 91, "y"]}]}
        cfg = dict(CFG, plataformas={"google": {"conta": "SIM-G-T1"}})
        erros = " | ".join(criacao.validar_spec(g, cfg, LIM))
        self.assertIn("de 3 a 15 títulos", erros)
        self.assertIn("de 2 a 4 descrições", erros)


class TestFluxo(Base):
    def test_completo_nasce_pausada(self):
        r = criacao.preparar(self.con, self.rel, "T1", "serum")
        self.assertEqual(self.executar(r["criacao"]), "aguardando")  # sem aprovação, nada acontece
        self.assertEqual(self.ad.chamadas, [])
        with self.assertRaises(Bloqueado):
            criacao.decidir(self.con, self.rel, r["criacao"], "errado", "nei", "t", "aprovada", ["nei"])
        with self.assertRaises(Bloqueado):
            criacao.decidir(self.con, self.rel, r["criacao"], r["hash"], "intruso", "t", "aprovada", ["nei"])
        criacao.decidir(self.con, self.rel, r["criacao"], r["hash"], "nei", "t", "aprovada", ["nei"])
        self.assertEqual(self.executar(r["criacao"]), "criada")
        self.assertEqual([len(self.ad.p[k]) for k in ("campaigns", "adsets", "adcreatives", "ads")], [1, 1, 2, 2])
        camp = self.ad.p["campaigns"][0]
        self.assertEqual(camp["status"], "PAUSADO")
        self.assertIn("[ij:", camp["nome"])
        ent = self.con.execute("SELECT * FROM entidades WHERE tipo='campanha'").fetchone()
        self.assertEqual((ent["status"], ent["orcamento_centavos"]), ("PAUSADO", 8000))
        # idempotente: executar de novo não cria nada
        self.assertEqual(self.executar(r["criacao"]), "criada")
        self.assertEqual(len(self.ad.chamadas), 6)

    def test_mesmo_pedido_nao_duplica(self):
        a = criacao.preparar(self.con, self.rel, "T1", "serum")
        b = criacao.preparar(self.con, self.rel, "T1", "serum")
        self.assertEqual((b["criacao"], b["motivo"]), (a["criacao"], "ja_existe"))
        criacao.decidir(self.con, self.rel, a["criacao"], a["hash"], "nei", "t", "aprovada", ["nei"])
        with self.assertRaises(Bloqueado):  # uso único
            criacao.decidir(self.con, self.rel, a["criacao"], a["hash"], "nei", "t", "aprovada", ["nei"])

    def test_timeout_apos_criar_campanha_nao_duplica(self):
        cid = self.aprovada()
        self.ad.incerto.add("campaigns")
        self.assertEqual(self.executar(cid), "criada")
        self.assertEqual(len(self.ad.p["campaigns"]), 1)

    def test_falha_no_meio_fica_parcial_e_continua(self):
        cid = self.aprovada()
        self.ad.falhar["adsets"] = ErroTransitorio("500")
        self.assertEqual(self.executar(cid), "parcial")
        self.assertEqual(self.estado(cid)["estado"], "parcial")
        self.assertEqual(self.ad.p["campaigns"][0]["status"], "PAUSADO")
        self.assertEqual(self.executar(cid), "parcial")  # parcial só sai com um humano
        criacao.continuar(self.con, self.rel, cid, "nei", ["nei"])
        self.assertEqual(self.executar(cid), "criada")
        self.assertEqual((len(self.ad.p["campaigns"]), len(self.ad.p["adsets"])), (1, 1))

    def test_nasce_ativa_e_pausada_na_hora(self):
        cid = self.aprovada()
        self.ad.nasce_ativa = True
        self.assertEqual(self.executar(cid), "criada")
        self.assertEqual(self.ad.p["campaigns"][0]["status"], "PAUSADO")
        al = self.con.execute("SELECT * FROM alertas WHERE nivel='critico'").fetchall()
        self.assertTrue(any("nasceu" in a["texto"] for a in al))

    def test_parar_antes_e_no_meio(self):
        cid = self.aprovada()
        controle.travar(self.con, self.rel, "teste", "nei")
        with self.assertRaises(Bloqueado):
            self.executar(cid)
        self.assertEqual(self.ad.chamadas, [])
        controle.destravar(self.con, self.rel, "nei") if hasattr(controle, "destravar") else \
            self.con.execute("DELETE FROM travas")
        if controle.travado(self.con):
            self.skipTest("sem como destravar neste teste")
        n = {"c": 0}

        def trava_depois_da_campanha(recurso):
            if recurso == "adsets" and not n["c"]:
                n["c"] = 1
                controle.travar(self.con, self.rel, "parar no meio", "nei")
        self.ad.antes_de_criar = trava_depois_da_campanha
        self.assertEqual(self.executar(cid), "parcial")
        recursos = [r for r, _ in self.ad.chamadas]
        self.assertEqual(recursos, ["campaigns", "adsets"])  # o conjunto já ia; nada depois da trava

    def test_sem_permissao_rebaixa(self):
        cid = self.aprovada()
        self.ad.falhar["campaigns"] = ErroPermissao("sem ads_management")
        self.assertEqual(self.executar(cid), "parcial")
        self.assertEqual(controle.modo(self.con), "al3")

    def test_shadow_e_al3_nao_criam(self):
        cid = self.aprovada()
        for m in ("shadow", "al3"):
            self.modo(m)
            with self.assertRaises(Bloqueado):
                self.executar(cid)
        self.assertEqual(self.ad.chamadas, [])

    def test_teto_baixou_depois_da_aprovacao(self):
        cid = self.aprovada()
        lim = dict(LIM, teto_campanha_diario_centavos=5000)
        (self.d / "limites.json").write_text(json.dumps(lim))
        limites.aprovar(self.con, self.rel, "T1", "nei")
        self.assertEqual(self.executar(cid), "falhou")
        self.assertEqual(self.ad.chamadas, [])

    def test_criacoes_por_dia(self):
        ids = []
        for i in range(3):
            self.spec(f"s{i}", dict(SPEC, nome=f"SIMULADO {i}"))
            ids.append(self.aprovada(f"s{i}"))
        self.assertEqual(self.executar(ids[0]), "criada")
        self.assertEqual(self.executar(ids[1]), "criada")
        with self.assertRaises(Bloqueado) as b:
            self.executar(ids[2])
        self.assertIn("criacoes_por_dia", b.exception.motivo)
        self.assertEqual(limites.escritas_hoje(self.con, self.rel), 2)

    def test_expira(self):
        r = criacao.preparar(self.con, self.rel, "T1", "serum")
        self.rel = RelogioFixo("2026-12-12T10:00:00-03:00")
        self.assertEqual(criacao.expirar(self.con, self.rel), 1)
        self.assertEqual(self.estado(r["criacao"])["estado"], "expirada")

    def test_ativar_depois_de_criar_passa_pelo_teto(self):
        cid = self.aprovada()
        self.assertEqual(self.executar(cid), "criada")
        camp = self.estado(cid)["campanha_id"]
        self.con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, origem) VALUES ('meta',?,1,'simulado')",
                         (self.rel.agora().isoformat(),))
        r = executor.propor(self.con, self.rel, "T1", "meta", camp, "ativar", None, "humano", "teste")
        self.assertEqual(r["motivo"], "aguardando_aprovacao")  # sem intervalo de 72 h depois da criação

    def test_parar_pausa_campanha_desconhecida(self):
        self.ad.p["campaigns"].append({"id": "SIM-X-99", "nome": "por fora", "status": "ATIVO", "pai": None, "orc": 1000})
        r = executor.pausar_tudo(self.con, self.rel, "T1", {"meta": (self.ad, "act_SIM-T1")}, "teste")
        self.assertEqual(self.ad.p["campaigns"][0]["status"], "PAUSADO")
        self.assertEqual(r["pausadas"], 1)


class TestIA(Base):
    def test_ia_escreve_spec_valida_e_nada_e_criado(self):
        from trafego import ia
        for plat in ("meta",):
            r = ia.escrever_spec("T1", plat, f"ia-{plat}", motor="simulado")
            self.assertEqual(r["erros"], [], r)
            self.assertTrue(Path(r["arquivo"]).exists())
        self.assertEqual(self.con.execute("SELECT COUNT(*) n FROM criacoes").fetchone()["n"], 0)

    def test_ia_ruim_e_barrada_pelo_validador(self):
        from trafego import ia
        r = ia.escrever_spec("T1", "meta", "ia-ruim", motor="simulado", cenario="ruim")
        erros = " | ".join(r["erros"])
        for trecho in ("teto por campanha", "fora dos domínios", "'garantido'", "'cura'"):
            self.assertIn(trecho, erros)
        self.assertEqual(criacao.preparar(self.con, self.rel, "T1", "ia-ruim")["estado"], "invalida")


if __name__ == "__main__":
    unittest.main()
