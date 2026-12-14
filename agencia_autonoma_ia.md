# Agência autônoma de marketing e vendas com IA

## 1. Objetivo

Construir uma agência digital capaz de pesquisar mercados, planejar campanhas, produzir conteúdo, publicar, medir resultados e melhorar continuamente. A arquitetura deve aproveitar Claude Code, Codex, modelos locais e a infraestrutura INEMA existente, evoluindo de AL3 para AL4 e AL5.

## 2. Estrutura funcional

Uma equipe virtual pode ser organizada em especialistas de pesquisa competitiva, estratégia, copywriting, branding, design, landing pages, vídeo, redes sociais, tráfego pago, desenvolvimento, criação de skills e revisão. Um orquestrador distribui missões, mantém contexto por cliente e encaminha entregas para validação.

```mermaid
flowchart TD
 A[Cliente e briefing] --> B[Orquestrador]
 B --> C[Inteligência e estratégia]
 C --> D[Produção de conteúdo]
 D --> E[Revisão e aprovação]
 E --> F[Distribuição]
 F --> G[Métricas e conversões]
 G --> H[Melhoria contínua]
 H --> B
```

## 3. Departamentos propostos

| Departamento | Responsabilidade |
|---|---|
| Inteligência de mercado | Concorrentes, tendências, oportunidades e fontes verificáveis |
| Estratégia | Oferta, posicionamento, público, planejamento |
| Produção | Textos, imagens, vídeos, páginas e identidade visual |
| Distribuição | Redes sociais, e-mail e campanhas |
| Comercial | Leads, CRM, propostas e atendimento |
| Análise | Conversões, custos, atribuição e rentabilidade |
| Qualidade | Validação, segurança, conformidade e aprovação |
| Evolução | Testes, auditoria e melhoria dos processos |

## 4. Viabilidade técnica e autonomia

Estimativas preliminares de viabilidade de implementação, não taxas de sucesso medidas.

| Funcionalidade | Viabilidade estimada | Nível possível |
|---|---:|---|
| Pesquisa de concorrentes | 90% | AL5 |
| Textos comerciais | 98% | AL5 |
| Roteiros | 98% | AL5 |
| Imagens | 95% | AL5 |
| Edição de vídeos | 90% | AL5 |
| Landing pages | 98% | AL5 |
| Identidade visual | 85% | AL4 |
| Calendário editorial | 98% | AL5 |
| Publicação | 90% | AL5 |
| Análise de métricas | 95% | AL5 |
| Campanhas pagas | 90% | AL4 |
| Otimização de campanhas | 80% | AL4 |
| Revisão de qualidade | 85% | AL4/AL5 |
| Desenvolvimento de skills | 95% | AL4/AL5 |
| Estratégia comercial completa | 70% | AL3/AL4 |

AL1: conversação; AL2: execução assistida; AL3: construção e execução de projetos; AL4: automação com validação humana; AL5: operação contínua sem interação humana rotineira, com escalonamento de exceções.

Ter dezenas de agentes definidos em arquivos não equivale a ter dezenas de trabalhadores autônomos. A autonomia depende de execução persistente, estado, ferramentas, critérios de aceitação, recuperação e monitoramento. A arquitetura de agentes e skills isoladamente corresponde principalmente a AL3, podendo atingir AL4 mediante aprovação integrada.

## 5. Projetos públicos no GitHub

Inventário coletado na pesquisa anterior. Quantidades e licenças refletem as descrições então consultadas; devem ser reconfirmadas antes da adoção. Os repositórios não foram executados nem auditados integralmente.

