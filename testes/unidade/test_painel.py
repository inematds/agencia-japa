"""Painel: autenticação, isolamento entre clientes, CSRF, aprovação e parada (sem simulador: relógio real)."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path


class TestPainel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        b = cls.tmp.name
        os.environ.update({"TRAFEGO_DADOS": f"{b}/dados", "TRAFEGO_CLIENTES": f"{b}/clientes",
                           "TRAFEGO_SEGREDOS": f"{b}/segredos", "TRAFEGO_RELOGIO": "real",
                           "TRAFEGO_COOKIE_SEGURO": "0"})
        from fastapi.testclient import TestClient
        from painel import app as painel
        from trafego.relogio import RelogioReal
        from trafego.semear import semear
        from trafego.base import abrir, gravar_json_atomico, dir_dados
        from trafego.relogio import iso
        rel = RelogioReal()
        for c in ("SIM-A", "SIM-B"):
            semear(c, rel, modo="al4")
        # uma campanha conhecida em SIM-A para a aprovação
        con = abrir("SIM-A")
        sid = con.execute("INSERT INTO snapshots(plataforma, coletado_em, valido, origem) VALUES ('google',?,1,'simulado')",
                          (iso(rel.agora()),)).lastrowid
        con.execute("INSERT INTO entidades(plataforma, entidade_id, tipo, conta_id, nome, status, status_plataforma, "
                    "orcamento_centavos, orcamento_ref, snapshot_id, origem) VALUES ('google','1001','campanha','SIM-G-A1',"
                    "'SIMULADO Pesquisa 1','ATIVO','ENABLED',5000,'customers/SIM-G-A1/campaignBudgets/2001',?, 'simulado')", (sid,))
        con.close()
        us = {"nei": {"hash": painel.hash_senha("senha-do-nei-123"), "papel": "admin"},
              "cliente-a": {"hash": painel.hash_senha("senha-cliente-a-1"), "papel": "cliente:SIM-A"},
              "admin": {"hash": painel.hash_senha(painel.SENHA_DEMO), "papel": "admin"}}
        gravar_json_atomico(dir_dados() / "usuarios.json", us)
        cls.painel = painel
        cls.TestClient = TestClient

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, usuario=None, senha=None):
        c = self.TestClient(self.painel.app, follow_redirects=False)
        if usuario:
            r = c.post("/login", data={"usuario": usuario, "senha": senha})
            self.assertEqual(r.status_code, 303, r.text[:200])
        return c

    def csrf(self, c, caminho):
        return re.search(r'name="csrf" value="([^"]+)"', c.get(caminho).text).group(1)

    def test_sem_sessao_redireciona(self):
        r = self.cli().get("/")
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"))

    def test_senha_demo_so_na_simulacao(self):
        import os
        self.cli("admin", self.painel.SENHA_DEMO)  # simulação: entra
        os.environ["TRAFEGO_PERMITE_REAL"] = "1"
        try:
            r = self.cli().post("/login", data={"usuario": "admin", "senha": self.painel.SENHA_DEMO})
            self.assertEqual(r.status_code, 403)
            self.assertNotIn("set-cookie", r.headers)
            self.cli("nei", "senha-do-nei-123")  # senha própria segue valendo no real
        finally:
            os.environ.pop("TRAFEGO_PERMITE_REAL", None)

    def test_senha_errada(self):
        r = self.cli().post("/login", data={"usuario": "nei", "senha": "errada"})
        self.assertEqual(r.status_code, 401)

    def test_cookie_adulterado(self):
        c = self.cli("cliente-a", "senha-cliente-a-1")
        v = c.cookies.get("japa_sessao")
        corpo, mac = v.rsplit(".", 1)
        import base64
        d = json.loads(base64.urlsafe_b64decode(corpo))
        d["p"] = "admin"
        falso = base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":")).encode()).decode() + "." + mac
        c2 = self.cli()
        c2.cookies.set("japa_sessao", falso)
        self.assertEqual(c2.get("/operacao").status_code, 303)

    def test_cliente_nao_ve_outro_cliente(self):
        c = self.cli("cliente-a", "senha-cliente-a-1")
        self.assertEqual(c.get("/clientes/SIM-A").status_code, 200)
        self.assertEqual(c.get("/clientes/SIM-B").status_code, 403)
        self.assertEqual(c.get("/clientes/SIM-B/relatorio").status_code, 403)
        self.assertEqual(c.get("/operacao").status_code, 403)
        tok = self.csrf(c, "/clientes/SIM-A")
        self.assertEqual(c.post("/clientes/SIM-B/parar", data={"csrf": tok}).status_code, 403)

    def test_post_sem_csrf(self):
        c = self.cli("nei", "senha-do-nei-123")
        self.assertEqual(c.post("/clientes/SIM-A/parar", data={"csrf": "x"}).status_code, 403)

    def test_aprovar_pelo_painel(self):
        from trafego import executor
        from trafego.base import abrir
        from trafego.relogio import RelogioReal
        con = abrir("SIM-A")
        r = executor.propor(con, RelogioReal(), "SIM-A", "google", "1001", "reduzir", 4500, "humano", "teste painel")
        a = con.execute("SELECT * FROM aprovacoes WHERE op_id=?", (r["op"],)).fetchone()
        con.close()
        c = self.cli("nei", "senha-do-nei-123")
        tok = self.csrf(c, "/clientes/SIM-A")
        rr = c.post(f"/clientes/SIM-A/aprovacoes/{a['id']}", data={"csrf": tok, "hash_op": a["hash_op"], "decisao": "aprovada"})
        self.assertEqual(rr.status_code, 303)
        con = abrir("SIM-A")
        st = con.execute("SELECT estado FROM operacoes WHERE id=?", (r["op"],)).fetchone()["estado"]
        usuario = con.execute("SELECT usuario, canal FROM aprovacoes WHERE id=?", (a["id"],)).fetchone()
        con.close()
        self.assertEqual(st, "aprovada")
        self.assertEqual((usuario["usuario"], usuario["canal"]), ("nei", "painel"))

    def test_parar_trava_na_hora_e_deixa_pedido(self):
        from trafego import controle
        from trafego.base import abrir, dir_dados
        c = self.cli("cliente-a", "senha-cliente-a-1")
        tok = self.csrf(c, "/clientes/SIM-A")
        self.assertEqual(c.post("/clientes/SIM-A/parar", data={"csrf": tok, "motivo": "teste"}).status_code, 303)
        con = abrir("SIM-A")
        self.assertTrue(controle.travado(con))
        con.close()
        self.assertTrue(list((dir_dados() / "pedidos").glob("parar-SIM-A-*.json")))
        # cliente não retoma: só admin com a frase
        tok = self.csrf(c, "/clientes/SIM-A")
        c.post("/clientes/SIM-A/retomar", data={"csrf": tok, "confirmacao": "RETOMAR SIM-A"})
        con = abrir("SIM-A")
        self.assertTrue(controle.travado(con))
        con.close()
        n = self.cli("nei", "senha-do-nei-123")
        tok = self.csrf(n, "/clientes/SIM-A")
        n.post("/clientes/SIM-A/retomar", data={"csrf": tok, "confirmacao": "RETOMAR SIM-A"})
        con = abrir("SIM-A")
        self.assertFalse(controle.travado(con))
        con.close()

    def test_cabecalhos_de_seguranca(self):
        r = self.cli().get("/login")
        self.assertEqual(r.headers["x-frame-options"], "DENY")
        self.assertIn("frame-ancestors 'none'", r.headers["content-security-policy"])


if __name__ == "__main__":
    unittest.main()
