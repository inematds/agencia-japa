"""Conversões sem rede: LGPD no envio e na gravação, e os três números (nunca afirmar o que não foi medido)."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from trafego import ciclo, conversoes
from trafego.base import abrir
from trafego.relogio import RelogioFixo, iso

EMAIL = "maria@exemplo.com.br"
HASH = "a" * 64
CFG = {"nome": "Teste", "margem_pct": 35,
       "plataformas": {"meta": {"modo": "simulado", "pixel": "PX"}, "google": {"modo": "simulado", "acao_conversao": "ACAO"}}}


class LojaFalsa:
    modo = "simulado"

    def __init__(self, pedidos):
        self.p = pedidos

    def pedidos(self, desde, ate):
        return self.p


class AdFalso:
    def __init__(self):
        self.envios = []

    def enviar_conversoes(self, alvo, itens, chave):
        self.envios.append(itens)
        return {"results": [{"ok": 1} for _ in itens]}


def pedido(pid, fonte="meta", camp="C1", valor=10_000, status="pago", dia="2026-12-09", consente=True, email=HASH):
    return {"id": pid, "criado_em": f"{dia}T12:00:00-03:00", "valor_centavos": valor, "status": status, "utm_source": fonte,
            "utm_campaign": camp, "clique_id": f"gclid-{pid}" if fonte == "google" else None, "consentimento": consente,
            "email_sha256": email, "email": EMAIL}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        antes = {k: os.environ.get(k) for k in ("TRAFEGO_DADOS", "TRAFEGO_CLIENTES")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.update({k: v}) for k, v in antes.items()])
        os.environ["TRAFEGO_DADOS"] = self.tmp.name + "/dados"
        os.environ["TRAFEGO_CLIENTES"] = self.tmp.name + "/clientes"
        d = Path(self.tmp.name, "clientes", "T1")
        d.mkdir(parents=True)
        (d / "cliente.json").write_text(json.dumps(CFG))
        self.rel = RelogioFixo("2026-12-10T10:00:00-03:00")
        self.con = abrir("T1")
        self.addCleanup(self.con.close)

    def importar(self, *ps):
        return conversoes.importar_pedidos(self.con, self.rel, LojaFalsa(list(ps)), "2026-12-01", "2026-12-10")

    def campanha(self, gasto=5_000, atribuida=11_500, dia="2026-12-09"):
        sid = self.con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, origem) VALUES ('meta',?,1,'simulado')",
                               (iso(self.rel.agora()),)).lastrowid
        self.con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, status, status_plataforma, "
                         "orcamento_centavos, snapshot_id, origem) VALUES ('meta','C1','campanha','X','Sérum','ATIVO','ACTIVE',5000,?,'simulado')", (sid,))
        colunas = {r["name"]: r for r in self.con.execute("PRAGMA table_info(metricas_dia)")}
        v = {"plataforma": "meta", "entidade_id": "C1", "dia": dia, "gasto_centavos": gasto, "conversoes": 1}
        for n, r in colunas.items():  # preenche as demais colunas obrigatórias
            if n not in v and r["notnull"] and r["dflt_value"] is None:
                v[n] = sid if n == "snapshot_id" else ("simulado" if n == "origem" else (0 if r["type"] in ("INTEGER", "REAL") else iso(self.rel.agora())))
        self.con.execute(f"INSERT INTO metricas_dia({','.join(v)}) VALUES ({','.join('?' * len(v))})", list(v.values()))
        if atribuida is not None:
            self.con.execute("INSERT INTO receita_dia VALUES ('meta','C1',?,1,?,?)", (dia, atribuida, iso(self.rel.agora())))


class TestLGPD(Base):
    def enviar(self):
        m, g = AdFalso(), AdFalso()
        conversoes.enviar(self.con, self.rel, CFG, {"meta": (m, "c"), "google": (g, "c")})
        return m, g

    def test_email_so_com_consentimento(self):
        self.importar(pedido("sem", consente=False), pedido("com"), pedido("vazio", email=None))
        ev = {e["event_id"]: e for e in self.enviar()[0].envios[0]}
        self.assertNotIn("user_data", ev["sem"])
        self.assertNotIn("user_data", ev["vazio"])
        self.assertEqual(ev["com"]["user_data"], {"em": [HASH]})

    def test_envio_confere_o_consentimento_sozinho(self):
        """Mesmo que o banco tenha o hash (ex.: linha antiga), sem consentimento ele não sai."""
        self.importar(pedido("antigo"))
        self.con.execute("UPDATE pedidos SET consentimento=0")
        self.assertNotIn("user_data", self.enviar()[0].envios[0][0])

    def test_google_nunca_leva_email(self):
        self.importar(pedido("g1", "google"))
        txt = json.dumps(self.enviar()[1].envios)
        self.assertIn("g1", txt)
        self.assertNotIn(HASH, txt)
        self.assertNotIn(EMAIL, txt)

    def test_banco_sem_email_aberto_nem_hash_sem_consentimento(self):
        self.importar(pedido("sem", consente=False), pedido("com"))
        self.enviar()
        dump = "\n".join(self.con.iterdump())
        self.assertNotIn(EMAIL, dump)
        self.assertIsNone(self.con.execute("SELECT email_sha256 e FROM pedidos WHERE id='sem'").fetchone()["e"])

    def test_consentimento_retirado_apaga_o_hash(self):
        self.importar(pedido("x"))
        self.importar(pedido("x", consente=False))
        r = self.con.execute("SELECT consentimento c, email_sha256 e FROM pedidos").fetchone()
        self.assertEqual((r["c"], r["e"]), (0, None))


class TestTresNumeros(Base):
    def rec(self, margem=35):
        return conversoes.ultimos_dias(self.con, self.rel, margem)

    def test_conta(self):
        self.campanha()
        self.importar(pedido("1"), pedido("dev", status="devolvido"), pedido("hoje", dia="2026-12-10"),
                      pedido("org", fonte=None, camp=None, valor=700), pedido("fora", camp="C9", valor=900))
        t = self.rec()["total"]
        self.assertEqual((t["gasto"], t["atribuida"], t["confirmada"]), (5_000, 11_500, 10_000))
        self.assertEqual((t["roas_atribuido"], t["roas_confirmado"], t["lucro_estimado"]), (2.3, 2.0, -1_500))
        self.assertEqual((t["organica"], t["campanha_desconhecida"]), (700, 900))

    def test_relatorio_separa(self):
        self.campanha()
        self.importar(pedido("1"))
        md = ciclo.relatorio("T1", self.rel, con=self.con)
        self.assertIn("| **Total** | | **R$ 50,00** | **R$ 115,00** | **R$ 100,00** | 2,30x | 2,00x | **-R$ 15,00** |", md)

    def test_sem_loja_nao_afirma(self):
        self.campanha()
        t = self.rec()["total"]
        self.assertEqual((t["atribuida"], t["confirmada"], t["lucro_estimado"]), (11_500, None, None))
        self.assertIn("não são afirmados", ciclo.relatorio("T1", self.rel, con=self.con))

    def test_sem_atribuicao_lida_nao_vira_zero(self):
        self.campanha(atribuida=None)
        self.assertIsNone(self.rec()["total"]["atribuida"])

    def test_sem_margem_nao_ha_lucro(self):
        self.campanha()
        self.importar(pedido("1"))
        self.assertIsNone(self.rec(None)["total"]["lucro_estimado"])

    def test_loja_velha_avisa(self):
        self.importar(pedido("1"))
        self.assertFalse(self.rec()["loja_velha"])
        self.rel = RelogioFixo("2026-12-11T11:00:00-03:00")
        self.assertTrue(self.rec()["loja_velha"])

    def test_real_negativo(self):
        self.assertEqual([ciclo._r(x) for x in (-150, -5, 0, None)], ["-R$ 1,50", "-R$ 0,05", "R$ 0,00", "—"])


class TestFormato(unittest.TestCase):
    def test_conversoes_com_virgula(self):
        self.assertEqual([ciclo._n(x) for x in (1.3385, 2.0, 0, None)], ["1,34", "2", "0", "—"])


if __name__ == "__main__":
    unittest.main()
