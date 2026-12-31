"""Chaque texte affiché existe dans chaque langue, et rien ne dépend de la langue de l'ordinateur."""
import ast
import json
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from src import i18n, organizer, webapi

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "main.py", ROOT / "shadowscan_app.py",
           *(p for p in (ROOT / "src").glob("*.py") if not p.name.startswith("lang_"))]
OTHERS = [code for code, (_, module) in i18n.LANGUAGES.items() if module]
JS_STRING = r"""('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""


def python_texts() -> set[str]:
    """Textes de tr("…"), mark("…") et _error("…")."""
    found = set()
    for path in SOURCES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and node.args and \
                    getattr(node.func, "id", getattr(node.func, "attr", "")) in ("tr", "mark", "_error"):
                text = node.args[0]
                for part in (text.body, text.orelse) if isinstance(text, ast.IfExp) else (text,):
                    if isinstance(part, ast.Constant):
                        found.add(part.value)
    return found


def page_script() -> str:
    return (ROOT / "src" / "webui" / "registre.js").read_text(encoding="utf-8")


def script_texts() -> set[str]:
    code, found = page_script(), set()
    for call in re.finditer(r"\bT\((?:[^'\"()]*\?)?" + JS_STRING + r"(?:\s*:\s*" + JS_STRING + ")?", code):
        found |= {ast.literal_eval(s) for s in call.groups() if s}
    for call in re.finditer(r"\bpl\((?:[^'\"]*?),\s*" + JS_STRING + r"(?:,\s*" + JS_STRING + ")?", code):
        one, many = (ast.literal_eval(s) if s else None for s in call.groups())
        found |= {one, many or one + "s"}
    units = re.search(r"UNITS=(\[[^\]]+\])", code).group(1)
    return found | set(ast.literal_eval(units))


class PageTexts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.skip = set(), False

    def handle_starttag(self, tag, attrs):
        self.skip = tag in ("style", "script", "title")
        self.found |= {v for k, v in attrs if k in ("title", "aria-label", "placeholder") and v}

    def handle_endtag(self, tag):
        self.skip = False

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self.skip:
            self.found.add(text)


def html_texts() -> set[str]:
    parser = PageTexts()
    parser.feed((ROOT / "src" / "webui" / "registre.html").read_text(encoding="utf-8"))
    return parser.found - {"SHADOWSCAN", "SHADOW", "SCAN"}


class CatalogTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("fr")

    def test_nothing_is_missing_and_nothing_is_left_over(self):
        used = python_texts() | script_texts() | html_texts()
        self.assertGreater(len(used), 300)  # l'extraction elle-même marche
        for code in OTHERS:
            texts = i18n.catalog(code)
            self.assertEqual(sorted(used - set(texts)), [], f"à traduire dans lang_{code}.py")
            self.assertEqual(sorted(set(texts) - used), [], f"ne sert plus dans lang_{code}.py")

    def test_placeholders_survive_translation(self):
        def names(text):
            return sorted(re.findall(r"\{(\w+)\}", text))

        for code in OTHERS:
            for source, said in i18n.catalog(code).items():
                self.assertEqual(names(source), names(said), source)
                self.assertTrue(said.strip(), source)
                self.assertNotRegex(said, r"[«»]| [:?!](?! )(?!$)|\w [:?!]", said)  # ponctuation française

    def test_bare_french_text_in_the_script(self):
        """Un texte accentué hors de T(…) et pl(…) resterait en français partout."""
        code = re.sub(r"(?m)(^|[^:'\"])//.*$", r"\1", page_script())
        for text in sorted(script_texts() | {"modèle", "règle"}, key=len, reverse=True):  # deux valeurs internes
            code = code.replace(f"'{text}'", "").replace(f'"{text}"', "")
        self.assertEqual(re.findall(".{0,30}[éèàêâîôûùçÉÈÀ].{0,30}", code), [])

    def test_every_language_has_what_the_rules_and_the_model_need(self):
        for code in OTHERS:
            i18n.set_language(code)
            topics = i18n.local("TOPICS", None)
            self.assertEqual(list(topics), list(organizer.TOPICS))
            self.assertLessEqual(set(i18n.local("SURE_WORDS", {})), set(topics))
            self.assertLessEqual(set(i18n.local("EXAMPLES", {}).values()), {*topics, organizer.UNSURE})
            self.assertIn(i18n.tr(organizer.UNSURE), i18n.local("SYSTEM_PROMPT", "").format(unsure=i18n.tr("Autre")))


class LanguageTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, "fr")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "dossier"
        self.root.mkdir()

    def folders(self, *names):
        for name in names:
            (self.root / name).write_bytes(b"x")
        moves, _ = organizer.build_plan(self.root, organizer.list_files(self.root), use_ai=False)
        return {m["name"]: m["folder"] for m in moves}

    def test_folder_names_follow_the_language(self):
        names = ("film.mp4", "invoice_may.pdf", "resume_smith.docx", "truc.xyz", "setup.exe")
        self.assertEqual(self.folders(*names)["film.mp4"], "Vidéos")
        i18n.set_language("en")
        self.assertEqual(self.folders(*names), {
            "film.mp4": "Videos", "invoice_may.pdf": "Invoices", "resume_smith.docx": "Job applications",
            "truc.xyz": "Misc", "setup.exe": "Programs"})

    def test_a_folder_made_in_the_other_language_is_reused(self):
        i18n.set_language("en")
        for name in ("Factures", "Vidéos", "Candidatures", "Divers"):
            (self.root / name).mkdir()
        self.assertEqual(self.folders("invoice.pdf", "a.mp4", "resume.pdf", "b.xyz"), {
            "invoice.pdf": "Factures", "a.mp4": "Vidéos", "resume.pdf": "Candidatures", "b.xyz": "Divers"})

    def test_words_that_mean_something_else_in_the_other_language(self):
        def topics(*names):
            return [organizer.sure_topic(name) for name in names]

        # « résumé » n'est pas un CV en français, « notice » n'est pas un mode d'emploi en anglais.
        self.assertEqual(topics("resume_chapitre2.pdf", "notice_four.pdf", "lecture_ete.pdf"),
                         ["Cours", "Livres", None])
        i18n.set_language("en")
        self.assertEqual(topics("resume_smith.pdf", "eviction_notice.pdf", "lecture_05.pdf", "bank_statement.pdf",
                                "cover letter.docx", "facture_edf.pdf", "TP3_routage.pdf"),
                         ["Candidatures", None, "Cours", "Finances", "Candidatures", "Factures", "Cours"])
        self.assertEqual(topics("Lab3_OSPF_routing.pdf", "lab results.pdf", "collab2.docx"), ["Cours", "Santé", None])
        # Fichiers français sur un ordinateur en anglais : devant un mot français, c'est bien un résumé.
        self.assertEqual(topics("John_Smith_Resume_2024.pdf", "resume.docx", "resume_du_livre.pdf",
                                "Résumé de la réunion.docx", "resume_revolution_francaise.pdf"),
                         ["Candidatures", "Candidatures", None, "Travail", None])

    def test_reasons_follow_the_language_not_the_system(self):
        denied = PermissionError(13, "Zugriff verweigert")
        self.assertEqual(i18n.tr(i18n.describe(denied)), "accès refusé")
        i18n.set_language("en")
        self.assertEqual(i18n.tr(i18n.describe(denied)), "access denied")
        self.assertEqual(i18n.tr(i18n.describe(OSError("message à nous"))), "message à nous")

    def test_system_language(self):
        def on_linux(value):
            with mock.patch.object(i18n.sys, "platform", "linux"), \
                    mock.patch.dict(i18n.os.environ, {"LC_ALL": "", "LC_MESSAGES": "", "LANG": value}):
                return i18n.set_language("auto")

        self.assertEqual([on_linux(v) for v in ("fr_CA.UTF-8", "en_US.UTF-8", "de_DE.UTF-8", "C", "")],
                         ["fr", "en", "en", "en", "en"])
        self.assertEqual(i18n.set_language("fr"), "fr")
        self.assertEqual(i18n.set_language("klingon"), i18n.system_language())

    def test_windows_words_stay_on_windows(self):
        words = " ".join(i18n.catalog("en").values())
        windows = sys.platform.startswith("win")
        self.assertEqual(("Recycle Bin" in words, "Move to Trash" in words), (windows, not windows))
        self.assertEqual("Ranger dans vos dossiers Windows" in webapi.load_page().split("<script")[0], windows)

    def test_the_page_opens_in_the_right_language(self):
        i18n.set_language("en")
        page = webapi.load_page()
        self.assertIn('<html lang="en"', page)
        self.assertNotIn("/*CATALOGS*/", page)
        found = json.loads(re.search(r"CATALOGS=(\{.*?\});\n", page).group(1))
        self.assertEqual(found, {code: i18n.catalog(code) for code in i18n.LANGUAGES})
        self.assertNotIn("<", re.search(r"CATALOGS=(\{.*?\});\n", page).group(1))


if __name__ == "__main__":
    unittest.main()
