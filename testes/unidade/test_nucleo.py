"""Núcleo financeiro sem rede: relógio fixo + adaptador falso em memória."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from trafego import controle, executor, limites
from trafego.adaptadores.base import Adaptador, ErroIncerto, ErroToken
from trafego.base import Bloqueado, abrir, auditar, conferir_cadeia, hash_ledger
from trafego.relogio import RelogioFixo, iso


class FalsoAd(Adaptador):
    plataforma = "meta"

    def __init__(self, mundo):
        super().__init__("http://falso", "SIMTOKEN-T", "simulado")
        self.m = mundo
        self.envios = []
        self.incerto_proximo = 0
        self.erro = None

    def listar(self, conta):
        return [{"entidade_id": k, "tipo": "campanha" if k.startswith("C") else "anuncio", "status": v["status"],
                 "orcamento_centavos": v.get("orc")} for k, v in self.m.items()]

    def ler(self, conta, ent):
        if getattr(self, "ao_ler", None):
            self.ao_ler()
        e = self.m[ent["entidade_id"]]
        return {"status": e["status"], "orcamento_centavos": e.get("orc")}

    def escrever(self, conta, ent, status=None, orcamento_centavos=None, chave=None):
        if self.erro:
            raise self.erro
        self.envios.append(chave)
        e = self.m[ent["entidade_id"]]
        if status:
            e["status"] = status
        if orcamento_centavos is not None:
            e["orc"] = orcamento_centavos
        if self.incerto_proximo:
            self.incerto_proximo -= 1
            raise ErroIncerto("timeout simulado")


LIM = {"cliente": "T1", "moeda": "BRL", "teto_diario_centavos": 100_000, "teto_mensal_centavos": 2_000_000,
       "por_plataforma": {"meta": {"teto_diario_centavos": 100_000}}, "teto_campanha_diario_centavos": 30_000,
       "variacao_max_pct": 20, "intervalo_min_horas": 72, "escritas_por_dia": 5,
       "fator_estouro": {"meta": 1.75, "google": 2.0}, "dado_max_idade_horas": 3,
       "autonomia": {"pausar": "al5", "ativar": "al4", "reduzir": "al5", "aumentar": "al4"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TRAFEGO_DADOS"] = self.tmp.name + "/dados"
        os.environ["TRAFEGO_CLIENTES"] = self.tmp.name + "/clientes"
        Path(self.tmp.name, "clientes", "T1").mkdir(parents=True)
        self.escrever_limites(LIM)
        self.rel = RelogioFixo("2026-12-10T10:00:00-03:00")
        self.con = abrir("T1")
        limites.aprovar(self.con, self.rel, "T1", "nei")
        self.con.execute("INSERT INTO meta(chave, valor) VALUES ('modo','al4') ON CONFLICT(chave) DO UPDATE SET valor='al4'")
        self.mundo = {"C1": {"status": "ATIVO", "orc": 20_000}, "C2": {"status": "ATIVO", "orc": 20_000},
                      "A1": {"status": "ATIVO"}}
        self.snap()
        self.ad = FalsoAd(self.mundo)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def escrever_limites(self, lim):
        Path(self.tmp.name, "clientes", "T1", "limites.json").write_text(json.dumps(lim))

    def snap(self, valido=True, motivo=None):
        c = self.con
        cur = c.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, motivo, origem) VALUES ('meta',?,?,?, 'simulado')",
                        (iso(self.rel.agora()), 1 if valido else 0, motivo))
        sid = cur.lastrowid
        for eid, e in self.mundo.items():
            tipo = "campanha" if eid.startswith("C") else "anuncio"
            c.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, pai_id, status, status_plataforma, "
                      "orcamento_centavos, snapshot_id, origem) VALUES ('meta',?,?,?,?,?,?,?,?,?, 'simulado') "
                      "ON CONFLICT(plataforma, entidade_id) DO UPDATE SET status=excluded.status, "
                      "orcamento_centavos=excluded.orcamento_centavos, snapshot_id=excluded.snapshot_id",
                      (eid, tipo, "act_SIM-T", eid, "C1" if tipo == "anuncio" else None, e["status"], e["status"],
                       e.get("orc"), sid))
        return sid

    def aprovada(self, verbo, ent, alvo=None):
        r = executor.propor(self.con, self.rel, "T1", "meta", ent, verbo, alvo, "humano", "teste", LIM_FULL)
        if r["estado"] == "validada" and r["motivo"] == "aguardando_aprovacao":
            a = self.con.execute("SELECT * FROM aprovacoes WHERE op_id=?", (r["op"],)).fetchone()
            executor.decidir(self.con, self.rel, a["id"], a["hash_op"], "nei", "teste", "aprovada", ["nei"])
        return r["op"]


LIM_FULL = None  # preenchido abaixo (limites com padrões)


def setUpModule():
    global LIM_FULL
    LIM_FULL = {**limites.PADRAO, **LIM}


class TestLimites(Base):
    def test_aumento_acima_de_20pct_bloqueia(self):
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "aumentar", 24_100, "humano", "x", LIM_FULL)
        self.assertEqual((r["estado"], r["motivo"]), ("rejeitada", "variacao_max"))

    def test_aumento_dentro_passa(self):
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "aumentar", 24_000, "humano", "x", LIM_FULL)
        self.assertEqual(r["estado"], "validada")

    def test_teto_diario_com_fator_de_estouro(self):
        lim = dict(LIM, teto_diario_centavos=75_000)  # 2 × 20000 × 1,75 = 70000; aumentar C1 p/ 24000 -> 77000
        self.escrever_limites(lim)
        limites.aprovar(self.con, self.rel, "T1", "nei")
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "aumentar", 24_000, "humano", "x")
        self.assertEqual(r["motivo"], "limite_diario")

    def test_limites_adulterados_bloqueia(self):
        self.escrever_limites(dict(LIM, teto_diario_centavos=999_999_999))
        with self.assertRaises(Bloqueado) as cm:
            limites.exigir_aprovados(self.con, "T1")
        self.assertEqual(cm.exception.motivo, "hash_limites")

    def test_pendente_reserva_o_envelope(self):
        lim = dict(LIM, teto_diario_centavos=78_000)
        self.escrever_limites(lim)
        limites.aprovar(self.con, self.rel, "T1", "nei")
        op1 = self.aprovada("aumentar", "C1", 24_000)  # 77000 cabe
        self.con.execute("UPDATE operacoes SET estado='reservada' WHERE id=?", (op1,))
        r = executor.propor(self.con, self.rel, "T1", "meta", "C2", "aumentar", 24_000, "humano", "x")
        self.assertEqual(r["motivo"], "limite_diario")  # 2 aumentos pendentes = 84000 > 78000

    def test_intervalo_minimo(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.assertEqual(executor.executar(self.con, self.rel, "T1", op, self.ad, "act"), "confirmada")
        self.mundo["C1"]["orc"] = 18_000
        self.snap()
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "reduzir", 16_000, "humano", "x")
        self.assertEqual(r["motivo"], "intervalo_min")
        self.rel.avancar(horas=73)
        self.snap()
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "reduzir", 16_000, "humano", "x")
        self.assertNotEqual(r["estado"], "rejeitada")

    def test_dinheiro_nunca_float(self):
        r = executor.propor
        with self.assertRaises(Bloqueado):
            r(self.con, self.rel, "T1", "meta", "C1", "aumentar", 21000.5, "humano", "x")


class TestExecutor(Base):
    def test_idempotente_tres_execucoes_um_envio(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        for _ in range(3):
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(len(self.ad.envios), 1)

    def test_incerta_reconcilia_sem_reenviar(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.ad.incerto_proximo = 1
        st = executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(st, "confirmada")  # aplicada de fato; reconciliação leu e confirmou
        self.assertEqual(len(self.ad.envios), 1)

    def test_incerta_nao_aplicada_vira_falhou(self):
        op = self.aprovada("reduzir", "C1", 18_000)

        class Perde(FalsoAd):
            def escrever(s, *a, **k):
                s.envios.append(k.get("chave"))
                raise ErroIncerto("perdeu")
        ad = Perde(self.mundo)
        st = executor.executar(self.con, self.rel, "T1", op, ad, "act")
        self.assertEqual(st, "falhou")
        self.assertEqual(len(ad.envios), 1)
        self.assertEqual(executor.executar(self.con, self.rel, "T1", op, ad, "act"), "falhou")
        self.assertEqual(len(ad.envios), 1)

    def test_shadow_nao_executa(self):
        self.con.execute("UPDATE meta SET valor='shadow' WHERE chave='modo'")
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "reduzir", 18_000, "humano", "x")
        self.con.execute("UPDATE operacoes SET estado='aprovada' WHERE id=?", (r["op"],))
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", r["op"], self.ad, "act")
        self.assertEqual((cm.exception.motivo, cm.exception.codigo), ("BLOQUEADO modo_shadow", 5))
        self.assertEqual(self.ad.envios, [])

    def test_kill_switch_bloqueia_e_retomar_exige_frase(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        controle.travar(self.con, self.rel, "teste", "nei")
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(cm.exception.codigo, 4)
        with self.assertRaises(Bloqueado):
            controle.retomar(self.con, self.rel, "T1", "nei", None, ["nei"])
        with self.assertRaises(Bloqueado):
            controle.retomar(self.con, self.rel, "T1", "intruso", "RETOMAR T1", ["nei"])
        controle.retomar(self.con, self.rel, "T1", "nei", "RETOMAR T1", ["nei"])
        self.assertIsNone(controle.travado(self.con))

    def test_kill_switch_global_por_arquivo(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        controle.travar_global(self.rel, "tudo", "nei")
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(cm.exception.motivo, "BLOQUEADO kill_switch")

    def test_pausar_tudo(self):
        r = executor.pausar_tudo(self.con, self.rel, "T1", {"meta": (self.ad, "act")}, "nei")
        self.assertEqual(r["pausadas"], 2)
        self.assertTrue(all(self.mundo[c]["status"] == "PAUSADO" for c in ("C1", "C2")))

    def test_dado_velho_bloqueia(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.rel.avancar(horas=4)
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(cm.exception.motivo, "BLOQUEADO dados_velhos")

    def test_snapshot_invalido_bloqueia(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.snap(valido=False, motivo="inconsistente: gasto diminuiu")
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(cm.exception.motivo, "BLOQUEADO inconsistente")

    def test_deriva_nao_envia(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.mundo["C1"]["orc"] = 25_000  # alguém mexeu por fora
        self.assertEqual(executor.executar(self.con, self.rel, "T1", op, self.ad, "act"), "falhou")
        self.assertEqual(self.ad.envios, [])

    def test_token_expirado_na_escrita_rebaixa(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.ad.erro = ErroToken("expirou")
        self.assertEqual(executor.executar(self.con, self.rel, "T1", op, self.ad, "act"), "falhou")
        self.assertEqual(controle.modo(self.con), "al3")

    def test_promocao_so_por_humano(self):
        with self.assertRaises(Bloqueado):
            controle.definir_modo(self.con, self.rel, "al5", "sistema:auto")
        self.assertFalse(controle.rebaixar(self.con, self.rel, "al5", "subir não pode"))


class TestRecuperacao(Base):
    def test_juiz_nao_repropoe_o_mesmo(self):
        a = executor.propor(self.con, self.rel, "T1", "meta", "C1", "reduzir", 18_000, "juiz", "x")
        self.snap()  # novo snapshot = nova chave; mesmo assim não duplica
        b = executor.propor(self.con, self.rel, "T1", "meta", "C1", "reduzir", 18_000, "juiz", "x")
        self.assertEqual(b["motivo"], "ja_existe_aberta")
        n = self.con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0]
        self.assertEqual(n, 1)

    def test_varredura_pos_queda(self):
        op1 = self.aprovada("reduzir", "C1", 18_000)
        op2 = self.aprovada("reduzir", "C2", 18_000)
        # op1: caiu depois de enviar (plataforma aplicou); op2: caiu depois de reservar (nunca saiu)
        self.mundo["C1"]["orc"] = 18_000
        self.con.execute("UPDATE operacoes SET estado='enviada' WHERE id=?", (op1,))
        self.con.execute("UPDATE operacoes SET estado='reservada' WHERE id=?", (op2,))
        r = executor.varrer_em_voo(self.con, self.rel, "T1", {"meta": (self.ad, "act")})
        est = dict(self.con.execute("SELECT id, estado FROM operacoes").fetchall())
        self.assertEqual((est[op1], est[op2]), ("confirmada", "aprovada"))
        self.assertEqual(self.ad.envios, [])  # nada reenviado na varredura
        self.assertEqual(r, {"enviadas": 1, "reservadas": 1})


class TestDefeitosRevisor(Base):
    def test_5xx_na_escrita_vira_incerta_e_reconcilia(self):
        from trafego.adaptadores.base import ErroTransitorio, Http
        op = self.aprovada("reduzir", "C1", 18_000)

        class Aplica5xx(FalsoAd):
            def escrever(s, conta, ent, status=None, orcamento_centavos=None, chave=None):
                s.envios.append(chave)
                s.m[ent["entidade_id"]]["orc"] = orcamento_centavos
                raise ErroIncerto("502 depois de aplicar")  # o Http converte 5xx de escrita em ErroIncerto
        ad = Aplica5xx(self.mundo)
        self.assertEqual(executor.executar(self.con, self.rel, "T1", op, ad, "act"), "confirmada")
        # e o Http de fato converte: escrita com 5xx -> ErroIncerto
        h = Http(tentativas_leitura=1)
        h._uma = lambda *a: (502, {"error": {"message": "x"}}, {})
        with self.assertRaises(ErroIncerto):
            h.pedir("POST", "http://x", b"", {}, True, lambda st, d: ErroTransitorio("5xx", st, d))

    def test_trava_durante_a_leitura_nao_envia(self):
        op = self.aprovada("reduzir", "C1", 18_000)
        self.ad.ao_ler = lambda: (controle.travar(self.con, self.rel, "parou no meio", "nei"), setattr(self.ad, "ao_ler", None))
        with self.assertRaises(Bloqueado) as cm:
            executor.executar(self.con, self.rel, "T1", op, self.ad, "act")
        self.assertEqual(cm.exception.codigo, 4)
        self.assertEqual(self.ad.envios, [])

    def test_aumentar_nunca_automatico_mesmo_al5(self):
        self.escrever_limites(dict(LIM, autonomia={"pausar": "al5", "ativar": "al5", "reduzir": "al5", "aumentar": "al5"}))
        limites.aprovar(self.con, self.rel, "T1", "nei")
        self.con.execute("UPDATE meta SET valor='al5' WHERE chave='modo'")
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "aumentar", 22_000, "juiz", "x")
        self.assertEqual(r["motivo"], "aguardando_aprovacao")

    def test_teto_mensal_trava_gasto_em_curso(self):
        from trafego import coletor
        lim = {**limites.PADRAO, **LIM, "teto_mensal_centavos": 50_000}
        sid = self.con.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]
        for d in ("2026-12-01", "2026-12-05", "2026-12-10"):
            self.con.execute("INSERT INTO metricas_dia VALUES ('meta','C1',?,20000,1,1,0,NULL,?,?, 'simulado')",
                             (d, sid, iso(self.rel.agora())))
        r = coletor.conferir_estouro(self.con, self.rel, "meta", "2026-12-10", lim)
        self.assertTrue(any("total_mes" in a for a in r["achados"]))
        self.assertTrue(controle.travado(self.con))


class TestConferencia(Base):
    def test_teto_por_plataforma_trava(self):
        from trafego import coletor
        lim = {**limites.PADRAO, **LIM, "por_plataforma": {"meta": {"teto_diario_centavos": 30_000}}}
        sid = self.con.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]
        for c in ("C1", "C2"):
            self.con.execute("INSERT INTO metricas_dia VALUES ('meta',?,'2026-12-10',18000,1,1,0,NULL,?,?, 'simulado')",
                             (c, sid, iso(self.rel.agora())))
        r = coletor.conferir_estouro(self.con, self.rel, "meta", "2026-12-10", lim)
        self.assertTrue(any("plataforma_dia" in a for a in r["achados"]))
        self.assertTrue(controle.travado(self.con))

    def test_parada_pausa_o_que_a_plataforma_diz_ativo(self):
        self.con.execute("UPDATE entidades SET status='PAUSADO' WHERE entidade_id='C2'")  # banco desatualizado
        r = executor.pausar_tudo(self.con, self.rel, "T1", {"meta": (self.ad, "act")}, "nei")
        self.assertEqual(self.mundo["C2"]["status"], "PAUSADO")
        self.assertEqual(r["pausadas"], 2)

    def test_duas_paradas_no_mesmo_segundo(self):
        executor.pausar_tudo(self.con, self.rel, "T1", {"meta": (self.ad, "act")}, "nei")
        self.mundo["C1"]["status"] = "ATIVO"
        self.con.execute("UPDATE entidades SET status='ATIVO' WHERE entidade_id='C1'")
        r = executor.pausar_tudo(self.con, self.rel, "T1", {"meta": (self.ad, "act")}, "nei")  # mesmo relógio
        self.assertEqual(r["pausadas"], 1)


class TestAprovacao(Base):
    def _pend(self):
        r = executor.propor(self.con, self.rel, "T1", "meta", "C1", "aumentar", 22_000, "humano", "x")
        return self.con.execute("SELECT * FROM aprovacoes WHERE op_id=?", (r["op"],)).fetchone()

    def test_hash_errado(self):
        a = self._pend()
        with self.assertRaises(Bloqueado) as cm:
            executor.decidir(self.con, self.rel, a["id"], "x", "nei", "t", "aprovada", ["nei"])
        self.assertEqual(cm.exception.motivo, "RECUSADO hash")

    def test_vencida(self):
        a = self._pend()
        self.rel.avancar(minutos=31)
        with self.assertRaises(Bloqueado) as cm:
            executor.decidir(self.con, self.rel, a["id"], a["hash_op"], "nei", "t", "aprovada", ["nei"])
        self.assertEqual(cm.exception.motivo, "RECUSADO validade")

    def test_reuso_e_remetente(self):
        a = self._pend()
        with self.assertRaises(Bloqueado) as cm:
            executor.decidir(self.con, self.rel, a["id"], a["hash_op"], "outro", "t", "aprovada", ["nei"])
        self.assertEqual(cm.exception.motivo, "RECUSADO remetente")
        executor.decidir(self.con, self.rel, a["id"], a["hash_op"], "nei", "t", "aprovada", ["nei"])
        with self.assertRaises(Bloqueado) as cm:
            executor.decidir(self.con, self.rel, a["id"], a["hash_op"], "nei", "t", "aprovada", ["nei"])
        self.assertEqual(cm.exception.motivo, "RECUSADO ja_consumida")


class TestAuditoria(Base):
    def test_cadeia_e_so_acrescimo(self):
        for i in range(5):
            self.con.execute("BEGIN IMMEDIATE")
            auditar(self.con, self.rel, "x", {"i": i})
            self.con.execute("COMMIT")
        ok, n, _ = conferir_cadeia(self.con)
        self.assertTrue(ok)
        with self.assertRaises(sqlite3.DatabaseError):
            self.con.execute("UPDATE auditoria SET dados='{}' WHERE id=1")
        with self.assertRaises(sqlite3.DatabaseError):
            self.con.execute("DELETE FROM auditoria")
        self.assertEqual(len(hash_ledger(self.con)), 64)

    def test_banco_de_outro_cliente_recusado(self):
        import shutil
        self.con.execute("PRAGMA wal_checkpoint(FULL)")
        p = Path(os.environ["TRAFEGO_DADOS"]) / "T2"
        p.mkdir(parents=True)
        shutil.copy(Path(os.environ["TRAFEGO_DADOS"]) / "T1" / "trafego.db", p / "trafego.db")
        with self.assertRaises(Bloqueado):
            abrir("T2")


if __name__ == "__main__":
    unittest.main()


class TestIaIsolada(unittest.TestCase):
    def test_comando_da_ia_sem_ferramentas_mcp_nem_settings(self):
        import subprocess as sp
        from unittest import mock
        from trafego import ia
        os.environ["TRAFEGO_SEGREDOS"] = "/caminho/secreto"
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.executescript("CREATE TABLE entidades(plataforma, entidade_id, tipo, nome, pai_id, status, orcamento_centavos);"
                          "CREATE TABLE metricas_dia(plataforma, entidade_id, gasto_centavos, conversoes, cliques, impressoes);")
        with mock.patch.object(sp, "run", return_value=sp.CompletedProcess([], 0, '{"propostas": []}', "")) as m:
            ia.pedir_propostas(con, "assinatura")
        args, kw = m.call_args
        cmd = args[0]
        for x in ("--tools=", "--strict-mcp-config", "--setting-sources="):
            self.assertIn(x, cmd)
        self.assertIn("DADOS", kw["input"])
        self.assertFalse(any(k.startswith("TRAFEGO") for k in kw["env"]))
