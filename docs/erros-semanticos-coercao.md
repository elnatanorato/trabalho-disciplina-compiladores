# Tratamento de Erros Semânticos, Sobrecarga, Coerção e Saídas

## 1. Visão geral

Esta documentação descreve a camada de tratamento de erros semânticos, a integração com os reconhecedores dos seis Padrões de Projeto de Ontologias (ODPs), as técnicas de **sobrecarga** e **coerção**, e a geração das saídas unificadas na CLI do compilador TONTO.

Principais responsabilidades entregues:
- catálogo unificado de diagnósticos semânticos (17 códigos) com localização (`arquivo:linha:coluna`) e sugestão de correção;
- reconhecimento integrado dos seis ODPs (`subkind`, `role`, `phase`, `relator`, `mode`, `roleMixin`) e detecção de ciclos de herança via `recognize_patterns()`;
- classificação estruturada em **padrões completos**, **candidatos incompletos / sobrecargas** e **candidatos bloqueados**;
- coerção opcional e auditável de marcadores `disjoint` em cópia de trabalho em memória, seguida de revalidação completa e comparativo antes/depois;
- apresentação limpa em terminal (resumo quantitativo por ODP, elementos participantes, pendências legíveis e supressão de warnings do PLY).

## 2. Arquitetura e fluxo semântico

```text
main(argv)
  → load_project(paths)
      → análise léxica + parser PLY + AST + tabela de símbolos + resolução entre pacotes
  → analyze_semantics(project, coerce=..., recognizer=recognize_patterns)
      → deepcopy(project)  # preserva projeto e arquivos originais
      → avaliação inicial:
          - check_genset_flags(working)            # marcadores disjoint em contextos confirmados
          - check_subkind_role_phase(working)      # padrões subkind, role e phase
          - check_relators(working)                # padrão relator
          - check_modes(working)                   # padrão mode
          - check_role_mixins(working)             # padrão roleMixin
          - check_cycles(working)                  # ciclos de herança
      → se --coerce:
          - aplica coerções permitidas de is_disjoint na cópia em memória
          - registra AppliedCoercion (antes → depois + diagnóstico original)
          - reexecuta todos os reconhecedores sobre a cópia corrigida
  → render_report(project, semantic=analysis)
      → Tabela de Síntese
      → Análise Semântica (cobertura, resumo ODPs, completos, incompletos/sobrecargas, bloqueados, coerções)
      → Relatório Unificado de Erros
```

## 3. Arquivos da camada semântica e de saída

| Arquivo | Papel |
| --- | --- |
| `src/compilador/semantic_errors.py` | `PatternKind`, `ISSUE_CATALOG`, `SemanticIssue`, `PatternFinding`, `SemanticCheck`, `AppliedCoercion`, `SemanticAnalysis`, `check_genset_flags` e `analyze_semantics` |
| `src/compilador/semantic/__init__.py` | `recognize_patterns()`: agrega os reconhecedores dos 6 ODPs e ciclos |
| `src/compilador/semantic/patterns.py` | `check_subkind_role_phase()` e `check_cycles()` (além das funções legadas preservadas) |
| `src/compilador/semantic/relational_patterns.py` | `check_relators()`, `check_modes()` e `check_role_mixins()` com variantes e participantes |
| `src/compilador/reports.py` | `build_summary()`, `_semantic_sections()` e `render_report()` |
| `src/compilador/main.py` | CLI com `--semantic` e `--coerce`, conectando `recognize_patterns` |
| `src/compilador/syntax.py` | Silenciamento de warnings de tokens não utilizados do PLY (`yacc.NullLogger()`) |
| `tests/test_semantic_errors.py` | Testes unitários, de integração dos 6 ODPs, coerção e CLI em subprocesso |
| `exemplos/semantica/` | `gensets_validos.tonto`, `gensets_com_erros.tonto` e `padroes_completos_e_incompletos.tonto` |

## 4. Contratos de dados

### `SemanticIssue`
Mantém o contrato padrão de 7 campos adotado em todas as fases do compilador:

