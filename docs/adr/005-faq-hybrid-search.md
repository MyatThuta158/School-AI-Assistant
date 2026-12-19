# ADR 005 — FAQ retrieval is a hybrid text + vector search fused with RRF

- **Status:** Accepted
- **Date:** 2026-12-16
- **Work item:** 007
- **Builds on:** [ADR 003](003-embeddings-per-catalog-row.md) (per-row `VECTOR(384)` columns)
  and [ADR 004](004-embedding-in-the-row-write.md) (the vector is written with the row)

## Context

The assistant's first milestone needs FAQ retrieval from a student's free-text question. Two
kinds of evidence are available:

1. **The question's exact words.** `FAQ.faq_question` existed but had no index. SQL Server
   full-text search is not installed on this instance (`IsFullTextInstalled = 0`), so the
   only indexable text facility is ordinary index seeks on a bounded `nvarchar` column.
2. **The meaning.** Every FAQ row already stores its own `embedding VECTOR(384)` (ADR 003).
   ADR 003 left that column with no reader and noted that a similarity search over it must
   scan the table.

ADR 003's consequence — "no index on the vector column" — also means text scoring and vector
scoring do not share a scale: cosine similarity and `LIKE` match quality are not comparable
numbers, so a weighted sum would need tuning nobody can justify yet.

## Decision

**1. Make the question indexable and index it.** `faq_question` becomes
`CharField(max_length=500)` and gains `ix_faq_question` (migration `0007`). SQL Server rejects
any key index on `nvarchar(max)` (`Msg 1919`, verified on this instance), and a Django
`TextField` is exactly that, so this bound is what makes the requested index creatable at
all. 500 characters fits comfortably inside the 1700-byte nonclustered key limit and the
requirement's own field list (question columns, not answers).

**2. Two rankings, RRF fusion, one public function.** `catalog.selectors.faq_search.search_faqs`
runs a question search (prefix first — the form the index can seek — then substring, so a
question that only contains the term is still found) and a cosine `VECTOR_DISTANCE` search
over embedded rows. The two ordered ID lists are merged with Reciprocal Rank Fusion,
`score(d) = Σ 1 / (k + rank)`, `k = 60`. RRF only uses rank, so it never compares a cosine
score with a text score.

> **Later change (work item 009):** the text predicates no longer use `LIKE`, because this
> instance answers `LIKE` unreliably for some prefixes. They now use `CHARINDEX` in
> `catalog/selectors/text_predicates.py`; the prefix form still seeks the index. See
> [ADR 007](007-unified-chatbot-tools.md).

**3. Parallel execution.** The searches are independent and run in a two-worker
`ThreadPoolExecutor`. Each worker uses its own Django connection and closes it afterwards.
Inside an atomic block (e.g. Django `TestCase` fixtures) a new thread could not see the
uncommitted rows, so the function falls back to sequential execution there; production search
is outside a transaction and runs concurrently.

**4. Failure is degradation, not an exception.** A provider or database failure in either
search is logged and becomes an empty ranking; the other search's results are still returned.
An empty question returns `[]` before any work.

**5. No HTTP endpoint in this item.** The milestone asked for a function. A route would add
serializer, pagination and permission decisions that belong to the answer-generation item.

## Alternatives considered

- **Weighted score fusion (e.g. 0.7·cosine + 0.3·text).** Needs a defensible text score and
  per-catalog tuning; RRF is rank-only and is the standard default for heterogeneous
  retrievers. Rejected for this milestone.
- **`?search=` only.** A `LIKE` scan with no semantic recall; it misses questions phrased
  differently and cannot rank.
- **Full-text index (`CONTAINS`, `FREETEXTTABLE`).** Not available on this instance, and it
  would add a schema object the project cannot test or deploy consistently. Rejected.
- **Indexing `faq_answer` too.** The requirement names the question column; answers are
  already represented in the vector (ADR 003), so the text side searches questions only.
- **A computed column (`LEFT(question, n)` or `HASHBYTES`) to index without bounding the
  column.** SQL Server only allows an index on a computed column when the expression is
  deterministic and precise; `LEFT` over a `max` column is not seen as precise, and
  `HASHBYTES` exceeds the 1700-byte key limit in `VARCHAR`. Bounding the column is the honest
  fix.
- **A mongrel/BM25 re-ranker.** Out of scope; the catalog is small and exact scan is exact.

## Consequences

- **A too-long question is rejected at the API boundary** (DRF returns `400`) instead of
  silently truncated. Existing data: the development database's longest question is 27
  characters; a longer row would make migration `0007` fail loudly, which is preferable to
  truncating text that is also embedded.
- **`LIKE 'term%'` seeks the index; `LIKE '%term%'` scans it.** Verified with
  `SET SHOWPLAN_TEXT ON` on this instance (500-character `nvarchar` column): the prefix form
  produces `Index Seek (… ix_faq_question, SEEK: q >= N'term' AND q < N'terO')`, the substring
  form produces `Index Scan` over the same index. The two-pass text search therefore seeks
  for prefix matches and only scans for mid-question matches, which is the best a `LIKE`-based
  search without full-text can do.
- **Vector search is an exact scan** over embedded FAQs (ADR 003). Correct at catalog scale;
  an ANN/vector index is a later, separate decision.
- **Rows with a `NULL` embedding are text-searchable only.** That is the same heal path as
  ADR 003: `manage.py refresh_embeddings` fills them.
- **A cosine top-k always returns the nearest embedded row**, even for an unrelated
  question. Retrieval deliberately does not apply a relevance cut-off; the answer-generation
  step decides whether a retrieved FAQ is good enough to answer with.
- **Search runs on worker threads.** Under a server model with a process-wide connection
  pool this is fine (each worker opens and closes its own connection); it adds one connection
  per concurrent search.
