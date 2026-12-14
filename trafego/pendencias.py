"""Gera VALIDAR-COM-CHAVES.md: o que só se prova com a plataforma real, com o comando e o portão do Nei."""
from __future__ import annotations

ITENS = [
    ("V1", "Chave de LEITURA do Meta (usuário do sistema, só ads_read) e sonda", "R1",
     "trafego sonda --cliente <id> --plataforma meta"),
    ("V2", "Gravar respostas reais de leitura do Meta e comparar com o contrato do simulador", "R1",
     "trafego contrato --gravar --comparar --cliente <id> --plataforma meta → divergencias=0"),
    ("V3", "Credencial do Google Ads (projeto Cloud com nível Explorer, OAuth, conta gerente) e sonda", "R1",
     "trafego sonda --cliente <id> --plataforma google"),
    ("V4", "Gravar respostas reais do Google e comparar com o contrato", "R1", "trafego contrato --gravar --comparar --cliente <id> --plataforma google → divergencias=0"),
    ("V5", "Coleta real conferida com o export do Gerenciador/Google Ads", "R1",
     "trafego conferir --cliente <id> --plataforma meta --csv <export> → campanhas_fora_de_1pct=0"),
    ("V6", "14 dias de shadow real: propostas registradas e avaliadas, nenhuma 'prejudicial?' sem explicação", "R2",
     "painel › Shadow; trafego relatorio por 14 dias"),
    ("V7", "Vereditos do juiz sobre a conta real batem com a decisão do Nei em ≥ 80% de 10 casos", "R2",
     "trafego juiz --cliente <real> + planilha de conferência"),
    ("V7b", "Meta: nível de acesso completo da Marketing API (500 chamadas/15 dias, erro < 15%, App Review) antes do AL4", "R3",
     "painel do app Meta"),
    ("V8", "Limites assinados pelo Nei (teto diário, mensal, por campanha, % por mudança, o que nunca é automático)", "R3",
     "trafego limites --cliente <real> --conferir → aprovado=sim"),
    ("V9", "Chave de ESCRITA + teto nativo da plataforma (spend cap da conta / orçamento) configurado", "R3",
     "trafego sonda --cliente <id> --plataforma meta (conta ativa) + spend_cap conferido no Gerenciador"),
    ("V10", "Canário: numa campanha de teste ATIVA com orçamento mínimo, reduzir 1 centavo e ler de volta", "R3",
     "trafego propor --verbo reduzir --alvo <orc-1> ... && trafego aprovar ... && trafego executar --op <id> → confirmada"),
    ("V11", "Kill switch na conta real: registro de atividade da plataforma mostra as pausas", "R3",
     "trafego parar --cliente <real> + print do registro conferido pelo Nei"),
    ("V12", "Primeira operação real aprovada pelo painel e confirmada por leitura de volta", "R3",
     "painel › Aprovações"),
    ("V13", "Fator de estouro real (gasto/orçamento diário) medido e comparado com o parâmetro", "R3",
     "alertas de estouro (fator_medido) no painel por 7 dias"),
    ("V14", "Aprovação e alertas pelo bot do Telegram com token real (G3)", "G3",
     "NÃO implementado: aprovação só pelo painel (decisão do Nei, 14/12/2026); o simulador já tem o Telegram falso para quando entrar"),
    ("V15", "Pista da IA pela assinatura na VPS (login do Nei) ou só na máquina local", "R5",
     "TRAFEGO_IA_MOTOR=assinatura trafego ia --cliente <real>"),
    ("V16", "Cliente terceiro: contrato, LGPD, verificação do negócio e acesso avançado no Meta", "R6",
     "documentação do cliente"),
]


def gerar() -> str:
    linhas = ["# Validar com chaves reais (marco R)", "",
              "Tudo abaixo NÃO foi validado: o sistema foi provado só contra o simulador. Cada item exige a autorização",
              "do Nei para aquele serviço e finalidade (portão indicado). Ordem recomendada = ordem da tabela.", "",
              "Trocar uma plataforma de um cliente para real: `operacao/modo.sh real <meta|google> <cliente>` (exige as",
              "chaves em `segredos/<cliente>.json` e `TRAFEGO_PERMITE_REAL=1`; o cliente nasce em SHADOW).", "",
              "| # | O que provar | Portão | Como provar |", "|---|---|---|---|"]
    for i, o, g, c in ITENS:
        linhas.append(f"| {i} | {o} | {g} | `{c}` |")
    linhas += ["", "Portões: R1 chaves de leitura · R2 fim do shadow · R3 limites + chave de escrita · R5 login da",
               "assinatura na VPS · R6 cliente terceiro · G3 bot do Telegram.", ""]
    return "\n".join(linhas)
