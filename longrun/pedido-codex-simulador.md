Você vai escrever o SIMULADOR do projeto agencia-japa (pasta atual). Trabalhe em português nos comentários.

Leia inteiros e siga à risca (são o contrato congelado; NÃO os altere):
- simulador/contrato/CONTROLE.md
- simulador/contrato/meta/contrato.json
- simulador/contrato/google/contrato.json

Entregue:
1. `simulador/__init__.py` (vazio) e `simulador/servidor.py`: servidor HTTP só com a biblioteca padrão do Python 3.12
   (ThreadingHTTPServer), executável com `python3 -m simulador.servidor --porta 8701 --semente 42 [--estado arq.json] [--host 127.0.0.1]`.
   Implementa Meta (/meta/{versao}/...), Google (/google/{versao}/...), Telegram falso e todos os endpoints de controle
   e cenários do CONTROLE.md, com o modelo de geração descrito (determinístico pela semente, sem usar a hora do sistema).
   Respostas JSON com Content-Type application/json e cabeçalho X-Simulado: 1. Meta aceita token em ?access_token= ou
   Authorization: Bearer; POST da Meta aceita form-urlencoded e JSON. Conte escritas por cabeçalho X-Idempotencia.
   Thread-safe (um lock global no estado basta). Persistência opcional em JSON (gravação atômica: tmp + os.replace).
   Também exponha uma função `criar_servidor(host, porta, semente, estado=None)` que devolve o servidor sem bloquear
   (para os testes subirem em thread).
2. `testes/contrato/test_simulador.py` (unittest, sem dependências externas): sobe o servidor numa porta livre em
   thread e prova, por HTTP com urllib, cada endpoint e cada cenário da tabela do CONTROLE.md, o isolamento entre
   tokens, a paginação, o atraso de conversões (número de dia passado sobe após avançar o relógio), o teto de
   estouro, o determinismo (duas instâncias com a mesma semente e as mesmas chamadas dão o mesmo /__estado) e a
   persistência (reiniciar com --estado mantém o mundo).

Regras: não crie nem altere nada fora de `simulador/` (exceto `simulador/contrato/`, que é proibido mexer) e
`testes/contrato/test_simulador.py`. Não use rede externa. Não instale pacotes. Rode
`python3 -m unittest testes.contrato.test_simulador -v` até passar e termine imprimindo a última linha do resultado.
