# FALHAS

| data | o que quebrou | menor correção | prompt \| infra |
|---|---|---|---|
| 14/12/2026 | Conta de exposição ignorava a própria operação hipotética (mesmo id do `ignorar_op`), deixando aumento furar o teto diário | pular `ignorar_op` só nas pendentes, nunca na hipotética (`limites.orcamentos_efetivos`) + teste | prompt |
| 14/12/2026 | Cópia de arquivo `.db` sem o `-wal` perde as últimas escritas | backup usa `sqlite3 .backup` (cópia consistente) e confere `integrity_check` | infra |
| 14/12/2026 | `codex exec "<prompt>"` em segundo plano travou esperando stdin | passar o pedido por stdin: `codex exec … - < pedido.md` | infra |
