---
skill: typescript
title: "The TypeScript type system"
---
TypeScript adds static types to JavaScript, and the types are erased when the code is compiled. The type system is structural, so compatibility depends on the shape of a value and not on its declared name. A union type says that a value may be one of several types, and narrowing uses checks such as typeof to find out which one it is. A discriminated union has a shared literal field that lets the compiler check that every case is handled. The unknown type is safer than any because it must be narrowed before use. Generics let a function or component work with many types while keeping the relationship between input and output. Since types do not exist at runtime, data from an API still needs validation.
