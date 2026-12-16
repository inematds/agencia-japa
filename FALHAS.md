# FALHAS

| data | o que quebrou | menor correção | prompt \| infra |
|---|---|---|---|
| 16/12/2026 | sugestão que vencia sem resposta era tratada como recusa e sumia por 14 dias | só `rejeitada` silencia; `expirada` volta na leitura seguinte; validade 24 h → 72 h (`trafego/pesquisa.py`) | prompt |
| 16/12/2026 | valor negativo pequeno saía errado no relatório (−150 centavos → "R$ -2,50") | sinal separado do valor em `ciclo._r`, com teste | prompt |
| 16/12/2026 | S3 (48 h na VPS7) deu `ciclos_validos=0.0%`: o laço avançava o relógio em fração de hora e o simulador só aceita hora inteira (HTTP 400 em todo ciclo); os contêineres seguiram "healthy" e só se viu no fim | acumular e avançar hora inteira (`daemon.py`) + `test_daemon.py` (576 ciclos contra o simulador); na próxima medição, rodar `trafego saude --janela 1h` depois da 1ª hora | prompt |
| 15/12/2026 | Guia v0.3.0 dizia que a criação estava "no simulador" enquanto o painel de teste online seguia na versão antiga (VPS7 congelada pelas 48 h); fonte do número de criação não cobria o dia | dizer onde funciona hoje (simulação local) e quando chega ao painel online; seção própria no VALIDACAO.md por versão; bilhete do vigia atualiza a VPS depois | prompt |
| 15/12/2026 | README EN e ES com o título "What it does"/"Qué hace" duplicado (tradução repetiu a linha) | título único; conferir `grep -c '^## '` repetido nos 3 READMEs ao traduzir | prompt |
| 14/12/2026 | Portão de dados velhos marcava inválido no 1º dia (sem "ontem") e quando o anúncio ativo estava em campanha pausada | instalação adianta 30 h o relógio simulado; portão olha só campanhas ativas | prompt |
| 14/12/2026 | `trafego integridade` abria o banco para escrita e falhava em cópia restaurada só leitura | abrir `mode=ro`, e `immutable=1` na cópia | prompt |
| 14/12/2026 | e2e: critério "pausa antes de 72 h" media a idade errada (anúncios do simulador nascem com 10 dias) | critério = pausa "sem conversão" de anúncio que converteu na janela | prompt |
| 14/12/2026 | Conta de exposição ignorava a própria operação hipotética (mesmo id do `ignorar_op`), deixando aumento furar o teto diário | pular `ignorar_op` só nas pendentes, nunca na hipotética (`limites.orcamentos_efetivos`) + teste | prompt |
| 14/12/2026 | Cópia de arquivo `.db` sem o `-wal` perde as últimas escritas | backup usa `sqlite3 .backup` (cópia consistente) e confere `integrity_check` | infra |
| 14/12/2026 | `codex exec "<prompt>"` em segundo plano travou esperando stdin | passar o pedido por stdin: `codex exec … - < pedido.md` | infra |
