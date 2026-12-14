from pathlib import Path

import pandas as pd

from pipeline.utils import save_json


def save_outputs(output_dir, manifest_rows, page_rows, entity_rows, corpus_stats_obj):
    output_dir = Path(output_dir)

    pd.DataFrame(manifest_rows).to_csv(output_dir / 'pages_manifest.csv', index=False)
    pd.DataFrame(page_rows).to_csv(output_dir / 'page_analysis.csv', index=False)
    entities = pd.DataFrame(entity_rows) if entity_rows else pd.DataFrame(
        columns=["page_id", "source_pdf", "type", "text", "start", "end"]
    )
    entities.to_csv(output_dir / "entities.csv", index=False)
    save_json(corpus_stats_obj, output_dir / 'corpus_stats.json')

    report = []
    report.append('# Report')
    report.append('')
    report.append(f'- Pages: {len(page_rows)}')
    ocr_pages = sum(1 for row in page_rows if row.get("ocr_available"))
    report.append(f"- OCR pages: {ocr_pages}/{len(page_rows)}")
    report.append(f'- Entities: {len(entity_rows)}')
    report.append(f"- Documents in corpus stats: {corpus_stats_obj.get('num_documents', 0)}")
    report.append('')
    report.append('## Top tokens')
    report.append('')

    for tok, n in corpus_stats_obj.get('top_50_tokens', [])[:20]:
        report.append(f'- {tok}: {n}')

    with open(output_dir / 'report.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(report))
