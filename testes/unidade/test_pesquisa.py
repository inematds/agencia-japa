"""Google Pesquisa (contrato v1.4) sem rede: regra das sugestões, aprovação e execução segura com adaptador falso."""
import json
import unittest

from testes.unidade.test_nucleo import Base
from trafego import controle, limites, pesquisa
from trafego.adaptadores.base import ErroIncerto, ErroPermissao, ErroTransitorio
from trafego.base import Bloqueado
from trafego.relogio import RelogioFixo, iso

G = "customers/SIM-G/adGroups/3001"
K1, K2 = "customers/SIM-G/adGroupCriteria/3001~1", "customers/SIM-G/adGroupCriteria/3001~2"
CONTA = "SIM-G"


class AdG:
    def __init__(self):
        self.p = [dict(ref=K1, campanha_id="1003", grupo=G, texto="sérum noturno", tipo="PHRASE", negativa=False, status="ATIVO", lance_centavos=100),
                  dict(ref=K2, campanha_id="1003", grupo=G, texto="sérum caro", tipo="PHRASE", negativa=False, status="ATIVO", lance_centavos=None)]
        self.v = {"termo": [("sérum noturno", 9000, 30, 3.0), ("sérum noturno grátis", 4000, 12, 0.0), ("sérum noturno barato", 500, 2, 0.0),
                            ("sérum noturno preço", 2000, 8, 2.0)],
                  "palavra": [(K1, 9500, 40, 5.0), (K2, 6000, 12, 0.0)], "regiao": [("geoTargetConstants/2076", 15500, 52, 5.0)]}
        self.escritas, self.erro, self.depois, self.ao_ler = [], None, None, None

    def palavras(self, conta):
        if self.ao_ler:
            self.ao_ler()
        return [dict(x) for x in self.p]

    def reparticao(self, conta, visao, desde, ate):
        return [dict(campanha_id="1003", item=i, dia="2026-12-08", gasto_centavos=g, impressoes=c * 10, cliques=c, conversoes=v)
                for i, g, c, v in self.v[visao]]

    def _escrever(self, o_que, aplicar):
        self.escritas.append(o_que)
        if self.erro:
            raise self.erro
        aplicar()
        if self.depois:
            raise self.depois

    def criar(self, conta, recurso, campos, chave=None):
        kw = campos["keyword"]
        self._escrever(recurso, lambda: self.p.append(dict(
            ref=f"customers/SIM-G/{recurso}/x~{len(self.p) + 1}", campanha_id="1003", grupo=campos.get("adGroup"), texto=kw["text"],
            tipo=kw["matchType"], negativa=campos["negative"], status="ATIVO", lance_centavos=None)))
        return "x"

    def mudar_palavra(self, conta, ref, status=None, lance_centavos=None, chave=None):
        p = next(x for x in self.p if x["ref"] == ref)
        self._escrever("mudar", lambda: p.update({"status": status} if status else {"lance_centavos": lance_centavos}))


