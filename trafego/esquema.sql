-- Um banco SQLite por cliente: dados/<cliente>/trafego.db (WAL).
-- Dinheiro sempre em CENTAVOS inteiros. Nunca REAL para dinheiro.
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
  chave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);

-- Última fotografia conhecida de cada entidade (campanha ou anúncio) por plataforma.
CREATE TABLE IF NOT EXISTS entidades (
  plataforma TEXT NOT NULL CHECK (plataforma IN ('meta','google')),
  entidade_id TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('campanha','anuncio')),
  conta_id TEXT NOT NULL,
  nome TEXT NOT NULL,
  pai_id TEXT,
  status TEXT NOT NULL,                  -- ATIVO | PAUSADO | REJEITADO | OUTRO
  status_plataforma TEXT NOT NULL,
  orcamento_centavos INTEGER,            -- só campanha
  orcamento_ref TEXT,                    -- Google: resourceName do orçamento
  criado_em TEXT,
  snapshot_id INTEGER NOT NULL,
  congelada INTEGER NOT NULL DEFAULT 0,  -- deriva detectada: ninguém escreve até um humano liberar
  origem TEXT NOT NULL CHECK (origem IN ('simulado','real')),
  PRIMARY KEY (plataforma, entidade_id)
);

CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  plataforma TEXT NOT NULL,
  coletado_em TEXT NOT NULL,
  valido INTEGER NOT NULL,
  motivo TEXT,
  ultimo_dia_dados TEXT,
  origem TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metricas_dia (
  plataforma TEXT NOT NULL,
  entidade_id TEXT NOT NULL,
  dia TEXT NOT NULL,
  gasto_centavos INTEGER NOT NULL,
  impressoes INTEGER NOT NULL,
  cliques INTEGER NOT NULL,
  conversoes REAL NOT NULL,             -- contagem (pode ser fracionária no Google), nunca dinheiro
  frequencia REAL,
  snapshot_id INTEGER NOT NULL,
  lido_em TEXT NOT NULL,
  origem TEXT NOT NULL,
  PRIMARY KEY (plataforma, entidade_id, dia)
);

-- Toda ação com efeito externo.
CREATE TABLE IF NOT EXISTS operacoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chave TEXT NOT NULL UNIQUE,            -- idempotência
  cliente_id TEXT NOT NULL,
  plataforma TEXT NOT NULL,
  entidade_id TEXT NOT NULL,
  verbo TEXT NOT NULL CHECK (verbo IN ('pausar','ativar','reduzir','aumentar')),
  alvo_status TEXT,                      -- pausar/ativar
  alvo_centavos INTEGER,                 -- reduzir/aumentar: valor ABSOLUTO
  antes_status TEXT,
  antes_centavos INTEGER,
  estado TEXT NOT NULL CHECK (estado IN
    ('proposta','validada','aprovada','reservada','enviada','confirmada','falhou','incerta','rejeitada','expirada')),
  origem TEXT NOT NULL,                  -- juiz | ia | humano | kill_switch
  justificativa TEXT NOT NULL,
  snapshot_id INTEGER,
  criada_em TEXT NOT NULL,
  atualizada_em TEXT NOT NULL,
  tentativas INTEGER NOT NULL DEFAULT 0,
  motivo TEXT,
  aprovacao_id INTEGER,
  modo_dados TEXT NOT NULL CHECK (modo_dados IN ('simulado','real'))
);
CREATE INDEX IF NOT EXISTS ix_op_estado ON operacoes(estado);
CREATE INDEX IF NOT EXISTS ix_op_entidade ON operacoes(plataforma, entidade_id);

CREATE TABLE IF NOT EXISTS aprovacoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  op_id INTEGER NOT NULL REFERENCES operacoes(id),
  hash_op TEXT NOT NULL,
  criada_em TEXT NOT NULL,
  valida_ate TEXT NOT NULL,
  decidida_em TEXT,
  decisao TEXT,                           -- aprovada | rejeitada
  usuario TEXT,
  canal TEXT
);

