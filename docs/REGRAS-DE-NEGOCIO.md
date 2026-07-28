# Regras de Negócio — Leitor Rápido

> **Versão:** 1.0
> **Data:** 2026-07-28
> **Escopo:** `app/` (backend FastAPI) e `web/src/` (frontend React)
> **Método:** extração direta do código-fonte. Cada regra referencia `arquivo:linha`.

Este documento é a especificação funcional derivada da implementação atual. Quando código e
documento divergirem, o código é a fonte da verdade — atualize este arquivo junto com a mudança.

---

## Índice

1. [Domínio](#1-domínio)
2. [Ingestão de documentos](#2-ingestão-de-documentos)
3. [Extração de texto e paginação](#3-extração-de-texto-e-paginação)
4. [Correção de hifenização](#4-correção-de-hifenização-pré-tokenização)
5. [Definição de monossílabo](#5-definição-de-monossílabo-regra-central)
6. [Tokenização](#6-tokenização--as-regras-que-definem-o-produto)
7. [Ritmo de leitura](#7-ritmo-de-leitura-frontend)
8. [Janela de exibição e navegação](#8-janela-de-exibição-e-navegação)
9. [Progresso e retomada](#9-progresso-e-retomada)
10. [Persistência e recuperação](#10-persistência-e-recuperação)
11. [Pastas](#11-pastas-organização)
12. [Exclusão de documento](#12-exclusão-de-documento)
13. [Contratos de API](#13-contratos-de-api)
14. [Constantes de negócio](#14-constantes-de-negócio)
15. [Inconsistências e dívidas conhecidas](#15-inconsistências-e-dívidas-conhecidas)

---

## 1. Domínio

O produto exibe um documento palavra a palavra (RSVP — *Rapid Serial Visual Presentation*),
controlando **quais** unidades de texto aparecem juntas na tela ("tokens") e **por quanto tempo**
cada tela permanece visível.

Três blocos de regra sustentam o produto:

| Bloco | Responsável | Onde |
|---|---|---|
| Ingestão e extração | backend | `app/main.py`, `app/processing.py` |
| Tokenização | backend | `app/textutils.py` |
| Ritmo e janela de leitura | frontend | `web/src/App.tsx`, `web/src/lib/textUtils.ts` |

---

## 2. Ingestão de documentos

| ID | Regra | Fonte |
|---|---|---|
| RN-01 | Formatos aceitos: `application/pdf`, `text/plain`, `text/markdown`, `application/epub+zip`. Qualquer outro → **400 "Formato não suportado"** | `app/main.py:77-79` |
| RN-02 | A validação usa o `content_type` enviado pelo cliente, **não** o conteúdo real do arquivo | `app/main.py:78` |
| RN-03 | Cada documento recebe um `document_id` UUID4; o arquivo é salvo como `uploads/{uuid}{ext}` | `app/main.py:81,97` |
| RN-04 | Extensão: usa o sufixo original se for `.pdf/.txt/.md/.epub`; senão deriva do MIME; senão `.bin` | `app/main.py:85-96` |
| RN-05 | Upload responde **202 Accepted** imediatamente com status `processing`; o processamento roda em background | `app/main.py:72,112-114` |
| RN-06 | O arquivo original é **preservado** após o processamento (necessário para preview e reprocessamento) | `app/processing.py:111` |

**Ciclo de vida do status:** `processing` → `completed`.
Não existe estado `failed` persistido — se a extração falhar, o registro permanece indefinidamente
em `processing` (ver [dívida #8](#15-inconsistências-e-dívidas-conhecidas)).

---

## 3. Extração de texto e paginação

| Formato | Extração | Paginação |
|---|---|---|
| PDF | `pdfplumber`, texto por página, `\r\n`/`\n` → espaço, split por espaço, descarta vazios | Página **real** do PDF, 1-based; `page_count` = nº de páginas |
| TXT | leitura UTF-8 com `errors="ignore"` | **Página virtual de 300 palavras** |
| MD | `markdown` → HTML → `BeautifulSoup.get_text(" ")`; fallback remove `#`, `*`, `_` | **Página virtual de 300 palavras** |
| EPUB | `ebooklib`, itens tipo 9 (DOCUMENT), texto via BeautifulSoup | **Página virtual de 300 palavras** |

| ID | Regra | Fonte |
|---|---|---|
| RN-07 | A paginação virtual usa `words_per_page = 300`, constante repetida em três funções | `app/processing.py:32,50,72` |
| RN-08 | EPUB sem `ebooklib`/`beautifulsoup4` instalados → `ValueError` ("EPUB não suportado") | `app/processing.py:56-61` |
| RN-09 | Cada palavra carrega a página de origem; essa página sincroniza o preview do PDF com a leitura | `app/processing.py:11-24` |

---

## 4. Correção de hifenização (pré-tokenização)

Aplicada **sempre**, antes de qualquer agrupamento. Falha em silêncio se lançar exceção
(`app/processing.py:94-97`).

| ID | Regra | Exemplo | Fonte |
|---|---|---|---|
| RN-10 | **Hífen isolado:** `palavra` + `-` + palavra alfabética → `palavra-palavra` (consome 3 tokens) | `e` `-` `mail` → `e-mail` | `app/textutils.py:104-114` |
| RN-11 | **Quebra de linha:** token terminado em `-` seguido de palavra alfabética → concatena **removendo** o hífen | `desenvolvi-` + `mento` → `desenvolvimento` | `app/textutils.py:116-127` |
| RN-12 | O grupo resultante herda a **página do primeiro termo** | — | `app/textutils.py:111,124` |
| RN-13 | "Palavra alfabética" = apenas letras, incluindo acentuadas — impede unir hífen a números/símbolos | — | `app/textutils.py:82-83` |

---

## 5. Definição de monossílabo (regra central)

`is_monosyllabic` (`app/textutils.py:17-25`):

1. Remove pontuação das **bordas** e converte para minúsculas.
2. String vazia → **não** é monossílabo.
3. Comprimento ≤ 2 → **é** monossílabo (atalho: `de`, `um`, `a`, `13`, `S.`).
4. Caso contrário, conta **grupos de vogais** (`aeiouáéíóúâêôãõàüy`) como aproximação de sílabas;
   ≤ 1 grupo → monossílabo.

| ID | Regra | Fonte |
|---|---|---|
| RN-14 | `y` é tratado como vogal | `app/textutils.py:8` |
| RN-15 | A contagem é heurística por grupos de vogais: ditongos contam como 1 sílaba (correto para "mão", "pai"), hiatos também ("saí"), e números como `1950` produzem 0 grupos → classificados como monossílabo | `app/textutils.py:23-25` |

---

## 6. Tokenização — as regras que definem o produto

Executada em duas etapas encadeadas: `group_words_with_pages` e depois `build_tokens_with_rules`
(`app/processing.py:98-101`).

### RN-16 — Regra 1: monossílabo gruda na palavra seguinte

Um monossílabo é agrupado com a **próxima** palavra formando um único token, **exceto** se:

- não existir próxima palavra;
- o próprio token terminar em **ponto final**;
- a palavra **anterior** terminar em ponto final.

Fonte: `app/textutils.py:66-71`, `app/textutils.py:204-209`.

> **Racional:** monossílabos não merecem uma tela inteira, mas o **início e o fim de frase**
> precisam permanecer isolados para preservar a cadência da leitura.

### RN-17 — Regra 2: monossílabo pontuado encerra o segmento

Se o token for monossílabo **alfabético** e terminar com pontuação (`, . : ; ? ! …`):

1. Todos os tokens acumulados no segmento corrente são emitidos **individualmente**;
2. O token atual é emitido com **peso 1**;
3. O segmento é reiniciado.

Fonte: `app/textutils.py:183-200`.

| ID | Detalhe | Fonte |
|---|---|---|
| RN-18 | A exigência de ser **alfabético** evita disparar a regra em números como `"1950,"` | `app/textutils.py:182-183` |
| RN-19 | A regra foi **ajustada**: a versão original agregava todo o trecho desde a última pontuação em um único token, o que fazia "frases enormes virarem um único token visual". A docstring da função ainda descreve a versão antiga | `app/textutils.py:153-181` |

### RN-20 — Regra 3: pontuação fecha segmento

Qualquer token (normal ou combinado) terminado em `, . : ; ? ! …` fecha o segmento corrente,
emitindo os tokens acumulados. Fonte: `app/textutils.py:216-238`.

### RN-21 — Regra 4: página do segmento

Todos os tokens de um mesmo segmento recebem a página do **primeiro** token do segmento
(`seg_first_page`), não a sua própria. Um segmento que atravessa a virada de página fica
integralmente atribuído à página anterior. Fonte: `app/textutils.py:189-192,218-220`.

### RN-22 — Regra 5: peso do token

`weight` = quantidade de palavras separadas por espaço dentro do token (1 para simples, 2 para
agrupado), **exceto** o token da Regra 2, forçado a **peso 1** mesmo sendo composto.
O peso é o multiplicador base de duração no player. Fonte: `app/textutils.py:149-150,197`.

---

## 7. Ritmo de leitura (frontend)

| ID | Regra | Fonte |
|---|---|---|
| RN-23 | Velocidade padrão: **300 PPM**; faixa da UI: 60–1200, passo 10 | `web/src/App.tsx:21,309-312` |
| RN-24 | `msPerWord = max(60000 / max(1, wpm), 50)` → **piso rígido de 50 ms** por palavra, o que impõe teto real de 1200 PPM mesmo se um valor maior for digitado | `web/src/App.tsx:41` |
| RN-25 | Duração da tela = Σ dos tokens da janela de `msPerWord × max(1, peso) × multPontuação × multComplexidade` | `web/src/App.tsx:95-100` |

### RN-26 — Multiplicador de pontuação

Pausa proporcional à força do sinal de pontuação (`web/src/lib/textUtils.ts:40-47`):

| Final do token | Multiplicador |
|---|---|
| `...` (reticências) | 2.5× |
| `.` `!` `?` | 2.0× |
| `;` `:` | 1.75× |
| `,` | 1.5× |
| outro | 1.0× |

### RN-27 — Multiplicador de complexidade

Por comprimento do token, considerando apenas letras e números
(`web/src/lib/textUtils.ts:49-56`):

| Caracteres | Multiplicador |
|---|---|
| ≤ 3 | 0.9× |
| ≤ 6 | 1.0× |
| ≤ 10 | 1.2× |
| > 10 | 1.5× |

> **Consequência:** a PPM configurada é **nominal**, não efetiva. Com os dois multiplicadores
> aplicados, a velocidade real fica sistematicamente abaixo do valor escolhido pelo usuário.

---

## 8. Janela de exibição e navegação

| ID | Regra | Fonte |
|---|---|---|
| RN-28 | "Palavras por tela" (`groupSize`) aceita **1, 2 ou 3** tokens | `web/src/App.tsx:326-328` |
| RN-29 | **Regra do ponto final:** a janela é truncada no primeiro token terminado em `.` — esse token é incluído e a janela termina ali, independente do `groupSize`. Reticências (`...`) **não** disparam o truncamento | `web/src/App.tsx:44-61` |
| RN-30 | **Avançar:** avança exatamente o tamanho da janela atual; ao ultrapassar o fim, **pausa e permanece no último índice** (não retorna ao início) | `web/src/App.tsx:75-85` |
| RN-31 | **Voltar:** retrocede até `groupSize` tokens, parando antes de atravessar um token com ponto final | `web/src/App.tsx:64-72` |
| RN-32 | **Reiniciar:** volta ao índice 0 e pausa | `web/src/App.tsx:366` |
| RN-33 | **Preview:** exibe o texto da próxima janela, calculada com as mesmas regras; ligado por padrão, com toggle | `web/src/App.tsx:28,292-303` |

---

## 9. Progresso e retomada

| ID | Regra | Fonte |
|---|---|---|
| RN-34 | O progresso tem **dois** campos: `last_read_page` e `last_token_index` | `app/storage.py:38-39` |
| RN-35 | **Salvamento automático:** a cada mudança de índice, com **debounce de 300 ms**, faz `POST /documents/{id}/progress` | `web/src/App.tsx:208-218` |
| RN-36 | A sincronização é **suprimida** durante a inicialização de um documento, para não sobrescrever o progresso salvo com o índice 0 | `web/src/App.tsx:33,156,177` |
| RN-37 | **Prioridade de retomada:** (1) `last_token_index`, se > 0 e < total de tokens; (2) `startPage` > 1 → primeiro token com página ≥ `startPage`; (3) início do documento | `web/src/App.tsx:168-175` |
| RN-38 | Alterar "Página inicial" manualmente marca o estado como *dirty*, **zera** o `last_token_index` e persiste imediatamente a nova posição — a escolha explícita do usuário vence o progresso salvo | `web/src/App.tsx:191-205,349` |
| RN-39 | **Validação:** `page < 1` ou `page > page_count` (quando `page_count` > 0) → **400 "Página inválida"**; documento inexistente → **404** | `app/main.py:237-247` |
| RN-40 | `token_index` **não** é validado contra o total de tokens | `app/main.py:238-244` |

---

## 10. Persistência e recuperação

Três camadas de armazenamento coexistem:

| Camada | Conteúdo | Volatilidade |
|---|---|---|
| `db` (dict em memória) | `words`, `tokens`, `token_pages`, `token_weights`, `page_count`, `file_path` | perdido no restart |
| SQLite `data/leitor.db` | metadados, status, `page_count`, progresso, `folder_id` | persistente |
| JSON `data/tokens/{id}.json` | `tokens`, `pages`, `weights`, `page_count` | persistente (cache) |

| ID | Regra | Fonte |
|---|---|---|
| RN-41 | **Cadeia de recuperação** em `/words` e `/tokens`: memória → cache JSON → reprocessamento do arquivo em disco → `404` se não há metadado/arquivo, `422` se o reprocessamento falhar | `app/main.py:139-213` |
| RN-42 | Documento com status ≠ `completed` em `/words` ou `/tokens` → **422 "Documento ainda não processado"** | `app/main.py:169-170,205-206` |
| RN-43 | Reupload do mesmo `document_id` (`INSERT OR REPLACE`) **preserva** `status`, `page_count` e `last_read_page` existentes via `COALESCE` | `app/storage.py:79` |
| RN-44 | Falhas ao persistir metadados ou cache **não** quebram o processamento — são engolidas em `try/except` | `app/processing.py:112-126` |
| RN-45 | Migração leve de schema no startup: adiciona `mime_type`, `last_token_index`, `folder_id` se ausentes | `app/storage.py:52-65` |
| RN-46 | A listagem de documentos é ordenada por `uploaded_at` **decrescente** (mais recente primeiro) | `app/storage.py:108-110` |

---

## 11. Pastas (organização)

| ID | Regra | Fonte |
|---|---|---|
| RN-47 | Criar e renomear exigem `name` não vazio → senão **400 "Nome obrigatório"**. Criação retorna **201** | `app/main.py:276-295` |
| RN-48 | **Excluir uma pasta não exclui os documentos.** Todos os documentos com aquele `folder_id` passam a `NULL` (raiz) antes do `DELETE` da pasta | `app/storage.py:158-165`, teste em `app/tests/test_folders.py:42-60` |
| RN-49 | Mover documento = setar `folder_id`; `null` devolve o documento à raiz | `app/storage.py:168-174` |
| RN-50 | Não há validação de existência de pasta nem de documento no `move` — a operação sempre retorna `{"ok": true}` | `app/main.py:304-308` |
| RN-51 | Não há restrição de nome duplicado nem hierarquia de pastas (estrutura plana) | `app/storage.py:44-51` |

---

## 12. Exclusão de documento

| ID | Regra | Fonte |
|---|---|---|
| RN-52 | Documento inexistente → **404** | `app/main.py:252-254` |
| RN-53 | Ordem da exclusão: remove da memória → remove o arquivo do disco (*best-effort*, erros ignorados) → remove o registro do SQLite | `app/main.py:256-269` |
| RN-54 | A exclusão exige **confirmação explícita** do usuário na UI (`window.confirm`); se o documento excluído for o ativo, o player é pausado e todo o estado de leitura é limpo | `web/src/components/Sidebar.tsx:36-37`, `web/src/App.tsx:240-254` |

---

## 13. Contratos de API

| Método | Rota | Sucesso | Erros |
|---|---|---|---|
| POST | `/documents` | 202 `{document_id, status}` | 400 formato |
| GET | `/documents` | 200 lista | — |
| GET | `/documents/{id}/status` | 200 `{status, word_count}` | 404 |
| GET | `/documents/{id}/words` | 200 `{words[]}` | 404, 422 |
| GET | `/documents/{id}/tokens` | 200 `{tokens[], pages[], page_count, weights[]}` | 404, 422 |
| GET | `/documents/{id}/file` | 200 binário + `Accept-Ranges: bytes` | 404 |
| POST | `/documents/{id}/progress` | 200 `{ok, last_read_page, last_token_index}` | 400, 404 |
| DELETE | `/documents/{id}` | 200 `{ok}` | 404 |
| POST | `/folders` | 201 `{id, name}` | 400 |
| GET | `/folders` | 200 lista | — |
| PATCH | `/folders/{id}` | 200 `{ok}` | 400 |
| DELETE | `/folders/{id}` | 200 `{ok}` | — |
| PATCH | `/documents/{id}/move` | 200 `{ok}` | — |
| GET | `/health` | 200 `{status:"ok"}` | — |

| ID | Regra | Fonte |
|---|---|---|
| RN-55 | **Acesso em rede local:** o CORS libera `localhost`/`127.0.0.1` (portas 5173 e 3000) e, por regex, **qualquer porta** nas faixas privadas `10.x`, `192.168.x` e `172.16–31.x`. O produto foi desenhado para ser acessado de outros dispositivos da mesma rede | `app/main.py:46-59` |
| RN-56 | O frontend resolve a API como `VITE_API_BASE` ou, por padrão, `http://<hostname-atual>:8000` — coerente com RN-55 | `web/src/App.tsx:13-14` |
| RN-57 | O polling de status ocorre a cada **1 s** até `completed`; então busca `/words` e em seguida `/tokens` | `web/src/App.tsx:126-149` |

---

## 14. Constantes de negócio

| Constante | Valor | Local |
|---|---|---|
| Palavras por página virtual | 300 | `app/processing.py:32,50,72` |
| PPM padrão | 300 | `web/src/App.tsx:21` |
| Faixa de PPM (UI) | 60–1200, passo 10 | `web/src/App.tsx:309-312` |
| Piso de ms por palavra | 50 ms | `web/src/App.tsx:41` |
| Tokens por tela | 1 / 2 / 3 | `web/src/App.tsx:326-328` |
| Debounce de progresso | 300 ms | `web/src/App.tsx:214` |
| Intervalo de polling de status | 1000 ms | `web/src/App.tsx:144` |
| Pontuação de fim de segmento | `, . : ; ? ! …` | `app/textutils.py:137` |
| Vogais (contagem silábica) | `aeiouáéíóúâêôãõàüy` | `app/textutils.py:8`, `web/src/lib/textUtils.ts:1` |

---

## 15. Inconsistências e dívidas conhecidas

Pontos em que o comportamento real diverge da documentação ou em que a regra produz efeito
colateral aparentemente não intencional. Registrados como fatos observados, sem correção aplicada.

1. **`word_count` sempre 0 após restart** — `/status` de um documento não carregado em memória
   retorna `word_count: 0` mesmo com status `completed`. O próprio comentário do código admite a
   limitação. (`app/main.py:130-131`)
2. **`/words` retorna lista vazia quando restaurado do cache** — o cache JSON guarda apenas
   tokens; a recuperação preenche `"words": []`, zerando o contador de palavras da UI.
   (`app/main.py:144-151`)
3. **Cache órfão** — `DELETE /documents/{id}` não remove `data/tokens/{id}.json`. Um documento
   recriado com o mesmo id herdaria tokens antigos. (`app/main.py:250-270`)
4. **Regra 1 aplicada duas vezes** — `group_words_with_pages` e depois `build_tokens_with_rules`
   reaplicam o agrupamento de monossílabos. Na prática é quase idempotente (tokens combinados
   deixam de ser monossilábicos), mas a duplicação é acidental.
   (`app/processing.py:98-101`)
5. **Duplicação de regra no frontend** — `web/src/lib/textUtils.ts` reimplementa `isMonosyllabic`
   e `groupMonosyllablesWithNext` **sem** as exceções de ponto final. O código está morto (não é
   importado pelo `App`), mas é fonte real de divergência se for reativado.
   (`web/src/lib/textUtils.ts:8-34`)
6. **Docstring desatualizada** em `build_tokens_with_rules`: descreve a regra antiga de "agrega
   todo o trecho em um único token", já revogada pelo próprio corpo da função.
   (`app/textutils.py:153-161`)
7. **README diverge do código** — cita `data/db.sqlite3` (real: `data/leitor.db`), tokens salvos
   como `*_tokens.json` em `uploads/` (real: `data/tokens/{id}.json`) e "lista de documentos
   atualiza periodicamente"; o `Sidebar` carrega **apenas uma vez** no mount, sem refresh
   periódico nem após upload. (`README.md`, `web/src/components/Sidebar.tsx:50-52`)
8. **Sem estado de falha** — extração que lança exceção deixa o documento preso em `processing`
   indefinidamente, sem feedback ao usuário. (`app/processing.py:78-92`)
9. **Sem multiusuário** — não há autenticação, autorização nem noção de dono. Todo documento e
   pasta é global para quem alcança a API, o que é relevante dado o CORS aberto para a rede local
   (RN-55).
10. **Sem limite de tamanho de upload** — o arquivo é lido inteiro em memória (`await file.read()`)
    antes de ser gravado em disco. (`app/main.py:99-101`)
11. **Preview indisponível para não-PDF** — TXT/MD/EPUB exibem apenas um placeholder; a leitura
    sequencial funciona, mas não há visualização do documento.
    (`web/src/components/PDFOrTextViewer.tsx:14-18`)
12. **Cobertura de testes** — existe apenas `app/tests/test_folders.py` (5 testes, somente pastas).
    As regras de tokenização (seções 4 a 6), que são o núcleo do produto, não têm nenhum teste.
