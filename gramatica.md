# Documento para ajudar a desenvolver a gramatica

## Observação
  - `empty` representa uma produção vazia.
  - As produções abaixo refletem as correções de integração; regras de recuperação
    com `error` estão detalhadas em `docs/erros-relatorios-integracao.md`.
  - `RELATION_L_BRACKET` é uma classificação contextual de `[` feita somente
    pelo adaptador do parser quando a cardinalidade é seguida por operador.
  - O parser promove `ID_INSTANCE` iniciado por maiúscula para `NUMBERED_CLASS`
    quando o token termina no fim do identificador. Esse token é aceito em
    nomes de classe e itens de enum.
    Nomes de pacote, declarações de enum, datatype e genset seguem a regra anterior.

## Primeiro token
```
start : list_instructions

list_instructions : list_instructions instruction
                  | instruction

instruction : decl_class
            | decl_type
            | decl_enum
            | package
            | import
            | decl_genset
            | relation_out
```

## Estereótipos de classes
```
decl_class : decl_class1 class_name decl_class2

class_name : ID_CLASS
           | NUMBERED_CLASS

decl_class1 : EVENT
            | SITUATION
            | PROCESS
            | CATEGORY
            | MIXIN
            | PHASE_MIXIN
            | ROLE_MIXIN
            | HISTORICAL_ROLE_MIXIN
            | KIND
            | COLLECTIVE
            | QUANTITY
            | QUALITY
            | MODE
            | INTRINSIC_MODE
            | EXTRINSIC_MODE
            | SUBKIND
            | PHASE
            | ROLE
            | HISTORICAL_ROLE
            | RELATOR

decl_class2 : SPECIALIZES list_id_class decl_class3
            | decl_class3
            

decl_class3 : L_BRACE list_attributes R_BRACE
            | L_BRACE R_BRACE
            | L_BRACE list_relations R_BRACE
            | L_BRACE list_attributes list_relations R_BRACE
            | empty
```

## Atributos
```
list_attributes : list_attributes attribute
                | attribute

attribute : attribute1 attribute2 attribute3

attribute1 : ID_RELATION COLON type

attribute2 : cardinality 
           | empty

attribute3 : L_BRACE list_metas R_BRACE
           | empty

cardinality : L_BRACKET cardinality1 R_BRACKET

cardinality1 : cardinality2
             | NUMBER DOT_DOT cardinality2

cardinality2 : NUMBER
             | STAR

list_metas : list_metas COMMA meta
           | meta

meta : ORDERED_META
      | CONST_META
      | DERIVED_META
      | SUBSETS_META
      | REDEFINES_META
```

## Relações
```
list_relations : list_relations relation_in
               | relation_in

relation_in : relation1 relation_cardinality relation2 cardinality class_name

relation_out : relation1 RELATION class_name relation_cardinality relation2 cardinality class_name

relation_cardinality : RELATION_L_BRACKET cardinality1 R_BRACKET

relation1 : AT_RELATION
          | empty

relation2 : relation3 ID_RELATION relation3
          | relation3

relation3 : L_AGGREGATION
          | R_AGGREGATION
          | MINUS_MINUS
```

## Tipos
```
type : NUMBER_TYPE
     | STRING_TYPE
     | BOOLEAN_TYPE
     | DATE_TYPE
     | TIME_TYPE
     | DATETIME_TYPE
     | class_name
     | ID_TYPE

decl_type : DATATYPE type_name decl_type1

type_name : ID_CLASS
          | ID_TYPE

decl_type1 : SPECIALIZES type decl_type2
           | decl_type2

decl_type2 : L_BRACE list_attributes R_BRACE
           | L_BRACE R_BRACE
           | empty

decl_enum : ENUM ID_CLASS L_BRACE list_enum_itens R_BRACE

list_enum_itens : list_enum_itens COMMA enum_item
                | enum_item

enum_item : ID_INSTANCE
          | NUMBERED_CLASS
```

## Package e import
```
package : PACKAGE ID_CLASS

import : IMPORT ID_CLASS
```


## Conjuntos
```
decl_genset : decl_genset1 decl_genset2 GENSET ID_CLASS decl_genset3

decl_genset1 : DISJOINT
             | empty

decl_genset2 : COMPLETE
             | empty

decl_genset3 : WHERE list_id_class SPECIALIZES class_name
             | L_BRACE GENERAL class_name SPECIFICS list_id_class R_BRACE

list_id_class : list_id_class COMMA class_name
              | class_name
```