CREATE TABLE IF NOT EXISTS shadow (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  op_id INTEGER NOT NULL REFERENCES operacoes(id),
  registrada_em TEXT NOT NULL,
  metricas_antes TEXT NOT NULL,          -- JSON
  avaliada_em TEXT,
  desfecho TEXT                          -- JSON
);

CREATE TABLE IF NOT EXISTS travas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ativa INTEGER NOT NULL,
  motivo TEXT NOT NULL,
  por TEXT NOT NULL,
  em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS limites_aprovados (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hash TEXT NOT NULL,
  por TEXT NOT NULL,
  em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alertas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  em TEXT NOT NULL,
  nivel TEXT NOT NULL,                   -- info | aviso | critico
  texto TEXT NOT NULL,
  lido INTEGER NOT NULL DEFAULT 0
);

-- Só acréscimo; cada linha guarda o hash da anterior (cadeia).
CREATE TABLE IF NOT EXISTS auditoria (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  em TEXT NOT NULL,
  tipo TEXT NOT NULL,
  dados TEXT NOT NULL,
  hash_ant TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS auditoria_sem_update BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria é só acréscimo'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_sem_delete BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria é só acréscimo'); END;

-- contrato v1.2: criação de campanha (pacote de peças). Tabela própria: a pista dos 4 verbos fica intocada.
CREATE TABLE IF NOT EXISTS criacoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chave TEXT NOT NULL UNIQUE,            -- sha(cliente|slug|hash da especificação)
  cliente_id TEXT NOT NULL,
  plataforma TEXT NOT NULL CHECK (plataforma IN ('meta','google')),
  slug TEXT NOT NULL,
  ref TEXT NOT NULL,                     -- vai no nome das peças: [ij:<ref>]
  spec_hash TEXT NOT NULL,
  spec_json TEXT NOT NULL,
  orcamento_centavos INTEGER NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN
    ('aguardando','aprovada','criando','parcial','criada','falhou','rejeitada','expirada')),
  origem TEXT NOT NULL,                  -- humano | ia
  criada_em TEXT NOT NULL,
  atualizada_em TEXT NOT NULL,
  valida_ate TEXT NOT NULL,
  decidida_em TEXT,
  decidida_por TEXT,
  canal TEXT,
  iniciada_em TEXT,
  campanha_id TEXT,
  motivo TEXT,
  modo_dados TEXT NOT NULL CHECK (modo_dados IN ('simulado','real'))
);

CREATE TABLE IF NOT EXISTS criacao_passos (
  criacao_id INTEGER NOT NULL REFERENCES criacoes(id),
  passo TEXT NOT NULL,
  recurso TEXT NOT NULL,
  plataforma_id TEXT NOT NULL,
  feito_em TEXT NOT NULL,
  PRIMARY KEY (criacao_id, passo)
);

-- contrato v1.3 (F4): conversões e receita. Tabelas próprias: nenhuma tabela antiga muda.
CREATE TABLE IF NOT EXISTS pedidos (            -- a verdade: pedidos da loja do cliente
  id TEXT PRIMARY KEY,
  criado_em TEXT NOT NULL,
  dia TEXT NOT NULL,
  valor_centavos INTEGER NOT NULL,
  status TEXT NOT NULL,                         -- pago | cancelado | devolvido
  utm_source TEXT,
  utm_campaign TEXT,
  clique_id TEXT,
  consentimento INTEGER NOT NULL DEFAULT 0,
  email_sha256 TEXT,
  atualizado_em TEXT NOT NULL,
  enviado_meta_em TEXT,                         -- Conversions API (event_id = id do pedido)
  enviado_google_em TEXT,                       -- conversão offline (orderId = id do pedido)
  origem TEXT NOT NULL CHECK (origem IN ('simulado','real'))
);
CREATE INDEX IF NOT EXISTS ix_pedidos_dia ON pedidos(dia);

