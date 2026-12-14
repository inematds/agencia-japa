"""Teste S4 pelo painel em produção (HTTPS): login, PARAR cliente, medir campanhas ativas no simulador até zerar.
Roda na VPS: python3 operacao/teste_painel_https.py <url> <usuario> <arquivo_senha> <cliente>"""
import http.cookiejar
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

url, usuario, arq, cliente = sys.argv[1:5]
senha = open(arq).read().strip()
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def post(caminho, dados):
    return op.open(url + caminho, data=urllib.parse.urlencode(dados).encode(), timeout=20)


def ativas():
    out = subprocess.run(["docker", "exec", "agencia-japa-nucleo-1", "python3", "-c",
                          "import json,urllib.request as u; d=json.load(u.urlopen('http://simulador:8701/__estado?cliente="
                          + cliente + "')); print(d['ativas']['" + cliente + "'])"], capture_output=True, text=True)
    return int(out.stdout.strip())


post("/login", {"usuario": usuario, "senha": senha})
pag = op.open(url + f"/clientes/{cliente}", timeout=20).read().decode()
csrf = re.search(r'name="csrf" value="([^"]+)"', pag).group(1)
antes = ativas()
t0 = time.time()
post(f"/clientes/{cliente}/parar", {"csrf": csrf, "motivo": "teste S4 do botão"})
while time.time() - t0 < 90 and ativas() > 0:
    time.sleep(1)
dt = time.time() - t0
pag = op.open(url + f"/clientes/{cliente}", timeout=20).read().decode()
print(f"ativas_antes={antes} ativas_depois={ativas()} segundos={dt:.1f} painel_mostra_parado={'PARADO' in pag}")
