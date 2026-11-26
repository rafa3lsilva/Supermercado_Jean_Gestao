-- ============================================================================
-- SCRIPT DE CRIAÇÃO E ATUALIZAÇÃO DAS TABELAS E RLS NO SUPABASE
-- Projeto: supermercado_jean (Retrocompatível e não destrutivo)
-- ============================================================================

-- 1. Tabela de Catálogo de Matérias-Primas, Fatores e Custo Padrão
CREATE TABLE IF NOT EXISTS public.produtos (
    id SERIAL PRIMARY KEY,
    codigo INTEGER NOT NULL,
    descricao TEXT NOT NULL UNIQUE,
    unidade TEXT NOT NULL,
    fator_conversao DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    custo_padrao DOUBLE PRECISION NOT NULL DEFAULT 0.0
);

ALTER TABLE public.produtos
    ADD COLUMN IF NOT EXISTS custo_padrao DOUBLE PRECISION NOT NULL DEFAULT 0.0;

-- 2. Tabela da Lista da Nota Fiscal
CREATE TABLE IF NOT EXISTS public.nota_fiscal (
    id SERIAL PRIMARY KEY,
    codigo INTEGER,
    descricao TEXT NOT NULL,
    quantidade DOUBLE PRECISION NOT NULL,
    valor_unitario DOUBLE PRECISION NOT NULL,
    valor_total DOUBLE PRECISION NOT NULL,
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. Tabela de Estado Atual do Rendimento & Açougue (Rascunho Compartilhado)
CREATE TABLE IF NOT EXISTS public.rendimento_estado (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    dados_json TEXT NOT NULL,
    versao INTEGER NOT NULL DEFAULT 1,
    atualizado_por TEXT NOT NULL DEFAULT '',
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE public.rendimento_estado
    ADD COLUMN IF NOT EXISTS versao INTEGER NOT NULL DEFAULT 1;

ALTER TABLE public.rendimento_estado
    ADD COLUMN IF NOT EXISTS atualizado_por TEXT NOT NULL DEFAULT '';

-- 4. Tabela de Histórico de Fechamentos de Desossa
CREATE TABLE IF NOT EXISTS public.rendimento_historico (
    id SERIAL PRIMARY KEY,
    titulo_fechamento TEXT NOT NULL,
    notas_fiscais TEXT,
    resumo_json TEXT NOT NULL,
    dados_json TEXT NOT NULL,
    operador TEXT NOT NULL DEFAULT '',
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE public.rendimento_historico
    ADD COLUMN IF NOT EXISTS operador TEXT NOT NULL DEFAULT '';

-- 5. Tabela de Histórico de Lotes de Notas de Perda
CREATE TABLE IF NOT EXISTS public.notas_perda_historico (
    id SERIAL PRIMARY KEY,
    titulo TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT 'Planilha',
    operador TEXT NOT NULL DEFAULT '',
    qtd_arquivos INTEGER NOT NULL DEFAULT 1,
    qtd_itens INTEGER NOT NULL DEFAULT 0,
    valor_total DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    valor_alvo DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    tolerancia_pct DOUBLE PRECISION NOT NULL DEFAULT 20.0,
    resumo_json TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 6. Índices para Consultas e Analytics
CREATE INDEX IF NOT EXISTS idx_rendimento_historico_data
    ON public.rendimento_historico (data_registro DESC);

CREATE INDEX IF NOT EXISTS idx_notas_perda_historico_data
    ON public.notas_perda_historico (data_registro DESC);

CREATE INDEX IF NOT EXISTS idx_produtos_codigo
    ON public.produtos (codigo);

-- 7. Habilitar Row Level Security (RLS) e Políticas de Segurança
ALTER TABLE public.produtos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nota_fiscal ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rendimento_estado ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rendimento_historico ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notas_perda_historico ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Acesso Total Service Role Produtos" ON public.produtos;
CREATE POLICY "Acesso Total Service Role Produtos" ON public.produtos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Acesso Total Service Role Nota Fiscal" ON public.nota_fiscal;
CREATE POLICY "Acesso Total Service Role Nota Fiscal" ON public.nota_fiscal
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Acesso Total Service Role Rendimento Estado" ON public.rendimento_estado;
CREATE POLICY "Acesso Total Service Role Rendimento Estado" ON public.rendimento_estado
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Acesso Total Service Role Rendimento Historico" ON public.rendimento_historico;
CREATE POLICY "Acesso Total Service Role Rendimento Historico" ON public.rendimento_historico
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Acesso Total Service Role Notas Perda Historico" ON public.notas_perda_historico;
CREATE POLICY "Acesso Total Service Role Notas Perda Historico" ON public.notas_perda_historico
    FOR ALL TO service_role USING (true) WITH CHECK (true);
