# Файлы проекта

Все пути указаны относительно корня репозитория. [Установка и команды запуска](../README.md).

## Основной конвейер

| Файл | Назначение |
|---|---|
| `run_pipeline.py` | Запуск конвейера по папке с PDF |
| `config.py` | Настройки OCR, пути к внешним программам, словари терминов |
| `preprocess_pages.py` | Предобработка изображения страницы |
| `layout.py` | Типизация страницы |
| `run_ocr.py` | Обёртка над Tesseract |
| `linguistics.py` | Извлечение сущностей, статистика корпуса |
| `reporting.py` | Сохранение результатов |
| `utils.py` | Вспомогательные функции |
| `analyze_results.py` | Сводка по всем документам и классификация документов |

## Оценка качества и эксперименты

| Файл | Назначение |
|---|---|
| `evaluate_ocr_quality.py` | Оценка качества OCR без эталона |
| `docs/ocr_quality.md` | Отчёт о качестве OCR исходной версии |
| `experiments/ocr_tuning/` | Эксперимент с настройками OCR: скрипт, таблицы по страницам и сводка |

## Воспроизводимая отчётность

[research_reporting](../research_reporting/README.md) использует сохранённые результаты эксперимента.
Скрипт запуска эксперимента перезаписывает таблицы в своей папке, в том числе в режиме
`--analyze-only`. Для новых измерений используйте отдельную копию проекта.

## Данные

| Файл | Назначение |
|---|---|
| `report_urls.txt` | Ссылки на PDF-отчёты в архиве ИА РАН |
| `reports_catalog.csv` | Каталог архива: шифр, автор, название, год, экспедиция, число страниц (из [index.xml](https://archaeolog.ru/media/reports/index.xml)) |
| `download_from_list.py` | Скачивание отчётов в `input_reports/`; `--update-list` дописывает новые отчёты из каталога |

## Пилотная версия и датасет планов

Первая версия конвейера, отработанная на 12 отчётах (404 страницы): отдельные скрипты для каждого шага.

`pdf_to_pages.py` → `preprocess_pages.py` → `analyze_pages.py` → `run_ocr.py` → `aggregate_ocr.py` → `analyze_corpus.py` → `extract_entities.py` → `summarize_entities.py` → `show_visualizations.py`

На её основе `build_plans_dataset.py` и `enrich_plans_dataset.py` собирают датасет страниц с планами, схемами и разрезами для будущей CV/ML-классификации. `dar-site/` — статическая страница со сводной статистикой по пилотному корпусу.

Сводка по 12 документам сохранена в [pilot_stats.json](../dar-site/data/pilot_stats.json).
В [corpus_stats.json](../dar-site/data/corpus_stats.json) осталась отдельная сводка токенов
с другим составом данных. При повторном запуске пилотный скрипт создаёт локальный
файл corpus_stats.json в корне.

## Рабочие материалы

- [Анализ раннего корпуса из 44 отчётов](drafts/pilot-analysis.md)
- [Черновик структуры исследования](drafts/report-outline.md)
- [Архив аудита модуля отчётности](history/reporting-audit.md), [его исходные тесты](history/TEST_RESULTS.txt) и [параметры запуска](history/RUN_RESULTS.txt)
