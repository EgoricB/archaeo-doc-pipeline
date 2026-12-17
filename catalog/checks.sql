-- Run against the local DAR release with person identification v3 and geography.
-- All outputs are counts or category labels. No page text or names are selected.

SELECT count(*) AS records, count(DISTINCT received_sha256) AS pdfs,
       sum(pdf_pages) AS pages, sum(duplicate_of IS NOT NULL) AS duplicate_links
FROM reports;

SELECT r.serial, r.duplicate_of, original.pdf_pages AS repeated_pages
FROM reports r JOIN reports original ON r.duplicate_of = original.serial
WHERE r.received_sha256 = original.received_sha256 ORDER BY r.serial;

SELECT n.page_type, count(*) AS pages, sum(length(c.body) > 0) AS with_text,
       sum(n.length_chars <> length(c.body)) AS inconsistent_lengths
FROM ner_pages n JOIN corpus_ocr c USING (page_id)
GROUP BY n.page_type;

SELECT count(*) AS reviewed, sum(changed_fragments > 0) AS changed
FROM review342_pages;

SELECT count(*) AS mentions, sum(review_reason = '') AS retained,
       sum(review_reason <> '') AS for_review,
       count(DISTINCT CASE WHEN review_reason = '' THEN serial END) AS reports_retained
FROM ner_mentions JOIN pages USING (page_id);

SELECT k.kind, k.label, count(*) AS mentions, sum(m.review_reason = '') AS retained,
       count(DISTINCT m.page_id) AS pages, count(DISTINCT p.serial) AS reports
FROM ner_mentions m JOIN ner_labels l USING (label_id)
JOIN ner_kinds k USING (kind) JOIN pages p USING (page_id)
GROUP BY k.kind, k.label ORDER BY k.kind;

SELECT count(*) AS mentions, count(person_id) AS linked,
       count(*) - count(person_id) AS unresolved, count(DISTINCT person_id) AS profiles
FROM person_links;

SELECT kind, count(*) AS pairs, sum(evidence_count) AS evidence
FROM relation_pairs GROUP BY kind ORDER BY kind;

SELECT count(*) AS evidence, count(DISTINCT serial) AS reports
FROM relations_context WHERE basis IN ('Состав и роли', 'Именное свидетельство');

SELECT scope, count(*) AS objects FROM geo_objects GROUP BY scope;

SELECT position, count(*) AS sites FROM geo_objects
WHERE scope = 'Указатель дел' AND category = 'Памятник'
GROUP BY position;