CREATE TABLE IF NOT EXISTS receita_dia (        -- o que a plataforma diz (atribuída), por campanha e dia
  plataforma TEXT NOT NULL,
  campanha_id TEXT NOT NULL,
  dia TEXT NOT NULL,
  conversoes REAL NOT NULL,
  valor_centavos INTEGER NOT NULL,
  lido_em TEXT NOT NULL,
  PRIMARY KEY (plataforma, campanha_id, dia)
);

CREATE TABLE IF NOT EXISTS paginas (            -- monitor da página de destino
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conferida_em TEXT NOT NULL,
  ok INTEGER NOT NULL,
  status INTEGER,
  tempo_ms INTEGER,
  motivo TEXT
);

-- contrato v1.4 (F2): Google Pesquisa — termos, palavras, regiões e ajustes. Tabelas próprias: nenhuma antiga muda.
CREATE TABLE IF NOT EXISTS pesquisa_dia (       -- o gasto da campanha repartido por termo, palavra ou região
  visao TEXT NOT NULL CHECK (visao IN ('termo','palavra','regiao')),
  campanha_id TEXT NOT NULL,
  item TEXT NOT NULL,                           -- texto do termo | resourceName da palavra | geoTargetConstants/<id>
  dia TEXT NOT NULL,
  gasto_centavos INTEGER NOT NULL,
  impressoes INTEGER NOT NULL,
  cliques INTEGER NOT NULL,
  conversoes REAL NOT NULL,
  PRIMARY KEY (visao, campanha_id, item, dia)
);

CREATE TABLE IF NOT EXISTS palavras (           -- retrato atual das palavras e negativas (trocado a cada leitura)
  ref TEXT PRIMARY KEY,
  campanha_id TEXT NOT NULL,
  grupo TEXT,                                   -- vazio = negativa da campanha
  texto TEXT NOT NULL,
  tipo TEXT NOT NULL,                           -- EXACT | PHRASE | BROAD
  negativa INTEGER NOT NULL,
  status TEXT,
  lance_centavos INTEGER,
  lida_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ajustes (            -- mudança na Pesquisa: sempre espera uma pessoa
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cliente_id TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('negativar','pausar_palavra','adicionar_palavra','mudar_lance')),
  campanha_id TEXT NOT NULL,
  alvo_json TEXT NOT NULL,
  hash TEXT NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN ('aguardando','aprovada','enviada','incerta','confirmada','falhou','rejeitada','expirada')),
  origem TEXT NOT NULL,
  justificativa TEXT NOT NULL,
  criada_em TEXT NOT NULL,
  atualizada_em TEXT NOT NULL,
  valida_ate TEXT NOT NULL,
  decidida_por TEXT,
  canal TEXT,
  enviada_em TEXT,
  plataforma_id TEXT,
  motivo TEXT
);

-- F3: biblioteca de criativos (imagens), com versão, aprovação e ligação com o anúncio que usou
CREATE TABLE IF NOT EXISTS criativos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT NOT NULL,
  versao INTEGER NOT NULL,
  formato TEXT NOT NULL CHECK (formato IN ('quadrado','vertical','paisagem','livre')),
  pedido TEXT NOT NULL,                  -- o que a imagem deve mostrar
  estado TEXT NOT NULL CHECK (estado IN ('falta_gerar','pronto','aprovado','recusado')),
  origem TEXT NOT NULL,                  -- codex | enviado | exemplo
  arquivo TEXT UNIQUE,
  sha256 TEXT,                           -- dos bytes aprovados: trocar o arquivo depois desfaz a aprovação
  motivo TEXT,
  criado_em TEXT NOT NULL,
  decidido_em TEXT,
  decidido_por TEXT,
  UNIQUE (slug, versao)
);

CREATE TABLE IF NOT EXISTS criativo_uso (
  criativo_id INTEGER NOT NULL REFERENCES criativos(id),
  plataforma TEXT NOT NULL,
  anuncio_id TEXT NOT NULL,
  criacao_id INTEGER NOT NULL,
  PRIMARY KEY (plataforma, anuncio_id)
);