class TestPesquisa(Base):
    def setUp(self):
        super().setUp()
        self.g = AdG()
        sid = self.con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, origem) VALUES ('google',?,1,'simulado')",
                               (iso(self.rel.agora()),)).lastrowid
        self.con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, status, status_plataforma, orcamento_centavos, "
                         "snapshot_id, origem) VALUES ('google','1003','campanha','SIM-G','Pesquisa','ATIVO','ENABLED',6000,?,'simulado')", (sid,))
        self.lim = limites.exigir_aprovados(self.con, "T1")
        pesquisa.coletar(self.con, self.rel, self.g, CONTA)

    def sugestoes(self):
        pesquisa.sugerir(self.con, self.rel, "T1", self.lim)
        return {(a["tipo"], json.loads(a["alvo_json"])["texto"]): a for a in self.con.execute("SELECT * FROM ajustes")}

    def aprovar(self, a, quem="nei"):
        return pesquisa.decidir(self.con, self.rel, a["id"], a["hash"], quem, "teste", "aprovada", ["nei"])

    def executar(self, a):
        return pesquisa.executar(self.con, self.rel, "T1", a["id"], self.g, CONTA)

    def negativa(self):
        a = self.sugestoes()[("negativar", "sérum noturno grátis")]
        self.aprovar(a)
        return a

    def test_bloqueio_por_tipo(self):
        b = pesquisa.bloqueia
        self.assertTrue(b("GRATIS", "BROAD", "sérum Grátis noturno"))
        self.assertTrue(b("noturno grátis", "PHRASE", "sérum noturno gratis"))
        self.assertFalse(b("grátis noturno", "PHRASE", "sérum noturno grátis"))
        self.assertFalse(b("sérum", "EXACT", "sérum noturno"))
        self.assertFalse(b("cura", "BROAD", "procura sérum"))

    def test_regra_das_sugestoes(self):
        """Termo caro sem venda -> negativa; termo barato fica; palavra cara sem venda -> pausar; termo que vende -> palavra."""
        self.assertEqual(set(self.sugestoes()), {("negativar", "sérum noturno grátis"), ("pausar_palavra", "sérum caro"),
                                                 ("adicionar_palavra", "sérum noturno preço")})

    def test_nao_repete_sugestao_recusada(self):
        a = self.sugestoes()[("negativar", "sérum noturno grátis")]
        pesquisa.decidir(self.con, self.rel, a["id"], a["hash"], "nei", "t", "rejeitada", ["nei"])
        self.assertEqual(pesquisa.sugerir(self.con, self.rel, "T1", self.lim), [])

    def test_vencida_sem_resposta_volta(self):
        """Passar uns dias sem abrir o painel não é recusa: a sugestão volta."""
        a = self.sugestoes()[("negativar", "sérum noturno grátis")]
        self.rel = RelogioFixo("2026-12-13T11:00:00-03:00")
        self.assertEqual(pesquisa.expirar(self.con, self.rel), 3)
        nova = self.sugestoes()[("negativar", "sérum noturno grátis")]
        self.assertEqual((nova["estado"], nova["id"] != a["id"]), ("aguardando", True))

    def test_nada_sai_sem_aprovacao(self):
        for a in self.sugestoes().values():
            self.assertEqual(self.executar(a), "aguardando")
        self.assertEqual(self.g.escritas, [])

    def test_al5_tambem_espera_pessoa(self):
        self.con.execute("UPDATE meta SET valor='al5' WHERE chave='modo'")
        self.sugestoes()
        pesquisa.rodar(self.con, self.rel, "T1", self.g, CONTA, self.lim)
        self.assertEqual(self.g.escritas, [])

    def test_aprovar_confere_hash_remetente_e_validade(self):
        a = self.sugestoes()[("negativar", "sérum noturno grátis")]
        with self.assertRaisesRegex(Bloqueado, "remetente"):
            self.aprovar(a, "outro")
        with self.assertRaisesRegex(Bloqueado, "hash"):
            self.aprovar({**dict(a), "hash": "0" * 16})
        self.con.execute("UPDATE ajustes SET alvo_json=replace(alvo_json,'grátis','x') WHERE id=?", (a["id"],))
        with self.assertRaisesRegex(Bloqueado, "hash"):  # alvo trocado depois de mostrado
            self.aprovar(a)
        self.con.execute("UPDATE ajustes SET alvo_json=? WHERE id=?", (a["alvo_json"], a["id"]))
        self.rel = RelogioFixo("2026-12-13T11:00:00-03:00")
        with self.assertRaisesRegex(Bloqueado, "validade"):
            self.aprovar(a)
        self.assertEqual(self.con.execute("SELECT estado e FROM ajustes WHERE id=?", (a["id"],)).fetchone()["e"], "expirada")

    def test_executa_confere_e_nao_repete(self):
        a = self.negativa()
        self.assertEqual(self.executar(a), "confirmada")
        self.assertEqual(self.executar(a), "confirmada")
        self.assertEqual(self.g.escritas, ["campaignCriteria"])
        self.assertEqual(limites.escritas_hoje(self.con, self.rel), 1)

    def test_timeout_depois_de_aplicar_nao_duplica(self):
        a = self.negativa()
        self.g.depois = ErroIncerto("timeout")
        self.assertEqual(self.executar(a), "confirmada")
        self.assertEqual(len(self.g.escritas), 1)

    def test_timeout_sem_aplicar_falha_sem_reenviar(self):
        a = self.negativa()
        self.g.erro = ErroIncerto("timeout")
        self.assertEqual(self.executar(a), "falhou")
        self.executar(a)
        self.assertEqual(len(self.g.escritas), 1)

    def test_queda_entre_enviar_e_conferir(self):
        a = self.negativa()
        self.con.execute("UPDATE ajustes SET estado='enviada' WHERE id=?", (a["id"],))
        self.g.p.append({**self.g.p[0], "ref": "n", "grupo": None, "texto": "sérum noturno grátis", "tipo": "EXACT", "negativa": True})
        self.assertEqual(self.executar(a), "confirmada")
        self.assertEqual(self.g.escritas, [])

    def test_travas(self):
        a = self.negativa()
        controle.travar(self.con, self.rel, "teste", "nei")
        with self.assertRaisesRegex(Bloqueado, "kill_switch"):
            self.executar(a)
        self.con.execute("UPDATE travas SET ativa=0")
        self.con.execute("UPDATE meta SET valor='shadow' WHERE chave='modo'")
        with self.assertRaisesRegex(Bloqueado, "modo_shadow"):
            self.executar(a)
        self.con.execute("UPDATE meta SET valor='al4' WHERE chave='modo'")
        rel, self.rel = self.rel, RelogioFixo("2026-12-10T18:00:00-03:00")
        with self.assertRaisesRegex(Bloqueado, "dados_velhos"):
            self.executar(a)
        self.rel = rel
        self.g.ao_ler = lambda: controle.travar(self.con, self.rel, "no meio", "nei")
        with self.assertRaisesRegex(Bloqueado, "kill_switch"):
            self.executar(a)
        self.assertEqual(self.g.escritas, [])

    def test_escritas_por_dia(self):
        a = self.negativa()
        self.con.execute("UPDATE ajustes SET enviada_em=NULL")
        for i in range(self.lim["escritas_por_dia"]):
            self.con.execute("INSERT INTO ajustes(cliente_id,tipo,campanha_id,alvo_json,hash,estado,origem,justificativa,criada_em,atualizada_em,"
                             "valida_ate,enviada_em) VALUES ('T1','negativar','1003','{}',?,'confirmada','t','t','t','t','t',?)", (str(i), iso(self.rel.agora())))
        with self.assertRaisesRegex(Bloqueado, "escritas_por_dia"):
            self.executar(a)

    def test_nao_pausa_a_ultima_palavra(self):
        a = self.sugestoes()[("pausar_palavra", "sérum caro")]
        self.aprovar(a)
        self.g.p[0]["status"] = "PAUSADO"
        self.assertEqual(self.executar(a), "falhou")
        self.assertEqual(self.g.escritas, [])

    def test_lance(self):
        p = lambda v, ref=K1: pesquisa.propor(self.con, self.rel, "T1", "mudar_lance", "1003", {"ref": ref, "lance_centavos": v}, "humano", "t")
        for v, motivo in ((121, "variacao_max"), (501, "lance_max"), (0, "lance_invalido"), (1.5, "lance_invalido")):
            with self.assertRaisesRegex(Bloqueado, motivo):
                p(v, K2 if v == 501 else K1)
        r = p(120)
        a = self.con.execute("SELECT * FROM ajustes WHERE id=?", (r["ajuste"],)).fetchone()
        self.aprovar(a)
        self.g.p[0]["lance_centavos"] = 110  # alguém mexeu por fora
        self.assertEqual(self.executar(a), "falhou")
        self.assertEqual(self.g.escritas, [])

    def test_sem_permissao_rebaixa(self):
        a = self.negativa()
        self.g.erro = ErroPermissao("x", 403, {})
        self.assertEqual(self.executar(a), "falhou")
        self.assertEqual(controle.modo(self.con), "al3")

    def test_leitura_falha_preserva_o_que_havia(self):
        self.g.reparticao = lambda *a: (_ for _ in ()).throw(ErroTransitorio("500", 500, {}))
        self.con.execute("DELETE FROM meta WHERE chave='pesquisa_lida_em'")
        r = pesquisa.rodar(self.con, self.rel, "T1", self.g, CONTA, self.lim)
        self.assertEqual(r["coleta"]["motivo"], "ErroTransitorio")
        self.assertEqual(len(pesquisa.soma(self.con, self.rel, "termo", 14)), 4)


if __name__ == "__main__":
    unittest.main()
