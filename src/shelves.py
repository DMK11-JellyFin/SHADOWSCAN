"""« Mes dossiers » : les rangements que la personne s'est faits, et les mots qui y mènent.

Un dossier reconnaît son propre nom (« Réseaux »), son abréviation (« BDD », « L2 ») et les mots qu'on lui ajoute.
Le plus précis l'emporte : un TP de réseaux va dans « Licence 2/Réseaux », un autre cours dans « Licence 2 ».
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from src.organizer import (
    MAX_LEVELS,
    TOPICS,
    _fold,
    _is_document,
    _resolve_folder,
    _same_shelf,
    is_protected_root,
    sanitize_folder,
    sure_topic,
)
from src.system import LIBRARIES

MAX_FOLDERS = 80
_NOT_BY_WORDS = {"Executables"}  # « CiscoPacketTracer_setup.exe » est un programme, pas un cours
_NOT_BY_EXT = {".lnk", ".url", ".ttf", ".otf", ".woff", ".woff2"}
_SMALL = {"de", "des", "du", "d", "l", "la", "le", "les", "et", "en", "a", "au", "aux", "un", "une", "pour",
          "of", "the", "and", "to", "in", "for", "an"}
_LETTER = r"[^\W\d_]"


def clean(raw) -> list[dict]:
    """Liste sûre, sans doublon : [{"in": "Documents", "path": "Licence 2/Réseaux", "words": "ospf, vlan"}]."""
    out, seen = [], set()
    for item in raw if isinstance(raw, list) else ():
        path = sanitize_folder(item.get("path"), MAX_LEVELS) if isinstance(item, dict) else None
        if not path or item.get("in") not in LIBRARIES or (item["in"], _fold(path)) in seen:
            continue
        seen.add((item["in"], _fold(path)))
        words = item.get("words") if isinstance(item.get("words"), str) else ""
        out.append({"in": item["in"], "path": path, "words": " ".join(words.split())[:300]})
    return out[:MAX_FOLDERS]


def create(folders: list[dict], known: dict) -> tuple[list[dict], int, list[str]]:
    """Crée les dossiers qui manquent. Renvoie (dossiers sous leur vrai nom, nombre créé, erreurs)."""
    out, errors, made = [], [], 0
    for item in folders:
        try:
            base = Path(known[item["in"]]).resolve()
            inner = Path()
            for part in item["path"].split("/"):  # « reseaux » tapé alors que « Réseaux » existe : c'est le même
                inner /= _twin(base / inner, part)
            target = _resolve_folder(base, inner.as_posix())[1]
            for folder in reversed([target, *target.parents][:len(inner.parts)]):
                if not folder.is_dir():
                    folder.mkdir()
                    made += 1
            out.append({**item, "path": inner.as_posix()})
        except (OSError, KeyError) as exc:
            out.append(item)
            errors.append(f"{item['path']} : {getattr(exc, 'strerror', None) or exc}")
    return clean(out), made, errors


def _twin(folder: Path, name: str) -> str:
    if (folder / name).exists():
        return name
    try:
        with os.scandir(folder) as entries:
            return next((e.name for e in entries if _fold(e.name) == _fold(name) and e.is_dir()), name)
    except OSError:
        return name


# ---------- mots ----------
def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+[+#]*", _fold(text))


def _telling(text: str) -> list[str]:
    """Les mots qui comptent : « Bases de données » se reconnaît à « bases » et « données »."""
    tokens = _tokens(text)
    return [t for t in tokens if t not in _SMALL] or tokens


def _pattern(tokens) -> list[re.Pattern]:
    """Un motif par mot, tous exigés. « réseau » trouve « réseaux » ; « licence 2 » ne trouve pas « licence (12) »."""
    glued: list[str] = []
    for token in tokens:
        if token.isdigit() and glued:
            glued[-1] += rf"[\W_]*{token}(?!\d)"
            continue
        plural = token.isalpha() and len(token) > 3
        body = re.escape(token[:-1] if plural and token[-1] in "sx" else token) + ("[sx]?" if plural else "")
        before = rf"(?<!{_LETTER})" if token[0].isalpha() else r"(?<!\d)"
        after = rf"(?!{_LETTER})" if token[-1].isalpha() else r"(?!\d)" if token[-1].isdigit() else ""
        glued.append(before + body + after)
    return [re.compile(g) for g in glued]


def automatic(name: str) -> list[str]:
    """Ce qu'un dossier reconnaît sans qu'on le lui dise : son nom, et son abréviation courante."""
    tokens = _tokens(name)
    out = [name.strip()]
    if len(tokens) == 2 and tokens[0].isalpha() and tokens[1].isdigit():
        out.append(tokens[0][0].upper() + tokens[1])  # Licence 2 : L2
    elif len(tokens) > 2 and (short := "".join(t[0] for t in tokens).upper()) not in ("PDF", "DOC"):
        out.append(short)  # Bases de données : BDD
    return out


def _haystack(name: str) -> str:
    split = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ])", " ", name)  # « CoursReseaux »
    return f"{_fold(name)} / {_fold(split)}"


class _Shelf:
    def __init__(self, item: dict, folder: Path, dest: str):
        self.item, self.path, self.words, self.folder, self.dest = item, item["path"], item["words"], folder, dest
        self.key = (item["in"], *_fold(item["path"]).split("/"))
        name = item["path"].rpartition("/")[2]
        added = [w for w in re.split(r"[,;]", item["words"]) if w.strip()]
        entries = {tuple(_telling(word)) for word in (*automatic(name), *added)}
        self.patterns = [_pattern(entry) for entry in entries if entry]
        # « cours » vaut pour tout le sujet : TP, TD, examens… (voir SURE_WORDS)
        self.topics = {t for t in TOPICS if _same_shelf(t) & {_fold(w) for w in (name, *added)}}

    def hits(self, haystack: str, topic: str | None) -> float:
        found = sum(all(p.search(haystack) for p in pattern) for pattern in self.patterns)
        return found or (.5 if topic in self.topics else 0)

    def above(self, other: _Shelf) -> bool:
        return len(self.key) < len(other.key) and other.key[:len(self.key)] == self.key


class Shelves:
    """Les dossiers de la personne, vus depuis le dossier analysé."""

    def __init__(self, root: Path, folders: list[dict], known: dict):
        root = Path(root).resolve()
        self.bases: dict[str, Path] = {}
        self._all: list[_Shelf] = []
        self._inside: list[_Shelf] = []  # ceux qui sont dans le dossier analysé
        for item in folders:
            base = Path(known[item["in"]]).resolve() if item["in"] in known else None
            if base is None:
                continue
            folder = base / item["path"]
            if folder == root or root in folder.parents:
                inner = folder.relative_to(root).as_posix()
                shelf = _Shelf(item, folder, "" if inner == "." else inner)
                if shelf.dest:
                    self._inside.append(shelf)
            elif is_protected_root(base):
                continue
            else:
                shelf = _Shelf(item, folder, f":{item['in']}/{item['path']}")
                self.bases[item["in"]] = base
            self._all.append(shelf)
        self.dests = {s.dest for s in self._all if s.dest}

    def dest_of(self, item: dict) -> str | None:
        return next((s.dest for s in self._all if s.item is item), None)

    def present(self) -> list[str]:
        return [s.dest for s in self._all if s.dest and s.folder.is_dir()]

    def _find(self, rec: dict) -> _Shelf | None:
        if rec.get("category") in _NOT_BY_WORDS or rec.get("extension") in _NOT_BY_EXT:
            return None
        haystack = _haystack(os.path.splitext(rec["name"])[0])
        topic = sure_topic(rec["name"]) if _is_document(rec) else None
        return self._best({s: n for s in self._all if (n := s.hits(haystack, topic))})

    def _best(self, scores: dict[_Shelf, float]) -> _Shelf | None:
        # Les réponses précises d'abord ; « L1_reseaux » départage « Licence 1/Réseaux » et « Licence 2/Réseaux ».
        leaves = {s: n + sum(m for up, m in scores.items() if up.above(s)) / 10
                  for s, n in scores.items() if not any(s.above(o) for o in scores)}
        best = [s for s, n in leaves.items() if n == max(leaves.values())]
        if len(best) < 2:
            return best[0] if best else None
        shared = [s for s in self._all if all(s.above(b) for b in best)]  # deux matières : leur dossier commun
        return max(shared, key=lambda s: len(s.key), default=None)

    def match(self, rec: dict) -> str | None:
        """Dossier de ce fichier. "" : il y est déjà. None : aucun ne lui correspond."""
        found = self._find(rec)
        if not found:
            return None
        holder = self.holder(rec["path"])
        if holder in self._inside:  # déjà rangé : seul un dossier plus précis, dans celui-ci, peut le faire bouger
            return found.dest if holder.above(found) else ""
        return "" if holder and (found is holder or found.above(holder)) else found.dest

    def holder(self, path: str) -> _Shelf | None:
        """Le dossier de la personne où ce fichier se trouve déjà."""
        around = [s for s in self._all if s.folder in Path(path).parents]
        return max(around, key=lambda s: len(s.key), default=None)

    def keeps(self, path: str) -> bool:
        """Vrai si ce fichier est déjà dans un de ces dossiers, à l'intérieur du dossier analysé."""
        return self.holder(path) in self._inside

    # ---------- pour l'IA ----------
    def offer(self) -> dict[str, tuple[str, str]]:
        """Première question, « quel sujet ? » : {nom: (dossier, ce qu'on y met)}, sans les sous-dossiers.
        Un dossier qui reprend tout un sujet (« Licence 2 », avec le mot « cours ») y est déjà, sous le nom du sujet."""
        out = {}
        for s in self._all:
            if s.dest and not s.topics and not any(o.above(s) for o in self._all):
                inner = (o.path.rpartition("/")[2] for o in self._under(s))
                out[s.path] = s.dest, ", ".join(filter(None, (s.words, *inner)))[:200]
        return out

    def for_topic(self, topic: str | None) -> str | None:
        """Dossier de la personne qui reprend ce sujet. "" : c'est le dossier analysé lui-même."""
        found = self._best({s: 1 for s in self._all if topic in s.topics})
        return found.dest if found else None

    def closer(self, dest: str | None, topic: str | None) -> set[str]:
        """Seconde question, « lequel ? » : les dossiers plus précis que dest, quand les mots du nom n'ont pas suffi."""
        if dest is not None:
            return {o.dest for s in self._all if s.dest == dest for o in self._under(s)}
        if topic != "Cours":
            return set()
        # Personne n'a dit où vont les cours : une arborescence sans autre sujet a des chances d'être la bonne.
        trees = [(s, self._under(s)) for s in self._all if not any(o.above(s) for o in self._all)]
        return {o.dest for s, under in trees if under and not s.topics for o in (s, *under) if o.dest}

    def closer_than(self, path: str) -> set[str]:
        """Les dossiers plus précis que celui où ce fichier se trouve déjà."""
        here = self.holder(path)
        return {o.dest for o in self._under(here)} if here else set()

    def names(self, dests) -> dict[str, tuple[str, str]]:
        """{nom le plus court qui suffit: (dossier, mots)} : « Réseaux » plutôt que « Licence 2/Réseaux »."""
        some = [s for s in self._all if s.dest in dests]
        shared = max((s for s in self._all if all(s.above(o) for o in some)), key=lambda s: len(s.key), default=None)
        return {s.path[len(shared.path) + 1 if shared else 0:]: (s.dest, s.words) for s in some}

    def _under(self, shelf: _Shelf) -> list[_Shelf]:
        return [s for s in self._all if shelf.above(s)]
