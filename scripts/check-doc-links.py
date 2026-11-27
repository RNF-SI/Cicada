#!/usr/bin/env python3
"""Vérifie les liens relatifs et les ancres des fichiers Markdown du dépôt.

Couvre tous les `.md` suivis par git, hors site d'aide (`documentation/docs/`,
vérifié par `mkdocs build --strict`). Les ancres sont calculées comme GitHub
les calcule (minuscules, ponctuation retirée, accents et `_` gardés, espaces
→ `-`, suffixe `-1`, `-2`… pour les titres répétés ; `{#id}` et `id="…"`
explicites acceptés).

Usage : `python3 scripts/check-doc-links.py` depuis la racine du dépôt.
Sort en erreur (code 1) au premier lien cassé trouvé, après les avoir tous
listés.
"""
import pathlib
import re
import subprocess
import sys

BLOC_CODE = re.compile(r"```.*?```", re.S)
LIEN = re.compile(r"\]\(([^)\s]+)\)")
TITRE = re.compile(r"^#{1,6}\s+(.*)$", re.M)


def fichiers_markdown():
    sortie = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [f for f in sortie.split("\n")
            if f and not f.startswith("documentation/docs/") and "node_modules" not in f]


def ancre_github(titre):
    titre = re.sub(r"\{#[^}]*\}", "", titre).strip()
    titre = re.sub(r"[`*]", "", titre)
    titre = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", titre)
    titre = re.sub(r"[^\w\- ]", "", titre.lower())
    return titre.replace(" ", "-")


_cache = {}


def ancres(chemin):
    if chemin not in _cache:
        try:
            texte = BLOC_CODE.sub("", chemin.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            texte = ""
        trouvees, vues = set(), {}
        for m in TITRE.finditer(texte):
            a = ancre_github(m.group(1))
            n = vues.get(a, 0)
            vues[a] = n + 1
            trouvees.add(a if n == 0 else f"{a}-{n}")
            explicite = re.search(r"\{#([^}]*)\}", m.group(1))
            if explicite:
                trouvees.add(explicite.group(1))
        trouvees |= set(re.findall(r'id="([^"]+)"', texte))
        _cache[chemin] = trouvees
    return _cache[chemin]


def main():
    problemes = []
    for f in fichiers_markdown():
        source = pathlib.Path(f)
        texte = BLOC_CODE.sub("", source.read_text(encoding="utf-8"))
        for m in LIEN.finditer(texte):
            url = m.group(1)
            if re.match(r"^(https?:|mailto:)", url):
                continue
            chemin, _, fragment = url.partition("#")
            cible = (source.parent / chemin) if chemin else source
            cible = pathlib.Path(str(cible).replace("%20", " "))
            if not cible.exists():
                problemes.append(f"{f} : lien cassé {url}")
            elif fragment and cible.suffix == ".md" and fragment not in ancres(cible):
                problemes.append(f"{f} : ancre absente {url}")
    for p in problemes:
        print(p)
    print(f"{len(problemes)} problème(s)")
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main())
