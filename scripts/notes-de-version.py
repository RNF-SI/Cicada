#!/usr/bin/env python3
"""Notes de version d'une release GitHub, tirées des messages de commit.

    scripts/notes-de-version.py v0.1.72            # depuis le tag précédent
    scripts/notes-de-version.py v0.1.72 v0.1.69    # depuis un tag donné
    scripts/notes-de-version.py v0.1.73 --a-savoir notes.md > release.md

Les commits suivent la convention `type(portée): sujet (#issue)` (commitlint) :
les `feat` deviennent les nouveautés, les `fix` les corrections, le reste
(dépendances, CI, tests…) est replié dans une section technique. Une section
fixe dit à l'administrateur comment mettre à jour et où trouver quoi faire si
ça se passe mal — la page d'aide de l'instance étant servie par l'application,
elle renvoie au guide sur GitHub.

Une version de référentiel (Gestref, PressRef, TaxRef, HabRef) livrée depuis
le tag de départ fait l'objet d'une section (#956) : elle ne s'applique pas
seule, le super admin en décide dans *Administration › Référentiels*.

Le résumé pour les utilisateurs (#974), `backend/nouveautes/X.Y.Z.md` à la
révision publiée, ouvre les notes (« En bref ») : c'est le même texte que les
instances affichent. Absent, le script le signale (sans bloquer) : l'écran dira
« Corrections et améliorations de stabilité ».

`--a-savoir FICHIER` ajoute en tête un texte rédigé à la main : problème connu,
changement de comportement, geste attendu de l'administrateur… Relire le
résultat avant `gh release create vX.Y.Z --notes-file release.md`.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DEPOT = 'https://github.com/RNF-SI/Cicada'
GUIDE = f'{DEPOT}/blob/main/documentation/docs/administration/installation.md'

MOTIF = re.compile(r'^(?P<type>[a-z]+)(?:\((?P<portee>[^)]*)\))?(?P<rupture>!)?:\s*(?P<sujet>.+)$')
TECHNIQUE = {'build': 'dépendances', 'ci': 'intégration continue', 'test': 'tests', 'refactor': 'refonte',
             'perf': 'performances', 'docs': 'documentation', 'chore': 'maintenance', 'style': 'style'}


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True, check=True).stdout


def cle(tag):
    return tuple(int(x) for x in re.findall(r'\d+', tag))


def tag_precedent(tag):
    """Dernière release publiée avant `tag` : un tag sans release (version
    abandonnée, comme 0.1.70 et 0.1.71) n'a été installé nulle part, ses
    changements sont à annoncer avec la version suivante."""
    try:
        sortie = subprocess.run(['gh', 'release', 'list', '--exclude-drafts', '--limit', '100',
                                 '--json', 'tagName', '--jq', '.[].tagName'],
                                capture_output=True, text=True, check=True).stdout
        publiees = [t for t in sortie.split() if t.startswith('v')]
    except (OSError, subprocess.CalledProcessError):
        publiees = []
    if tag != 'HEAD':
        publiees = [t for t in publiees if t != tag and cle(t) < cle(tag)]
    if publiees:
        return max(publiees, key=cle)
    return git('describe', '--tags', '--abbrev=0', '--match', 'v*', f'{tag}^').strip()


def commits(depuis, jusqua):
    sortie = git('log', '--no-merges', '--format=%s', f'{depuis}..{jusqua}')
    return [ligne for ligne in sortie.splitlines() if ligne.strip()]


# #956 — dossiers des versions livrées, et ce que chacun versionne.
REFERENTIELS = {
    'backend/nomenclatures_data/referentiels_types_action/': "types d'action",
    'backend/nomenclatures_data/referentiels_versions/pressref/': 'types de pression',
    'backend/nomenclatures_data/referentiels_versions/taxref/': 'taxons',
    'backend/nomenclatures_data/referentiels_versions/habref/': 'habitats',
}


def versions_livrees(rev):
    """{code: (libellé, ce qu'elle versionne)} des versions livrées à `rev`."""
    chemins = git('ls-tree', '-r', '--name-only', rev, '--', *REFERENTIELS).splitlines()
    out = {}
    for chemin in chemins:
        if chemin.endswith('/version.json'):
            meta = json.loads(git('show', f'{rev}:{chemin}'))
            quoi = next(v for k, v in REFERENTIELS.items() if chemin.startswith(k))
            out[meta['code']] = (meta.get('libelle') or meta['code'], quoi)
    return out


def nouveaux_referentiels(depuis, jusqua):
    """Versions livrées à `jusqua` qui ne l'étaient pas à `depuis` (par code :
    un dossier renommé ou corrigé n'est pas une nouvelle version)."""
    avant = versions_livrees(depuis)
    return [v for code, v in versions_livrees(jusqua).items() if code not in avant]


def resume_utilisateurs(tag):
    """#974 — résumé de la version pour les utilisateurs, à la révision `tag`
    (`HEAD` avant de taguer : la version est alors celle de version.txt), ou None."""
    version = tag.lstrip('v')
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        version = git('show', f'{tag}:version.txt').strip()
    try:
        return git('show', f'{tag}:backend/nouveautes/{version}.md').strip() or None
    except subprocess.CalledProcessError:
        return None


def classer(sujets):
    nouveautes, corrections, technique, autres = [], [], [], []
    for ligne in sujets:
        m = MOTIF.match(ligne)
        if not m:
            autres.append(ligne)
            continue
        if m['type'] == 'chore' and m['sujet'].startswith('bump version'):
            continue
        texte = m['sujet'] + (f" — *{m['portee']}*" if m['portee'] else '')
        if m['rupture']:
            texte = '⚠ ' + texte
        if m['type'] == 'feat':
            nouveautes.append(texte)
        elif m['type'] == 'fix':
            corrections.append(texte)
        else:
            technique.append(f"{TECHNIQUE.get(m['type'], m['type'])} : {texte}")
    return nouveautes, corrections, technique + autres


def notes(tag, depuis, a_savoir=None):
    nouveautes, corrections, technique = classer(commits(depuis, tag))
    version = tag.lstrip('v')
    morceaux = []
    resume = resume_utilisateurs(tag)
    if resume:
        morceaux += ['## En bref', '', resume, '']
    else:
        print(f'⚠ pas de résumé pour les utilisateurs (backend/nouveautes/<version>.md à {tag}) : '
              'les instances afficheront « Corrections et améliorations de stabilité ».', file=sys.stderr)
    if a_savoir:
        morceaux += ['## À savoir', '', a_savoir.strip(), '']
    referentiels = nouveaux_referentiels(depuis, tag)
    if referentiels:
        morceaux += ['## Nouvelle version de référentiel', '',
                     *(f'- **{libelle}** ({quoi})' for libelle, quoi in referentiels), '',
                     'Elle ne s\'applique pas d\'elle-même : rien ne change dans les plans tant que le '
                     'super admin ne l\'a pas décidé, dans *Administration › Référentiels* (simulation, '
                     'puis passage). Il en est prévenu par une notification et une pastille sur ce menu.',
                     '']
    for titre, lignes in (('Nouveautés', nouveautes), ('Corrections', corrections)):
        if lignes:
            morceaux += [f'## {titre}', '', *(f'- {ligne}' for ligne in lignes), '']
    if technique:
        morceaux += ['<details><summary>Technique</summary>', '', *(f'- {ligne}' for ligne in technique),
                     '', '</details>', '']
    morceaux += [
        '## Mettre à jour une instance', '',
        f'*Administration › Mise à jour* (bouton « Mettre à jour »), ou sur le serveur '
        f'`sudo cicada-update install {version}`. Rien d\'autre à lancer : la base est sauvegardée et '
        'vérifiée avant le changement de version, et l\'instance revient d\'elle-même à sa version '
        'précédente si la nouvelle ne démarre pas.', '',
        '- Après coup, sur le serveur : `sudo cicada-update status` (versions, conteneurs, issue de la '
        'mise à jour, sauvegarde prise avant).',
        f'- Si ça s\'est mal passé : [guide d\'administration, § 6 « Une mise à jour s\'est mal passée »]'
        f'({GUIDE}) — que faire selon la situation, revenir en arrière.',
        '',
        f'**Historique complet** : {DEPOT}/compare/{depuis}...{tag}',
    ]
    return '\n'.join(morceaux) + '\n'


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('tag', help='tag de la version, ex. v0.1.73 (ou HEAD avant de taguer)')
    p.add_argument('depuis', nargs='?', help='tag de départ (défaut : le tag précédent)')
    p.add_argument('--a-savoir', type=Path, help='texte rédigé à la main, placé en tête')
    args = p.parse_args(argv)
    depuis = args.depuis or tag_precedent(args.tag)
    a_savoir = args.a_savoir.read_text() if args.a_savoir else None
    sys.stdout.write(notes(args.tag, depuis, a_savoir))
    return 0


if __name__ == '__main__':
    sys.exit(main())
