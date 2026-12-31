"""« Mes dossiers » : les fichiers trouvent les dossiers que la personne s'est faits."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import organizer, shelves, webapi
from src.organizer import build_plan, list_files

MINE = [{"in": "Documents", "path": "Licence 2", "words": "cours"},
        {"in": "Documents", "path": "Licence 2/Réseaux", "words": "ospf, vlan, packet tracer"},
        {"in": "Documents", "path": "Licence 2/Bases de données", "words": "sql"},
        {"in": "Documents", "path": "Licence 2/Langage C", "words": ""},
        {"in": "Documents", "path": "Sauvegardes", "words": "backup"}]


class ShelvesCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.docs = base / "Téléchargements", base / "Documents"
        self.known = {"Documents": self.docs, "Images": base / "Images"}
        for folder in (self.root, *self.known.values()):
            folder.mkdir()
        for name in ("is_protected_root", "_in_project"):  # le dossier temporaire est sous AppData
            patch = mock.patch.object(organizer, name, return_value=None)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(shelves, "is_protected_root", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, *names, under=None):
        for name in names:
            path = (under or self.root) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")

    def plan(self, mine=MINE, root=None, recursive=False, **options):
        root = root or self.root
        view = shelves.Shelves(root, shelves.clean(mine), self.known)
        moves, _ = build_plan(root, list_files(root, recursive), use_ai=False, mine=view, **options)
        return {m["name"]: m["folder"] for m in moves}


class MatchTests(ShelvesCase):
    def test_names_abbreviations_and_words(self):
        expected = {
            "TP3_routage_OSPF.pdf": "Licence 2/Réseaux", "CoursReseaux2.pdf": "Licence 2/Réseaux",
            "resume réseau.docx": "Licence 2/Réseaux", "labo-packet-tracer.zip": "Licence 2/Réseaux",
            "TD_BDD_corrigé.pdf": "Licence 2/Bases de données",
            "Base_de_donnees_ch1.pptx": "Licence 2/Bases de données",
            "tp langage c.txt": "Licence 2/Langage C", "TP4.pdf": "Licence 2", "emploi_du_temps_L2.png": "Licence 2",
            "TD_vlan_et_sql.pdf": "Licence 2",  # deux matières à la fois : leur dossier commun
            "backup_telephone.zip": "Sauvegardes"}
        self.put(*expected)
        self.assertEqual(self.plan(), {name: f":Documents/{folder}" for name, folder in expected.items()})

    def test_what_must_not_match(self):
        names = ["licence_adobe (12).pdf", "sqlite_logo.png", "CiscoPacketTracer_setup.exe", "vlanguage.pdf",
                 "L20_plan.pdf", "facture_free.pdf"]
        self.put(*names)
        plan = self.plan([{**m, "words": m["words"].replace("cours", "")} for m in MINE])
        self.assertEqual({n: f for n, f in plan.items() if f.startswith(":")}, {})
        self.assertEqual(plan["facture_free.pdf"], "Factures")

    def test_same_subject_in_two_years(self):
        self.put("L1_reseaux.pdf", "L2 réseaux.pdf", "reseaux.pdf")
        years = [{"in": "Documents", "path": p, "words": ""} for p in
                 ("Licence 1", "Licence 1/Réseaux", "Licence 2", "Licence 2/Réseaux")]
        plan = self.plan(years)
        self.assertEqual(plan["L1_reseaux.pdf"], ":Documents/Licence 1/Réseaux")
        self.assertEqual(plan["L2 réseaux.pdf"], ":Documents/Licence 2/Réseaux")
        self.assertFalse(plan["reseaux.pdf"].startswith(":"))  # rien ne permet de trancher

    def test_misleading_names_are_left_to_the_person(self):
        self.put("cours_ospf.pdf.exe")
        self.assertEqual(self.plan(), {"cours_ospf.pdf.exe": "À vérifier"})

    def test_files_already_in_their_folder_stay(self):
        self.put("Licence 2/Réseaux/TP1/chapitre1.pdf", "Licence 2/Réseaux/sql.pdf", "Licence 2/ospf.pdf",
                 "Licence 2/photo.jpg", "ospf2.pdf", under=self.docs)
        plan = self.plan(root=self.docs, recursive=True)
        self.assertEqual(plan, {"ospf.pdf": "Licence 2/Réseaux", "ospf2.pdf": "Licence 2/Réseaux"})

    def test_scanning_the_folder_itself(self):
        inside = self.docs / "Licence 2"
        self.put("ospf.pdf", "cours_chap1.pdf", "backup.zip", under=inside)
        self.assertEqual(self.plan(root=inside), {"ospf.pdf": "Réseaux", "backup.zip": ":Documents/Sauvegardes"})

    def test_scanning_below_a_folder_does_not_empty_it(self):
        below = self.docs / "Licence 2" / "Réseaux" / "Semestre 3"
        self.put("TP_ospf.pdf", "cours_chap1.pdf", "TD_sql.pdf", under=below)
        self.assertEqual(self.plan(root=below), {"TD_sql.pdf": ":Documents/Licence 2/Bases de données"})


class AiTests(ShelvesCase):
    """Deux questions : le sujet, puis lequel des dossiers de la personne."""

    def ask(self, topics, classes, mine=MINE, root=None, recursive=False):
        """topics, classes : {nom: réponse du modèle} à chacune des deux questions."""
        self.asked, self.prompts, self.steps = [], [], []

        def fake_http(url, payload, *_args, **_kwargs):
            if url.endswith("/api/show"):
                return {}
            keys = payload["format"]["required"]
            enum = payload["format"]["properties"][keys[0]]["enum"]
            second = "Je ne sais pas" in enum
            answers = classes if second else topics
            self.asked.append((second, sorted(k.partition(" ")[2] for k in keys)))
            self.prompts.append(payload["messages"][0]["content"])
            reply = {k: answers.get(k.partition(" ")[2], enum[-1]) for k in keys}
            self.assertLessEqual(set(reply.values()), set(enum))
            return {"message": {"content": json.dumps(reply)}}

        root = root or self.root
        view = shelves.Shelves(root, shelves.clean(mine), self.known)
        with mock.patch.object(organizer, "_http_json", fake_http):
            moves, warnings = build_plan(root, list_files(root, recursive), model="m", mine=view,
                                         progress=lambda done, total: self.steps.append((done, total)))
        self.assertEqual(warnings, [])
        return {m["name"]: m["folder"].removeprefix(":Documents/") for m in moves}

    def test_topic_first_then_which_class(self):
        self.put("TP_routage.pdf", "facture_free.pdf", "TP_kant.pdf", "polycopie.pdf", "tuyauterie.pdf")
        plan = self.ask({"polycopie.pdf": "Cours", "tuyauterie.pdf": "Travail"},
                        {"TP_routage.pdf": "Réseaux", "polycopie.pdf": "Langage C"})
        self.assertEqual(plan, {
            "TP_routage.pdf": "Licence 2/Réseaux", "polycopie.pdf": "Licence 2/Langage C",
            "TP_kant.pdf": "Licence 2",  # l'IA ne sait pas : le dossier commun
            "facture_free.pdf": "Factures", "tuyauterie.pdf": "Travail"})
        self.assertIn((False, ["polycopie.pdf", "tuyauterie.pdf"]), self.asked)  # un sujet sûr n'est pas redemandé
        self.assertIn((True, ["TP_kant.pdf", "TP_routage.pdf", "polycopie.pdf"]), self.asked)
        self.assertIn("- Réseaux : ospf, vlan, packet tracer\n", self.prompts[-1])
        self.assertIn("- Langage C\n", self.prompts[-1])
        self.assertIn("- Sauvegardes : backup\n", self.prompts[0])
        self.assertNotIn("Réseaux", self.prompts[0])
        self.assertEqual(self.steps[-1][0], self.steps[-1][1])
        self.assertEqual(sorted(self.steps), self.steps)

    def test_the_topic_alone_leads_to_the_folder_that_takes_it(self):
        self.put("polycopie.pdf")
        self.assertEqual(self.ask({"polycopie.pdf": "Cours"}, {}), {"polycopie.pdf": "Licence 2"})

    def test_a_tree_without_the_word_is_offered_for_classes(self):
        self.put("TP_routage.pdf")
        years = [{"in": "Documents", "path": p, "words": ""} for p in ("S3", "S3/Réseaux", "S4", "S4/Réseaux", "Vrac")]
        self.assertEqual(self.ask({}, {"TP_routage.pdf": "S4/Réseaux"}, years), {"TP_routage.pdf": "S4/Réseaux"})
        self.assertNotIn("Vrac", self.prompts[-1])

    def test_folders_of_another_subject_are_not_offered_for_classes(self):
        self.put("TP_routage.pdf")
        trips = [{"in": "Documents", "path": p, "words": ""} for p in ("Voyages", "Voyages/Italie")]
        self.assertEqual(self.ask({}, {}, trips), {"TP_routage.pdf": "Cours"})
        self.assertEqual(self.asked, [])

    def test_loose_files_inside_the_folder_find_their_class(self):
        inside = self.docs / "Licence 2"
        self.put("TP_routage.pdf", "TP_kant.pdf", "Réseaux/TP_pointeurs.pdf", under=inside)
        known = {"TP_routage.pdf": "Réseaux", "TP_pointeurs.pdf": "Langage C"}
        self.assertEqual(self.ask({}, known, root=inside, recursive=True), {"TP_routage.pdf": "Réseaux"})
        self.assertEqual(self.ask({}, known, root=self.docs, recursive=True),
                         {"TP_routage.pdf": "Licence 2/Réseaux"})  # ce qui est déjà dans une matière y reste


class CreateTests(ShelvesCase):
    def test_creates_what_is_missing_under_its_real_name(self):
        (self.docs / "licence 2" / "Reseaux").mkdir(parents=True)
        mine, made, errors = shelves.create(shelves.clean(MINE), self.known)
        self.assertEqual((made, errors), (3, []))
        self.assertEqual(sorted(p.name for p in (self.docs / "licence 2").iterdir()),
                         ["Bases de données", "Langage C", "Reseaux"])
        self.assertIn("Reseaux", mine[1]["path"])
        self.assertEqual(shelves.create(mine, self.known)[1], 0)

    def test_unsafe_input_is_cleaned(self):
        raw = [{"in": "Documents", "path": "../../Windows/x"}, {"in": "C:/", "path": "a"}, {"in": "Images"}, "texte",
               {"in": "Documents", "path": "a/b/c/d/e/f", "words": 3}, {"in": "Documents", "path": "A/B/C/D"}]
        self.assertEqual(shelves.clean(raw), [{"in": "Documents", "path": "Windows/x", "words": ""},
                                              {"in": "Documents", "path": "a/b/c/d", "words": ""}])
        self.assertEqual(shelves.clean(None), [])

    def test_a_file_in_the_way_is_reported(self):
        self.put("Sauvegardes", under=self.docs)
        _, made, errors = shelves.create(shelves.clean(MINE), self.known)
        self.assertEqual(made, 4)
        self.assertEqual(len(errors), 1)
        self.assertTrue((self.docs / "Sauvegardes").is_file())


class BridgeTests(ShelvesCase):
    def setUp(self):
        super().setUp()
        for name, value in (("known_folders", lambda labels=(): [{"label": k, "path": str(p)} for k, p in
                                                                 self.known.items()]),
                            ("save_settings", mock.Mock())):
            patch = mock.patch.object(webapi, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.api = webapi.RegistreApi(str(self.root), str(self.root.parent / "rapports"))

    def test_from_the_dialog_to_the_disk_and_back(self):
        self.put("TP_OSPF.pdf", "TD_sql.pdf", "photo.jpg")
        self.api._scan_sync(self.root)
        preview = self.api.preview_folders([*MINE, {"in": "Documents", "path": ""}])
        self.assertEqual([row and row["count"] for row in preview["rows"]], [0, 1, 1, 0, 0, None])
        self.assertEqual(preview["rows"][2]["knows"], ["Bases de données", "BDD"])
        saved = self.api.save_folders(MINE)
        self.assertEqual((saved["made"], saved["errors"]), (5, []))
        self.assertIn(":Documents/Licence 2/Réseaux", saved["folders"])
        self.assertEqual(webapi.save_settings.call_args.kwargs["mine"], saved["mine"])
        json.dumps(saved)
        plan = self.api._plan_sync()["plan"]  # même quand on range « dans ce dossier »
        moves = [{"path": p, "dest": m["dest"]} for p, m in plan.items()]
        done = self.api._apply_sync(moves)
        self.assertEqual(len(done["moved"]), 3)
        self.assertTrue((self.docs / "Licence 2" / "Réseaux" / "TP_OSPF.pdf").is_file())
        self.assertIn(":Documents/Licence 2/Réseaux", {c["dir"] for c in done["changed"]})
        organizer.undo_journal(Path(done["file"]))
        self.assertEqual(sorted(os.listdir(self.root)), ["TD_sql.pdf", "TP_OSPF.pdf", "photo.jpg"])
        self.assertTrue((self.docs / "Licence 2" / "Réseaux").is_dir())  # ses dossiers restent

    def test_folders_can_be_made_before_any_scan(self):
        self.assertIsNone(self.api._root)
        self.assertFalse(self.api.preview_folders(MINE)["scanned"])
        self.assertEqual(self.api.save_folders(MINE)["made"], 5)
        self.assertEqual(self.api.initial()["mine"], shelves.clean(MINE))


if __name__ == "__main__":
    unittest.main()