```python
{
    "stage": "semantic",
    "code": "phase_missing_sibling",
    "file": "modelo.tonto",
    "line": 26,
    "column": 7,
    "message": "'DemonstracaoODPs::Filhote': Phase sem outra phase irmã confirmada.",
    "suggestion": "Modele pelo menos outra phase que especialize a mesma classe kind."
}
```

### Catálogo completo de códigos (`ISSUE_CATALOG`)

| Categoria | Código | Descrição | Coercível? |
| --- | --- | --- | --- |
| Subkind | `subkind_missing_kind` | Subkind sem classe-mãe/ancestral `kind` confirmada | Não |
| Role | `role_missing_kind` | Role sem classe-mãe/ancestral `kind` confirmada | Não |
| Phase | `phase_missing_kind` | Phase sem classe-mãe/ancestral `kind` confirmada | Não |
| Phase | `phase_missing_sibling` | Phase sem outra `phase` irmã sob a mesma mãe | Não |
| Relator | `relator_missing_mediations` | Relator sem pelo menos duas `@mediation` | Não |
| Relator | `relator_missing_material` | Relator sem `@material` entre participantes mediados | Não |
| Mode | `mode_missing_characterization` | Mode sem relação `@characterization` | Não |
| Mode | `mode_missing_external_dependence` | Mode sem relação `@externalDependence` | Não |
| RoleMixin | `rolemixin_missing_roles` | RoleMixin sem ao menos dois `role`s associados | Não |
| RoleMixin | `rolemixin_same_kind` | RoleMixin sem `role`s originados de `kind`s distintos | Não |
| Genset | `genset_missing_disjoint` | Genset de `phase` ou `subkind` sem `disjoint` | **Sim** (`False → True`) |
| Genset | `rolemixin_genset_missing_disjoint` | Genset de `roleMixin` sem `disjoint` | **Sim** (`False → True`) |
| Genset | `role_genset_disjoint` | Genset de `role` com `disjoint` (critério do PDF) | **Sim** (`True → False`) |
| Genset | `genset_mixed_stereotypes` | Específicas de estereótipos diferentes no mesmo genset | Não |
| Genset | `genset_specific_mismatch` | Específica listada no genset não especializa o `general` | Não |
| Genset | `genset_insufficient_specifics` | Genset de `phase` com menos de duas específicas distintas | Não |
| Herança | `inheritance_cycle` | Auto-especialização ou ciclo de herança entre classes | Não |

### `PatternFinding` e `SemanticCheck`
Cada padrão avaliado produz um `PatternFinding`:
- `pattern`: `PatternKind` (`subkind`, `role`, `phase`, `relator`, `mode`, `roleMixin`);
- `subject`: `Symbol` que ancora o padrão (na cópia de trabalho analisada);
- `missing`: tupla de `SemanticIssue` confirmadas;
- `variant`: identificação da sobrecarga/forma avaliada;
- `blocked`: motivo pelo qual o contexto permanece inconclusivo (quando há referência não resolvida ou ambígua);
- `elements`: tupla com os elementos participantes confirmados (ex.: `geral`, `específicas`, `mediações`, `roles`, `kinds`).

O status derivado é:
- **`bloqueado`**: quando `blocked` está preenchido — não gera diagnósticos semânticos em cascata;
- **`incompleto`**: quando não há bloqueio e `missing` não está vazio;
- **`completo`**: quando não há bloqueio e `missing` está vazio.

Em `SemanticCheck.diagnostics`, violações presentes tanto em `issues` quanto em `finding.missing` são automaticamente deduplicadas por `(code, subject.key, details)`.

## 5. Técnica de sobrecarga (identificação de variantes e padrões incompletos)

Na análise semântica da linguagem TONTO, cada padrão admite múltiplas formas estruturais (sobrecargas válidas e parciais):

- **Subkind / Role / Phase:**
  - forma completa por genset (`genset (disjoint complete)`, `genset (disjoint)`, `genset (complete)`, `genset (sem marcadores)`), aceitando tanto o bloco `{ general ... specifics ... }` quanto `where ... specializes ...`, além de hierarquias indiretas cujo ancestral fornece identidade `kind`;
  - forma por especialização direta sem genset (`especialização direta (sem genset)` e `especialização com irmã (sem genset)`);
  - formas incompletas (`genset incompleto (...)`, `genset misto (...)`, `especialização incompleta`) detalhando exatamente a restrição ausente.
