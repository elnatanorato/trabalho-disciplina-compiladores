# Analisador Léxico, Sintático e Semântico para TONTO

Projeto da disciplina de **Compiladores** (UFERSA) para a linguagem **TONTO** (*Textual Ontology Language*).
O compilador realiza análise léxica, análise sintática com construção de AST e recuperação de erros, resolução de símbolos e importações entre pacotes, e **análise semântica de Padrões de Projeto de Ontologias (ODPs)** com suporte a **sobrecarga** e **coerção auditável em memória**.

## Requisitos e Instalação

- Python 3.14 ou superior
- [Poetry](https://python-poetry.org/)

```bash
poetry install
```

## Execução (CLI)

### 1. Análise léxica, sintática e de símbolos

```bash
# Um arquivo
poetry run compilador exemplo.tonto

# Vários arquivos (incluindo pacotes importados)
poetry run compilador exemplos/integracao/Pessoas.tonto exemplos/integracao/Bens.tonto

# Todos os arquivos .tonto diretamente em uma pasta (sem busca recursiva)
poetry run compilador exemplos/integracao

# Demonstração de erros sintáticos e recuperação (retorna código 1)
poetry run compilador exemplos/erros_sintaticos.tonto
```

### 2. Análise semântica dos 6 ODPs (`--semantic`) e Coerção (`--coerce`)

```bash
# Análise semântica completa dos 6 ODPs e detecção de ciclos
poetry run compilador --semantic exemplos/semantica/gensets_validos.tonto

# Diagnóstico de erros semânticos e padrões incompletos por sobrecarga (retorna código 1)
poetry run compilador --semantic exemplos/semantica/gensets_com_erros.tonto

# Coerção em memória dos marcadores disjoint + revalidação (não altera os arquivos)
poetry run compilador --semantic --coerce exemplos/semantica/gensets_com_erros.tonto

# Demonstração integrada com os 6 padrões (completos, incompletos e coerções)
poetry run compilador --semantic --coerce exemplos/semantica/padroes_completos_e_incompletos.tonto


Alternativa equivalente: `poetry run python -m compilador.main ...`.

> **Importações:** são resolvidas pelos nomes de pacote declarados nos arquivos de entrada, não pelo nome do arquivo em disco. Todos os pacotes importados devem ser incluídos na entrada.

## Padrões de Projeto (ODPs) e Restrições Verificadas

No modo `--semantic`, o analisador reconhece e valida os seis padrões canônicos da linguagem TONTO, além de detectar ciclos de herança:

| Padrão | Regras verificadas | Variantes / Sobrecargas |
| --- | --- | --- |
| **Subkind** | Classe-mãe/ancestral `kind`; `disjoint` obrigatório no genset (`complete` opcional); específicas homogêneas especializando o `general`. | `genset (...)`, `especialização direta (sem genset)`, `genset incompleto`, `especialização incompleta` |
| **Role** | Classe-mãe/ancestral `kind` (não fornecido por `roleMixin`); `disjoint` não se aplica a gensets de `role` segundo o critério da tarefa (`complete` opcional). | `genset (...)`, `especialização direta (sem genset)`, `genset incompleto`, `especialização incompleta` |
| **Phase** | Classe-mãe/ancestral `kind`; pelo menos uma `phase` irmã; `disjoint` obrigatório no genset com ao menos duas específicas distintas. | `genset (...)`, `especialização com irmã (sem genset)`, `genset incompleto`, `especialização incompleta` |
| **Relator** | Pelo menos duas relações `@mediation` e ao menos uma relação `@material` conectando um par de participantes mediados (internas ou externas). | `mediações e material` (completo), `mediações` (incompleto) |
| **Mode** | Presença obrigatória de `@characterization` e `@externalDependence` partindo do `mode` (internas ou externas). | `characterization e externalDependence` (completo), `apenas characterization`, `apenas externalDependence`, `sem relações` |
| **RoleMixin** | Pelo menos dois `role`s associados (via herança múltipla ou via `genset`) que herdem de `kind`s distintos; `disjoint` no genset do `roleMixin`. | `especialização explícita`, `genset`, `especialização explícita e genset` |
| **Ciclos** | Detecção de autoespecialização e ciclos de herança intra e entre pacotes. | Diagnóstico `inheritance_cycle` |

## Tratamento de Erros: Sobrecarga e Coerção

- **Sobrecarga:** cada padrão é avaliado em suas formas sintáticas/estruturais alternativas (ex.: genset com ou sem `complete`, herança direta ou indireta de `kind`, relações internas ou externas, `roleMixin` via herança múltipla ou `genset`). Quando faltam dependências obrigatórias, o candidato é classificado em **`CANDIDATOS INCOMPLETOS / SOBRECARGAS`** com a variante identificada, os elementos já encontrados e as pendências exatas. Quando referências não resolvidas impedem conclusão segura, o candidato fica em **`CANDIDATOS BLOQUEADOS`** (evitando erros em cascata).
- **Coerção (`--coerce`):** atua sobre uma cópia profunda (`deepcopy`) em memória do projeto — preservando os arquivos originais — e normaliza exclusivamente marcadores `disjoint` em gensets de contexto confirmado (`phase`, `subkind` e `roleMixin` recebem `is_disjoint: False → True`; gensets de `role` recebem `is_disjoint: True → False`), revalidando todos os padrões em seguida. O analisador **não inventa** classes, relações ou heranças ausentes.

## Saídas e Códigos de Retorno

O relatório unificado exibe:
1. **Tabela de Síntese:** quantidades e detalhamento por pacote (classes, atributos, relações internas/externas, tipos complexos, enumerações e generalizações).
2. **Análise Semântica** (com `--semantic`): cobertura executada, **Resumo dos Padrões (ODPs)** por tipo, tabelas de **Padrões Completos**, **Candidatos Incompletos / Sobrecargas** e **Candidatos Bloqueados**, seção de **Coerções Aplicadas** (com comparativo antes/depois) e verificações adiadas.
3. **Relatório de Erros:** diagnósticos ordenados por arquivo, linha e coluna, contendo etapa (`Léxico`, `Sintático`, `Símbolos`, `Pacotes/arquivos`, `Resolução`, `Semântico`), código, mensagem e sugestão de correção.

**Códigos de saída:**
- `0`: análise concluída sem erros pendentes (com `--coerce`, refere-se à cópia corrigida em memória).
- `1`: erros encontrados em alguma etapa ou falha de leitura de arquivo.
- `2`: uso incorreto da linha de comando (ex.: `--coerce` sem `--semantic`).

## Testes

```bash
poetry run python -m unittest discover -s tests
# ou
poetry run test
```

## Estrutura do Projeto e Documentação

| Arquivo | Responsabilidade |
| --- | --- |
| `src/compilador/lex.py` | Analisador léxico (tokens, erros léxicos e localização) |
| `src/compilador/syntax.py` | Parser PLY, herança múltipla, construção da AST e recuperação de erros |
| `src/compilador/ast.py` | Nós da árvore sintática abstrata (AST) |
| `src/compilador/symbols.py` | Tabela de símbolos, escopos, especializações e resolução entre pacotes |
| `src/compilador/packages.py` | Seleção/leitura de arquivos `.tonto` e carregamento em duas etapas |
| `src/compilador/semantic/__init__.py` | Reconhecedor unificado dos 6 ODPs e ciclos (`recognize_patterns`) |
| `src/compilador/semantic/patterns.py` | Reconhecimento de `subkind`, `role`, `phase` e detecção de ciclos de herança |
| `src/compilador/semantic/relational_patterns.py` | Reconhecimento de `relator`, `mode` e `roleMixin` |
| `src/compilador/semantic_errors.py` | Catálogo de erros semânticos, contratos (`SemanticCheck`), coerção em memória e revalidação |
| `src/compilador/reports.py` | Síntese, resumo de ODPs, tabelas de padrões/sobrecargas, coerções e relatório unificado |
| `src/compilador/main.py` | Interface de linha de comando (`--semantic`, `--coerce`) |

### Documentação técnica
- [Gramática de referência](gramatica.md)
- [Erros sintáticos, relatórios e integração](docs/erros-relatorios-integracao.md)
- [Tratamento de erros semânticos, sobrecarga, coerção e saídas](docs/erros-semanticos-coercao.md)
