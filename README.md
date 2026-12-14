# Archaeo Doc Pipeline

Конвейер для полевых отчётов из [архива ИА РАН](https://archaeolog.ru/pub/elektronnye-polevye-otchety).
Он переводит PDF в изображения страниц, определяет тип макета, распознаёт русский текст
и выделяет упоминания людей, мест, дат и археологических терминов.

Исследовательская задача проекта — выяснить, когда ИИ-агенту достаточно текста OCR,
когда стоит свериться со сканом, а когда нужно запросить помощь человека.
[План исследования](docs/research.md) и [первый пример задачи](experiments/delegation/cases/case_001.json)
отделены от готовых инструментов обработки.

## Быстрый старт без сканов

Из корня репозитория запустите две команды. Достаточно Python 3.10+ и стандартной библиотеки.

```sh
python -m unittest research_reporting.test_report -v
python -m research_reporting.report --out research_report
```

Откройте `research_report/effects.svg` и `research_report/tradeoff.svg` в браузере.
Первый график показывает изменение доли словарных слов, второй сопоставляет эту долю
со временем обработки. Для повторного запуска укажите новую или пустую папку.
[Описание отчёта и исходных таблиц](research_reporting/README.md).

## Какие данные есть

| Набор | Объём | Что можно проверить |
|---|---:|---|
| [Пилот](dar-site/data/report_stats.csv) | 12 отчётов, 404 страницы | [Сайт](dar-site/index.html) и сводки первого конвейера |
| [Первичная оценка OCR](docs/ocr_quality.md) | 44 отчёта, 2 031 страница | Словарную долю и распределение страниц по качеству |
| [Эксперимент OCR](experiments/ocr_tuning/summary.md) | 50 страниц, 9 конфигураций | [450 измерений](experiments/ocr_tuning/pages.csv) и [21 парное сравнение](experiments/ocr_tuning/significance.csv) |
| [Полный прогон v2](docs/corpus.md) | 372 отчёта, 22 187 страниц | [Каталог](reports_catalog.csv) и описание результатов. Полные постраничные выгрузки хранятся отдельно |
| [Выборка для ручной проверки](ground_truth/sample.csv) | 30 страниц | Состав выборки и параметры сканов. Эталонная расшифровка ещё не завершена |

Объёмы выборок пересекаются. Складывать их нельзя. Числа полного прогона взяты из
[описания проекта от 14 октября 2026 года](https://github.com/EgoricB/archaeo-doc-pipeline/blob/b3768a712208a038db639ee93de0aae14d24e73f/README.md).
Словарная доля служит косвенным показателем. Даты, границы имён и другие извлечённые сведения требуют проверки по источнику.

## Обработка своего PDF в Windows

Установите [Poppler](https://github.com/oschwald/poppler-windows/releases) и
[Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) с русской моделью.
Подготовьте окружение в PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements_minimal.txt
python -m unittest discover -v
```

Проверьте пути в [config.py](config.py). При необходимости задайте их в текущей сессии.

```powershell
$env:POPPLER_PATH = "C:\tools\poppler\Library\bin"
$env:TESSERACT_EXE = "C:\Program Files\Tesseract-OCR\tesseract.exe"
```

Для модели [tessdata_best](https://github.com/tesseract-ocr/tessdata_best/blob/main/rus.traineddata)
положите `rus.traineddata` в `tools/tessdata_best/` или задайте каталог через `TESSDATA_DIR`.
Если файла нет, Tesseract использует установленную модель.

Положите один PDF в `input_reports/`. Для первого запуска достаточно одного процесса.

```powershell
python run_pipeline.py --input input_reports --output results --workers 1
python analyze_results.py --results results
python evaluate_ocr_quality.py --results results
```

В `results/` начните с `batch_summary.csv` и `batch_errors.csv`.
Каждый документ получает свою папку с `report.md`, `page_analysis.csv`, `entities.csv`,
изображениями и текстами. Скрипт анализа записывает таблицы `results_*.csv` в текущий каталог.
Оценка OCR создаёт `results/ocr_quality.md` и две таблицы рядом с ним.

- `success` означает, что OCR завершился на всех страницах. Даже пустой текст может быть технически успешным результатом.
- `partial` означает сбой OCR на части страниц. `failed` означает сбой всего документа. В обоих случаях итоговый код выхода равен 1.
- `--skip-existing` повторно использует отчёты с меткой `skipped`, если сохранились сводки и тексты всех страниц. При смене PDF, параметров или модели выбирайте новую папку вывода. Проверки хешей этих входов нет.
- Если имена файлов после нормализации совпадают, переименуйте один PDF до запуска.

## Документация

- [Состав конвейера, пилотные скрипты и датасет планов](docs/pipeline.md)
- [Происхождение корпуса, результаты v2 и ограничения извлечения](docs/corpus.md)
- [Как подготовить пример задачи для проверки по источнику](experiments/delegation/cases/case_001_notes.md)

Архивные PDF и сканы хранятся отдельно. В репозитории есть каталог, ссылки, агрегаты
и короткий фрагмент OCR для пилотной задачи. При работе с материалами учитывайте условия архива ИА РАН.