- **Relator:**
  - completa (`mediações e material`), aceitando mediações e relações materiais internas ou externas e pares quaisquer quando há 3 ou mais mediações;
  - incompleta (`mediações`) quando faltam mediações mínimas ou a relação `@material` correspondente.
- **Mode:**
  - completa (`characterization e externalDependence`), aceitando relações internas ou externas partindo do `mode`;
  - incompletas (`apenas characterization`, `apenas externalDependence`, `sem relações`).
- **RoleMixin:**
  - aceita associação por `especialização explícita` (herança múltipla), por `genset`, ou combinada (`especialização explícita e genset`), verificando sempre se há pelo menos dois `role`s de `kind`s distintos (diretos ou indiretos).

## 6. Técnica de coerção (política, execução e limites)

Como TONTO é uma linguagem declarativa de modelagem conceitual, a coerção atua como **normalização contextual segura da representação semântica em memória**:

| Código diagnosticado | Condição verificada | Transformação em memória |
| --- | --- | --- |
| `genset_missing_disjoint` | Genset homogêneo de `phase` ou `subkind` com `general` fornecendo identidade `kind` e específicas resolvendo diretamente para `general` | `is_disjoint: False → True` |
| `rolemixin_genset_missing_disjoint` | Genset de `general` `roleMixin` com ao menos duas específicas distintas de estereótipo `role` | `is_disjoint: False → True` |
| `role_genset_disjoint` | Genset homogêneo de `role` sob `general` com identidade `kind` (critério específico do PDF da tarefa) | `is_disjoint: True → False` |

Garantias de segurança e auditabilidade:
1. **Imutabilidade dos arquivos e do projeto original:** `analyze_semantics()` executa `deepcopy(project)`, preservando as ligações entre AST, símbolos e referências na cópia sem alterar arquivos em disco.
2. **Autorização explícita:** sem `--coerce`, o analisador apenas diagnostica; com `--coerce`, registra cada ajuste em `AppliedCoercion`, reexecuta todos os reconhecedores sobre a cópia e apresenta o comparativo:
   `Efeito da coerção: padrões completos X → Y; incompletos A → B; erros semânticos M → N.`
3. **Sem invenção de conceitos:** dependências conceituais ausentes (`kind`, `phase` irmã, `@mediation`, `@material`, `@characterization`, `@externalDependence`, `role`s de `kind`s distintos) **não são fabricadas**; permanecem no relatório de erros com sugestão de modelagem.
4. **Bloqueio de coerção com erros anteriores:** havendo erros léxicos, sintáticos ou de resolução no projeto, a coerção local é adiada para evitar mutação sobre uma AST parcial, enquanto os reconhecedores dos 6 ODPs continuam atuando com bloqueio granular apenas nos candidatos afetados.
5. **Idempotência:** reaplicar `analyze_semantics(..., coerce=True)` sobre a cópia já corrigida não produz novas coerções.

## 7. Exemplos de uso e validação

```bash
# 1. Padrões canônicos do repositório da disciplina (6/6 completos, código 0)
poetry run compilador --semantic "Compiladores_UFERSA/Ontology Design Patterns em Tonto"

# 2. Erros de marcadores sem coerção (3 erros, código 1)
poetry run compilador --semantic exemplos/semantica/gensets_com_erros.tonto

# 3. Coerção em memória e revalidação (0 → 3 padrões completos, código 0)
poetry run compilador --semantic --coerce exemplos/semantica/gensets_com_erros.tonto

# 4. Demonstração conjunta dos 6 ODPs (completos, incompletos por sobrecarga e coerções)
poetry run compilador --semantic --coerce exemplos/semantica/padroes_completos_e_incompletos.tonto

# 5. Suíte automatizada completa
poetry run python -m unittest discover -s tests
```