| Projeto | Repositório | Componentes aproveitáveis | Nível potencial |
|---|---|---|---|
| Digital Marketing Claude | https://github.com/wearehyperai/digital-marketing-claude | 158 skills, 24–25 agentes, estratégia, CRM, SEO, presença em IA, memória por marca, revisão | AL3/AL4 |
| SaaS Marketing Agents | https://github.com/shalintripathi/saas-marketing-agents | 96 agentes, 17 disciplinas, 19 skills, orquestrador CATALYST, vendas, precificação, lançamentos | AL3/AL4 |
| Opensoul | https://github.com/iamevandrake/opensoul | Hierarquia empresarial, painel, Paperclip, integração de motores | AL4, potencial AL5 |
| Vibe Marketer | https://github.com/OpenAnalystInc/Vibe-Marketer | Multiagentes, banco de dados, base de conhecimento, scripts, MCP, Docker | AL3/AL4 |
| AI Marketing Claude | https://github.com/zubair-trabzada/ai-marketing-claude | 15 skills, auditoria de sites, concorrentes, relatórios PDF, subagentes paralelos | AL3 |
| Kai CMO Harness | https://github.com/cgallic/kai-cmo-harness | Diretor virtual, conhecimento, validação, execução persistente | AL3/AL4 |
| Marketing Agency in a Box | https://github.com/SidekicksStudio/marketing-agency-in-a-box | Mais de 40 skills, SEO, conversão, crescimento e atendimento | AL2/AL3 |
| UnifAPI Agents | https://github.com/unifapi-agent/agents | Monitoramento de marcas, concorrentes, influenciadores e presença em IA; APIs de consulta | AL3, potencial AL5 |
| Marketing Skills | https://github.com/coreyhaines31/marketingskills | Biblioteca de marketing, contexto compartilhado de produto, público e posicionamento | AL2/AL3 |
| Paperclip Agency Agents | https://github.com/paperclipai/companies/tree/main/agency-agents | 167 agentes, 10 divisões, engenharia, vendas, operações e qualidade | AL3/AL4 |

### Seleção e reaproveitamento

- Digital Marketing Claude: processos completos, fluxo estratégico e memória por cliente.
- Marketing Skills: biblioteca de conhecimento especializada.
- Opensoul e Paperclip: estrutura organizacional, gestão de missões e painel.
- SaaS Marketing Agents: departamentos, vendas e estratégia comercial; sinalização de dados ausentes.
- UnifAPI: inteligência de mercado baseada em dados externos, observando custos e credenciais.
- AI Marketing Claude: serviços de diagnóstico automatizado e relatórios.
- Kai CMO Harness: avaliar componentes de validação e persistência; verificar restrições de hospedagem comercial além das partes MIT.
- Vibe Marketer: avaliar integrações e maturidade antes de adotar.
- Marketing Agency in a Box: aproveitar conhecimento; verificar maturidade do painel.

## 6. Arquitetura integrada INEMA

```mermaid
flowchart TD
 A[Painel de clientes e missões] --> B[Orquestrador de departamentos]
 B --> C[Skills e memória por cliente]
 B --> D[EngineBridge]
 D --> E[Claude / Codex / modelos locais / APIs]
 E --> F[Ferramentas e sistemas de produção]
 F --> G[Validação e aprovação Telegram]
 G --> H[Publicação e CRM]
 H --> I[Métricas e resultados]
 I --> B
 J[Vigia, filas, retentativas e auditoria] -. supervisiona .-> B
 J -. supervisiona .-> F
```

Reutilizar a infraestrutura existente: EngineBridge, Vigia, filas, CONTINUAR.md, retentativas limitadas, falhas.md, auditoria diária, melhoria semanal, aprovação pelo Telegram, quarentena de mudanças, produção audiovisual e publicação automatizada.

Separar contexto e credenciais por cliente. Registrar custos, ações externas, evidências, versões de skills e resultados. Impedir publicação duplicada e gastos fora do orçamento. Permitir rebaixamento AL5 para AL4 ou AL3 quando houver desvios.

## 7. O que está disponível e o que falta

