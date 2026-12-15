# Estado — atualizado 2026-12-15 03:10

## Funciona
- v0.2.0 (marco S) publicado: repo, guia PT/EN/ES, portal, Telegram
- Plano das fases: `PLANO-SIMULACAO-COMPLETA.md` (commit 3f7b770)
- README PT/EN/ES com a seção "Próximas fases" (commit a5a369b)

## Falta
- F1 (em curso): contrato v1.2 do simulador → simulador (agente separado) → adaptadores Meta/Google `criar` → executor verbo `criar` (pacote, referência [ij:xxxx], parcial, nasce pausada) → limites (`criacoes_por_dia`=2, criar fora do intervalo de 72 h) → painel ("Campanhas para criar", "pedir para ativar") → IA gera especificação JSON → cenários C18–C27 → README/guia/PLAYBOOK/SIMULACAO
- F4, F2, F3, F5, F6, F7, F8 (nessa ordem)
- Guia: seção "Próximas fases" + F1 explicada entra junto com o fechamento da F1 (uma rodada de trava + revisor)

## Como retomar (comandos exatos)
```
cd ~/projetos/agencia-japa
python3 -m unittest discover -s testes -t . -q
python3 -m trafego e2e      # 17 ok, hash 9dbaf4ff305597ed
```

Ao retomar/após compactação: ler goal.md → state.md → plan.md → fim de progress.md e failures.md.
