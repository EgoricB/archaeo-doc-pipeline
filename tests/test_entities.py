import csv
import tempfile
import unittest
from pathlib import Path

from linguistics import export_entities, extract_entities, tokenize


def values(text, kind):
    return [e["text"] for e in extract_entities(text) if e["type"] == kind]


class EntityTests(unittest.TestCase):
    def test_initials_and_line_breaks(self):
        for name in ("Н.П.Милонова", "Н. П. Милонов", "Н.П.\nМилонова", "Второв Н.П."):
            with self.subTest(name=name):
                self.assertEqual(values(f"В отчёте упомянут {name}, автор.", "PERSON"), [name])

    def test_full_names_and_titles(self):
        names = ["Иванов Иван Иванович", "Анна Петровна Соколова"]
        text = "Государственный Исторический Музей. Польное Ялтуново Лесно. " + ", ".join(names)
        self.assertEqual(values(text, "PERSON"), names)

    def test_location_ends_before_running_text(self):
        text = "На берегу р.Цны и её притоков, близ д. Лесное Ялтуново. Ряз.обл.Педаг."
        self.assertEqual(values(text, "LOCATION"), ["р.Цны", "д. Лесное Ялтуново"])

    def test_first_term_hit_and_offsets(self):
        text = "Прямая линия. Яма, затем ещё одна яма. Культурный\nслой."
        self.assertNotIn("яма", values("Прямая линия.", "ARCHAEO_TERM"))
        self.assertEqual(values(text, "ARCHAEO_TERM").count("яма"), 1)
        hits = {e["text"]: text[e["start"] : e["end"]] for e in extract_entities(text)}
        self.assertEqual(hits["яма"], "Яма")
        self.assertEqual(hits["культурный слой"], "Культурный\nслой")

    def test_periods_and_tokenization(self):
        self.assertEqual(values("Энеолит", "PERIOD_TERM"), ["энеолит"])
        self.assertEqual(values("Поздненеолитический", "PERIOD_TERM"), ["неолит"])
        self.assertEqual(tokenize("Ёлка и отчёт"), ["ёлка", "отчёт"])

    def test_every_mention_points_to_the_original_text(self):
        text = "В 1944 году Н.П.Милонов посетил р.Цны. В 1944 году."
        hits = extract_entities(text)
        self.assertEqual(len(hits), 4)
        self.assertEqual(len({e["start"] for e in hits}), 4)
        for e in hits:
            self.assertEqual(text[e["start"] : e["end"]], e["text"])


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.doc = self.root / "Отчёт 2"
        self.texts = self.doc / "ocr_text"
        self.texts.mkdir(parents=True)
        self.output = self.root / "review.csv"
        (self.doc / "page_analysis.csv").write_text(
            "page_id,ocr_available\n1,True\n2,False\n", encoding="utf-8"
        )

    def test_only_available_pages_and_no_overwrite(self):
        text = "На берегу р.Цны. В 1944 году найден культурный\nслой."
        (self.texts / "page_0001.txt").write_text(text, encoding="utf-8")
        (self.texts / "page_0002.txt").write_text("1945", encoding="utf-8")
        self.assertEqual(export_entities(self.root, self.output), (1, 1, 4))
        with self.output.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual((row["document"], row["page_id"]), ("Отчёт 2", "1"))
            self.assertEqual(text[int(row["start"]) : int(row["end"])], row["match"])
        with self.assertRaises(FileExistsError):
            export_entities(self.root, self.output)

    def test_missing_page_does_not_publish_partial_table(self):
        with self.assertRaises(FileNotFoundError):
            export_entities(self.root, self.output)
        self.assertFalse(self.output.exists())