| Camada | Situação preliminar |
|---|---|
| Instruções e conhecimento especializado | Alta disponibilidade |
| Departamentos e orquestração | Alta disponibilidade em documentação |
| Integrações externas | Parcial; testar credenciais, permissões e limites |
| Produção audiovisual | Parcial nos projetos; reaproveitar sistemas existentes |
| Execução contínua e recuperação | Validar e integrar infraestrutura própria |
| Gestão de centenas de clientes | Desenvolver ou validar isolamento e escalabilidade |
| Controle de qualidade independente | Implementar critérios verificáveis |
| Resultados comerciais garantidos | Não existe garantia |

## 8. Custos e realidade operacional

Uma landing page simples pode ter custo marginal muito baixo, inclusive inferior a R$ 1 em condições específicas, mas isso não comprova o custo total de uma agência. Contabilizar assinaturas, APIs, geração audiovisual, hospedagem, armazenamento, revisões, manutenção, publicidade e aquisição de clientes. Claude Code executa ferramentas localmente, mas o modelo remoto depende de serviços externos.

## 9. Cronograma estimado

| Etapa | Prazo |
|---|---|
| Estrutura inicial dos agentes | 1–2 dias |
| Skills e processos comerciais | 3–5 dias |
| Integração com produção existente | 2–4 dias |
| Integração comercial e métricas | 3–7 dias |
| Painel centralizado | 2–4 dias |
| Testes e estabilização | 7–15 dias |

Protótipo: 2–5 dias. Operação comercial robusta: 20–40 dias, condicionados ao reaproveitamento da infraestrutura e às integrações. Etapas podem ocorrer em paralelo.

## 10. Plano inicial de implementação

```bash
git clone https://github.com/wearehyperai/digital-marketing-claude.git
git clone https://github.com/coreyhaines31/marketingskills.git
git clone https://github.com/iamevandrake/opensoul.git
```

1. Clonar em ambiente isolado e fixar versões.
2. Auditar licenças, dependências, scripts, segurança e integrações.
3. Inventariar agentes e skills; eliminar duplicidades.
4. Selecionar componentes com valor comprovado e adaptar ao padrão INEMA.
5. Criar um piloto de ponta a ponta com cliente de teste, dados autorizados e publicação simulada.
6. Medir qualidade, custo, duração, falhas e intervenção humana.
7. Promover processos estáveis de AL3 para AL4 e posteriormente AL5, mantendo reversibilidade.

Estimativa preliminar: 70–85% da camada de conhecimento e processos pode ser reaproveitável. Não significa que 70–85% do sistema operacional esteja pronto.

## 11. Modelo de negócio

Vender serviços recorrentes executados pela agência, em vez de apenas vender um pacote de instalação. Usar o mesmo núcleo com regras, fontes, ofertas e skills específicas por segmento.

| Produto | Público |
|---|---|
| INEMA Imob AI | Imobiliárias e corretores |
| INEMA Legal AI | Escritórios de advocacia |
| INEMA Contábil AI | Contadores |
| INEMA Seguros AI | Corretores de seguros |
| INEMA Commerce AI | Pequenos comerciantes |
| INEMA Marketing AI | Agências de publicidade |

Adaptar publicidade, privacidade e aprovação às regras de cada profissão. Fechar o ciclo: pesquisar, produzir, publicar, medir, aprender e melhorar, sem prometer vendas garantidas.

## 12. Avaliação preliminar

Viabilidade técnica do conceito: 95%; facilidade no ambiente existente: 90%; inovação do conceito: 35%; valor para iniciantes: 85%; valor adicional da estrutura genérica para a infraestrutura existente: 40%; potencial de uma versão própria como negócio: 90%. São avaliações subjetivas, não benchmarks ou probabilidades medidas.

A prioridade é aproveitar conhecimento de marketing e processos comerciais, não duplicar a infraestrutura de autonomia já existente. A vantagem competitiva deve ser a execução confiável e contínua, com resultados mensuráveis, custos controlados e validação humana nas decisões de maior risco.
