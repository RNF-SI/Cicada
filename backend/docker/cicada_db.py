#!/usr/bin/env python3
"""cicada-db — sauvegarde et restauration de la base de CICADA (#796).

Installé dans l'image backend (/usr/local/bin/cicada-db) et lancé par les
commandes du serveur (cicada-backup, cicada-restore, cicada-update) dans un
conteneur ponctuel du service `web` : mêmes identifiants (POSTGRES_*), même
réseau que l'application. C'est donc **la base que l'application utilise** qui
est sauvegardée, qu'elle soit dans Docker ou sur un PostgreSQL existant.

Volontairement indépendant de Django : il doit fonctionner quand le code de
l'application ne démarre plus (c'est précisément là qu'on en a besoin).

    cicada-db sauvegarder DOSSIER [--fichiers /app/media]
    cicada-db verifier    DOSSIER
    cicada-db restaurer   DOSSIER [--fichiers /app/media]
    cicada-db version

Sauvegarde : `pg_dump` des schémas de l'application (+ les objets de
l'application dans `public`), dans un instantané de la base dont on tire aussi
le nombre de lignes de chaque table. Le fichier est relu en entier et son
empreinte notée dans `base.json`.

Restauration : **tout ou rien**, dans une seule transaction, avec le compte de
l'application (aucun super-utilisateur : elle marche aussi sur une base
existante dont l'application n'est que propriétaire). Les schémas de
l'application sont supprimés puis recréés depuis l'archive, et le nombre de
lignes de chaque table est comparé à celui de la sauvegarde **avant** le COMMIT.
Une archive abîmée, un manque de droits ou un écart laissent la base intacte.

Fichiers déposés (#922) : un dossier `fichiers/` en clair et un manifeste
(`fichiers.json` : taille, date de modification et empreinte de chaque
fichier). L'hôte pré-lie l'arborescence de la sauvegarde précédente (liens
physiques, même système de fichiers) et dépose son manifeste dans
`fichiers.precedent.json` : seuls les fichiers nouveaux ou modifiés sont
recopiés, chacun dans un fichier neuf (jamais d'écriture dans un fichier
partagé). Chaque sauvegarde reste complète et autonome. L'ancien format
(`fichiers.tar.gz`) se vérifie et se restaure toujours.

Sortie : messages lisibles sur stderr, une ligne JSON de résultat sur stdout.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

#: 2 : fichiers déposés en dossier, sauvegarde incrémentale (#922).
VERSION_OUTIL = 2

FICHIER_BASE = 'base.dump'
MANIFESTE_BASE = 'base.json'
FICHIER_FICHIERS = 'fichiers.tar.gz'
MANIFESTE_FICHIERS = 'fichiers.json'
DOSSIER_FICHIERS = 'fichiers'
FORMAT_DOSSIER = 'dossier'
#: Manifeste de la sauvegarde précédente, déposé par l'hôte avec la
#: pré-liaison ; lu puis retiré par la sauvegarde.
REFERENCE_FICHIERS = 'fichiers.precedent.json'
#: Fichier en cours d'écriture : renommé sur sa destination une fois complet.
SUFFIXE_PARTIEL = '.cicada-partiel'

# Schémas de l'application : au compte de l'application, hors système, hors
# `public` (partagé avec les extensions) et hors schémas d'extension (tiger,
# topology…), qu'un compte simple ne peut ni supprimer ni recréer.
SCHEMAS_SQL = """
SELECT n.nspname FROM pg_namespace n
 WHERE n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'public')
   AND pg_get_userbyid(n.nspowner) = current_user
   AND NOT EXISTS (SELECT 1 FROM pg_extension e WHERE e.extnamespace = n.oid)
   AND NOT EXISTS (SELECT 1 FROM pg_depend d
                    WHERE d.classid = 'pg_namespace'::regclass AND d.objid = n.oid AND d.deptype = 'e')
 ORDER BY 1
"""

TABLES_SQL = """
SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p') AND n.nspname = ANY(%s)
   AND NOT EXISTS (SELECT 1 FROM pg_depend d
                    WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
 ORDER BY 1, 2
"""

# Début de la restauration, joué dans la transaction : vide les schémas de
# l'application et les objets qu'elle possède dans `public` (configuration de
# recherche french_unaccent…), sans toucher aux extensions.
PRELUDE = r"""
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '60s';
DO $cicada_nettoyage$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT n.nspname FROM pg_namespace n
     WHERE n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'public')
       AND pg_get_userbyid(n.nspowner) = current_user
       AND NOT EXISTS (SELECT 1 FROM pg_extension e WHERE e.extnamespace = n.oid)
       AND NOT EXISTS (SELECT 1 FROM pg_depend d
                        WHERE d.classid = 'pg_namespace'::regclass AND d.objid = n.oid AND d.deptype = 'e')
  LOOP
    EXECUTE format('DROP SCHEMA %I CASCADE', r.nspname);
  END LOOP;
  FOR r IN
    SELECT (pg_identify_object(o.classid, o.objid, 0)).type AS type,
           (pg_identify_object(o.classid, o.objid, 0)).identity AS identity
      FROM (
        SELECT 'pg_class'::regclass::oid AS classid, c.oid AS objid, c.relowner AS owner, 1 AS ordre
          FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r','p','v','m','S','f')
        UNION ALL
        SELECT 'pg_proc'::regclass::oid, p.oid, p.proowner, 2 FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace
        UNION ALL
        SELECT 'pg_ts_config'::regclass::oid, c.oid, c.cfgowner, 3 FROM pg_ts_config c WHERE c.cfgnamespace = 'public'::regnamespace
        UNION ALL
        SELECT 'pg_ts_dict'::regclass::oid, d.oid, d.dictowner, 4 FROM pg_ts_dict d WHERE d.dictnamespace = 'public'::regnamespace
        UNION ALL
        SELECT 'pg_type'::regclass::oid, t.oid, t.typowner, 5 FROM pg_type t
         WHERE t.typnamespace = 'public'::regnamespace AND t.typtype IN ('e','d','r')
      ) o
     WHERE pg_get_userbyid(o.owner) = current_user
       AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = o.classid AND d.objid = o.objid AND d.deptype = 'e')
     ORDER BY o.ordre
  LOOP
    EXECUTE format('DROP %s IF EXISTS %s CASCADE', r.type, r.identity);
  END LOOP;
END
$cicada_nettoyage$;
-- Les index sans accents (TaxRef, HabRef, CAMPanule) exigent unaccent()
-- IMMUTABLE ; une base neuve ne l'a pas encore. Sans droit, l'erreur de
-- l'index dira laquelle.
DO $cicada_unaccent$
BEGIN
  ALTER FUNCTION public.unaccent(text) IMMUTABLE;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'unaccent() non modifiable : %', SQLERRM;
END
$cicada_unaccent$;
"""

# Entrées de l'archive à ne pas rejouer : le schéma public existe toujours
# (et n'appartient pas à l'application), la table de référence de PostGIS est
# fournie par l'extension et refusée à un compte simple.
TOC_EXCLUE = re.compile(r'^\d+; \d+ \d+ (SCHEMA - public |TABLE DATA public spatial_ref_sys )')


class Erreur(Exception):
    """Échec expliqué : affiché tel quel à l'administrateur."""


def info(message):
    print(message, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Connexion : celle de l'application
# ---------------------------------------------------------------------------

def parametres():
    """Paramètres libpq tirés des variables de l'application (POSTGRES_*)."""
    manquantes = [v for v in ('POSTGRES_DB', 'POSTGRES_USER') if not os.environ.get(v)]
    if manquantes:
        raise Erreur(f"Variables absentes : {', '.join(manquantes)} (à lancer dans le conteneur de l'application)")
    env = dict(os.environ)
    env.update({
        'PGHOST': os.environ.get('POSTGRES_HOST', 'db'),
        'PGPORT': os.environ.get('POSTGRES_PORT', '5432'),
        'PGDATABASE': os.environ['POSTGRES_DB'],
        'PGUSER': os.environ['POSTGRES_USER'],
        'PGPASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
        'PGAPPNAME': 'cicada-db',
        'PGCONNECT_TIMEOUT': '15',
    })
    # Même chiffrement que l'application (pg_dump / pg_restore le lisent aussi).
    if os.environ.get('POSTGRES_SSLMODE'):
        env['PGSSLMODE'] = os.environ['POSTGRES_SSLMODE']
    return env


def connecter(env):
    import psycopg
    try:
        return psycopg.connect(
            host=env['PGHOST'], port=env['PGPORT'], dbname=env['PGDATABASE'], user=env['PGUSER'],
            password=env['PGPASSWORD'], application_name='cicada-db', connect_timeout=15,
            autocommit=True,
        )
    except psycopg.Error as e:
        raise Erreur(f"Connexion à la base {env['PGDATABASE']} sur {env['PGHOST']}:{env['PGPORT']} impossible : {e}")


def version_serveur(conn):
    num = int(conn.execute('SHOW server_version_num').fetchone()[0])
    return num // 10000, conn.execute('SHOW server_version').fetchone()[0].split()[0]


def outil(nom, major):
    """Binaire PostgreSQL de la version majeure du serveur, sinon le plus
    récent disponible s'il la couvre. pg_dump refuse un serveur plus récent que
    lui ; une sortie d'une version plus récente que le serveur peut contenir des
    réglages qu'il ne connaît pas : on prend la même version quand elle existe."""
    candidats = [f'/usr/lib/postgresql/{major}/bin/{nom}']
    racine = '/usr/lib/postgresql'
    if os.path.isdir(racine):
        for v in sorted((d for d in os.listdir(racine) if d.isdigit()), key=int, reverse=True):
            if int(v) >= major:
                candidats.append(f'{racine}/{v}/bin/{nom}')
    trouve = shutil.which(nom)
    if trouve:
        candidats.append(trouve)
    for chemin in candidats:
        if os.path.isfile(chemin) and os.access(chemin, os.X_OK):
            sortie = subprocess.run([chemin, '--version'], capture_output=True, text=True).stdout
            m = re.search(r'(\d+)(?:\.\d+)?', sortie)
            if m and int(m.group(1)) >= major:
                return chemin
    raise Erreur(f"{nom} pour PostgreSQL {major} introuvable dans l'image : serveur trop récent pour cet outil")


# ---------------------------------------------------------------------------
# Empreintes et manifestes
# ---------------------------------------------------------------------------

def sha256(chemin):
    h = hashlib.sha256()
    with open(chemin, 'rb') as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b''):
            h.update(bloc)
    return h.hexdigest()


def ecrire_json(chemin, donnees):
    tmp = chemin + '.partiel'
    with open(tmp, 'w') as f:
        json.dump(donnees, f, indent=1, ensure_ascii=False)
    os.replace(tmp, chemin)


def lire_json(chemin):
    try:
        with open(chemin) as f:
            return json.load(f)
    except FileNotFoundError:
        raise Erreur(f"{os.path.basename(chemin)} absent : sauvegarde incomplète")
    except ValueError:
        raise Erreur(f"{os.path.basename(chemin)} illisible : sauvegarde abîmée")


def maintenant():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def ident(*parties):
    return '.'.join('"' + p.replace('"', '""') + '"' for p in parties)


# ---------------------------------------------------------------------------
# Sauvegarde
# ---------------------------------------------------------------------------

def sauvegarder(dossier, fichiers=None):
    env = parametres()
    os.makedirs(dossier, exist_ok=True)
    conn = connecter(env)
    major, version = version_serveur(conn)
    pg_dump = outil('pg_dump', major)
    pg_restore = outil('pg_restore', major)

    # Un seul instantané pour le dump et le comptage des lignes : sans lui, une
    # sauvegarde faite application en marche (quotidienne) ne pourrait pas
    # être vérifiée à la restauration.
    conn.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
    instantane = conn.execute('SELECT pg_export_snapshot()').fetchone()[0]
    schemas = [r[0] for r in conn.execute(SCHEMAS_SQL).fetchall()]
    if not schemas:
        raise Erreur(f"Aucun schéma de l'application dans {env['PGDATABASE']} (compte {env['PGUSER']})")

    cible = os.path.join(dossier, FICHIER_BASE)
    partiel = cible + '.partiel'
    info(f"Sauvegarde de la base {env['PGDATABASE']} ({env['PGHOST']}:{env['PGPORT']}, PostgreSQL {version}), "
         f"{len(schemas)} schémas…")
    cmd = [pg_dump, '-Fc', '--no-password', f'--snapshot={instantane}', '-f', partiel,
           '--exclude-table-data=public.spatial_ref_sys', '-n', 'public']
    for s in schemas:
        cmd += ['-n', s]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        _supprimer(partiel)
        raise Erreur(f"pg_dump a échoué : {(r.stderr or r.stdout).strip()[-800:]}")

    tables = {}
    for schema, table in conn.execute(TABLES_SQL, (schemas,)).fetchall():
        tables[f'{schema}.{table}'] = conn.execute(f'SELECT count(*) FROM {ident(schema, table)}').fetchone()[0]
    migrations = _dernieres_migrations(conn, schemas)
    conn.execute('ROLLBACK')
    conn.close()

    # Relecture complète : une archive qui ne se relit pas ne sert à rien.
    r = subprocess.run([pg_restore, '-f', os.devnull, partiel], capture_output=True, text=True)
    if r.returncode != 0:
        _supprimer(partiel)
        raise Erreur(f"Archive produite illisible : {(r.stderr or r.stdout).strip()[-800:]}")
    os.replace(partiel, cible)
    manifeste = {
        'outil': VERSION_OUTIL,
        'date': maintenant(),
        'base': env['PGDATABASE'],
        'hote': f"{env['PGHOST']}:{env['PGPORT']}",
        'compte': env['PGUSER'],
        'postgresql': version,
        'postgresql_majeure': major,
        'schemas': schemas,
        'fichier': FICHIER_BASE,
        'taille': os.path.getsize(cible),
        'sha256': sha256(cible),
        'lignes': sum(tables.values()),
        'tables': tables,
        'migrations': migrations,
    }
    ecrire_json(os.path.join(dossier, MANIFESTE_BASE), manifeste)
    info(f"  base : {manifeste['taille'] // 1024} Kio, {len(tables)} tables, {manifeste['lignes']} lignes, relue en entier")

    resultat = {'base': _resume(manifeste)}
    if fichiers:
        resultat['fichiers'] = sauvegarder_fichiers(dossier, fichiers)
    return resultat


def _dernieres_migrations(conn, schemas):
    """Dernière migration appliquée de chaque application Django (diagnostic :
    dit de quelle version de CICADA vient la sauvegarde)."""
    if 'utilisateurs' not in schemas:
        return {}
    existe = conn.execute("SELECT to_regclass('utilisateurs.django_migrations')").fetchone()[0]
    if not existe:
        return {}
    lignes = conn.execute('SELECT app, max(name) FROM utilisateurs.django_migrations GROUP BY app ORDER BY app').fetchall()
    return {app: nom for app, nom in lignes}


def sauvegarder_fichiers(dossier, racine):
    """Fichiers déposés, en dossier (#922). Seuls les fichiers nouveaux ou
    modifiés (taille ou date de modification) sont recopiés ; les autres sont
    ceux que l'hôte a pré-liés depuis la sauvegarde précédente."""
    if not os.path.isdir(racine):
        raise Erreur(f"Dossier des fichiers déposés introuvable : {racine}")
    cible = os.path.join(dossier, DOSSIER_FICHIERS)
    reference, nom_reference, repli = _lire_reference(dossier)
    os.makedirs(cible, exist_ok=True)
    dossiers, fichiers, liens = _parcourir(racine)

    # 1. Ce qui n'est plus (ou plus du même type) dans les fichiers déposés
    #    quitte la sauvegarde : un lien retiré, jamais un fichier modifié.
    attendus = {**{d: 'd' for d in dossiers}, **{f: 'f' for f in fichiers}, **{lien: 'l' for lien in liens}}
    for haut, sous, noms in os.walk(cible, topdown=False):
        for nom in noms + sous:
            chemin = os.path.join(haut, nom)
            rel = os.path.relpath(chemin, cible)
            if attendus.get(rel) != _type(chemin):
                _retirer(chemin)

    # 2. Arborescence, puis fichiers.
    for rel in dossiers:
        os.makedirs(os.path.join(cible, rel), exist_ok=True)
    entrees, nouveaux, octets_nouveaux, partages = {}, [], 0, 0
    for rel, st in fichiers.items():
        dest = os.path.join(cible, rel)
        connu = reference.get(rel)
        if (connu and connu[0] == st.st_size and connu[1] == st.st_mtime_ns
                and _type(dest) == 'f' and os.lstat(dest).st_size == st.st_size):
            entrees[rel] = list(connu)
            partages += 1
            continue
        entrees[rel] = [st.st_size, st.st_mtime_ns, _copier(os.path.join(racine, rel), dest, st)]
        nouveaux.append(rel)
        octets_nouveaux += st.st_size
    for rel, lien in liens.items():
        dest = os.path.join(cible, rel)
        if not (os.path.islink(dest) and os.readlink(dest) == lien):
            _retirer(dest)
            os.symlink(lien, dest)

    # 3. Relecture de ce qui vient d'être écrit (les fichiers partagés ont été
    #    relus quand ils l'ont été, et le sont par `verifier`).
    for rel in nouveaux:
        if sha256(os.path.join(cible, rel)) != entrees[rel][2]:
            raise Erreur(f"Fichier déposé mal recopié dans la sauvegarde : {rel}")

    manifeste = {
        'outil': VERSION_OUTIL, 'outil_minimum': 2, 'format': FORMAT_DOSSIER, 'date': maintenant(),
        'dossier': DOSSIER_FICHIERS, 'nombre': len(entrees), 'taille': sum(e[0] for e in entrees.values()),
        'nouveaux': len(nouveaux), 'octets_nouveaux': octets_nouveaux, 'partages': partages,
        'reference': nom_reference, 'repli': repli,
        'fichiers': entrees, 'liens': liens, 'dossiers': dossiers,
    }
    manifeste['sha256'] = _empreinte_arborescence(manifeste)
    ecrire_json(os.path.join(dossier, MANIFESTE_FICHIERS), manifeste)
    _supprimer(os.path.join(dossier, REFERENCE_FICHIERS))
    info(f"  fichiers déposés : {len(entrees)} fichiers, {len(nouveaux)} nouveaux ou modifiés "
         f"({octets_nouveaux // 1024} Kio recopiés), {partages} repris de la sauvegarde {nom_reference or '—'}"
         + (f" ; {repli}" if repli else ''))
    return _resume_fichiers(manifeste)


def _lire_reference(dossier):
    """(entrées, nom, repli) de la sauvegarde précédente déposée par l'hôte.
    Une référence d'un autre format, abîmée ou absente : copie complète."""
    chemin = os.path.join(dossier, REFERENCE_FICHIERS)
    try:
        with open(chemin) as f:
            ref = json.load(f)
    except (FileNotFoundError, ValueError):
        return {}, None, None
    if not isinstance(ref, dict):
        return {}, None, None
    repli = ref.get('repli') or None
    entrees = ref.get('fichiers') if ref.get('format') == FORMAT_DOSSIER else None
    if repli or not isinstance(entrees, dict):
        return {}, None, repli
    valides = {rel: e for rel, e in entrees.items()
               if isinstance(e, list) and len(e) == 3 and _relatif_sur(rel)}
    return valides, ref.get('sauvegarde'), None


def _parcourir(racine):
    """(dossiers, {fichier: stat}, {lien symbolique: cible}), chemins relatifs
    triés ; ignore les restes d'une restauration interrompue."""
    dossiers, fichiers, liens = [], {}, {}
    for haut, sous, noms in os.walk(racine):
        rel_haut = os.path.relpath(haut, racine)
        if rel_haut == '.':
            sous[:] = [d for d in sous if not d.startswith('.restauration')]
            noms = [n for n in noms if not n.startswith('.restauration')]
        sous.sort()
        for nom in list(sous):
            chemin = os.path.join(haut, nom)
            rel = os.path.normpath(os.path.join(rel_haut, nom))
            if os.path.islink(chemin):
                liens[rel] = os.readlink(chemin)
                sous.remove(nom)
            else:
                dossiers.append(rel)
        for nom in sorted(noms):
            chemin = os.path.join(haut, nom)
            rel = os.path.normpath(os.path.join(rel_haut, nom))
            st = os.lstat(chemin)
            if stat.S_ISLNK(st.st_mode):
                liens[rel] = os.readlink(chemin)
            elif stat.S_ISREG(st.st_mode):
                fichiers[rel] = st
    return dossiers, dict(sorted(fichiers.items())), dict(sorted(liens.items()))


def _type(chemin):
    try:
        mode = os.lstat(chemin).st_mode
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(mode):
        return 'l'
    if stat.S_ISDIR(mode):
        return 'd'
    return 'f' if stat.S_ISREG(mode) else '?'


def _retirer(chemin):
    """Retire une entrée de la sauvegarde en cours : un fichier partagé n'y est
    qu'un lien, le retirer ne touche pas les autres sauvegardes."""
    if _type(chemin) == 'd':
        shutil.rmtree(chemin)
    else:
        _supprimer(chemin)


def _copier(source, dest, st):
    """Copie dans un fichier **neuf** puis renommage : si `dest` est partagé
    avec une autre sauvegarde, seul son lien est remplacé. Renvoie l'empreinte."""
    partiel = dest + SUFFIXE_PARTIEL
    _supprimer(partiel)
    h = hashlib.sha256()
    with open(source, 'rb') as s, open(partiel, 'xb') as d:
        for bloc in iter(lambda: s.read(1024 * 1024), b''):
            h.update(bloc)
            d.write(bloc)
    # Mode d'origine (comme l'archive le gardait), rendu par la restauration.
    os.chmod(partiel, stat.S_IMODE(st.st_mode))
    os.utime(partiel, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(partiel, dest)
    return h.hexdigest()


def _empreinte_arborescence(m):
    """Empreinte du contenu décrit par le manifeste : une entrée retouchée à la
    main (taille, empreinte d'un fichier, lien) se voit à la vérification."""
    contenu = json.dumps([sorted(m.get('fichiers', {}).items()), sorted(m.get('liens', {}).items()),
                          sorted(m.get('dossiers', []))], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(contenu.encode()).hexdigest()


def _relatif_sur(rel):
    """Chemin relatif qui reste dans son dossier (manifeste non fiable)."""
    return (isinstance(rel, str) and rel and not os.path.isabs(rel)
            and os.path.normpath(rel) == rel and not rel.startswith('..'))


def _resume_fichiers(m):
    cles = ('taille', 'sha256', 'nombre', 'format', 'nouveaux', 'octets_nouveaux', 'partages', 'reference', 'repli')
    return {k: m.get(k) for k in cles if k in m or k in ('taille', 'sha256', 'nombre')}


def _supprimer(chemin):
    try:
        os.remove(chemin)
    except FileNotFoundError:
        pass


def _resume(m):
    return {k: m[k] for k in ('date', 'base', 'hote', 'postgresql', 'taille', 'sha256', 'lignes', 'migrations')}


# ---------------------------------------------------------------------------
# Vérification
# ---------------------------------------------------------------------------

def verifier(dossier, avec_fichiers=None):
    """Empreinte + relecture complète. avec_fichiers=None : les fichiers
    déposés sont vérifiés s'ils sont dans la sauvegarde."""
    manifeste = lire_json(os.path.join(dossier, MANIFESTE_BASE))
    archive = os.path.join(dossier, manifeste.get('fichier', FICHIER_BASE))
    if not os.path.isfile(archive):
        raise Erreur(f"{os.path.basename(archive)} absent : sauvegarde incomplète")
    if sha256(archive) != manifeste.get('sha256'):
        raise Erreur("Empreinte de la base différente de celle notée à la sauvegarde : fichier abîmé ou modifié")
    pg_restore = outil('pg_restore', int(manifeste.get('postgresql_majeure') or 0))
    r = subprocess.run([pg_restore, '-f', os.devnull, archive], capture_output=True, text=True)
    if r.returncode != 0:
        raise Erreur(f"Archive de la base illisible : {(r.stderr or r.stdout).strip()[-800:]}")
    resultat = {'base': _resume(manifeste)}
    chemin_f = os.path.join(dossier, MANIFESTE_FICHIERS)
    if avec_fichiers or (avec_fichiers is None and os.path.exists(chemin_f)):
        resultat['fichiers'] = verifier_fichiers(dossier)
    return resultat


def verifier_fichiers(dossier):
    """Fichiers déposés : chaque fichier relu et comparé à son empreinte
    (dossier, #922), ou l'archive entière (ancien format)."""
    mf = lire_json(os.path.join(dossier, MANIFESTE_FICHIERS))
    if int(mf.get('outil_minimum') or 1) > VERSION_OUTIL:
        raise Erreur(f"Fichiers déposés sauvegardés par un outil plus récent (version {mf.get('outil_minimum')} "
                     f"au moins, celui-ci est en version {VERSION_OUTIL}) : restaurer avec la version de CICADA "
                     "installée sur le serveur")
    if mf.get('format') != FORMAT_DOSSIER:
        archive_f = os.path.join(dossier, mf.get('fichier', FICHIER_FICHIERS))
        if not os.path.isfile(archive_f) or sha256(archive_f) != mf.get('sha256'):
            raise Erreur("Archive des fichiers déposés absente ou abîmée (empreinte différente)")
        return {k: mf[k] for k in ('taille', 'sha256', 'nombre')}
    racine = os.path.join(dossier, mf.get('dossier', DOSSIER_FICHIERS))
    if not os.path.isdir(racine):
        raise Erreur("Dossier des fichiers déposés absent de la sauvegarde : sauvegarde incomplète")
    if _empreinte_arborescence(mf) != mf.get('sha256'):
        raise Erreur("Manifeste des fichiers déposés modifié depuis la sauvegarde (empreinte différente)")
    for rel in [*mf.get('fichiers', {}), *mf.get('liens', {}), *mf.get('dossiers', [])]:
        if not _relatif_sur(rel):
            raise Erreur(f"Manifeste des fichiers déposés invalide : chemin {rel!r} hors de la sauvegarde")
    for rel, (taille, _mtime, empreinte) in mf.get('fichiers', {}).items():
        chemin = os.path.join(racine, rel)
        if _type(chemin) != 'f' or os.path.getsize(chemin) != taille or sha256(chemin) != empreinte:
            raise Erreur(f"Fichier déposé absent ou abîmé dans la sauvegarde : {rel}")
    for rel, lien in mf.get('liens', {}).items():
        if not os.path.islink(os.path.join(racine, rel)) or os.readlink(os.path.join(racine, rel)) != lien:
            raise Erreur(f"Lien absent ou modifié dans la sauvegarde : {rel}")
    return _resume_fichiers(mf)


# ---------------------------------------------------------------------------
# Restauration
# ---------------------------------------------------------------------------

def restaurer(dossier, fichiers=None):
    env = parametres()
    verifier(dossier, avec_fichiers=bool(fichiers))
    manifeste = lire_json(os.path.join(dossier, MANIFESTE_BASE))
    archive = os.path.join(dossier, manifeste.get('fichier', FICHIER_BASE))

    conn = connecter(env)
    major, version = version_serveur(conn)
    conn.close()
    if major != manifeste.get('postgresql_majeure'):
        info(f"  ! sauvegarde faite sous PostgreSQL {manifeste.get('postgresql')}, serveur actuel {version}")
    pg_restore = outil('pg_restore', major)
    psql = outil('psql', major)

    toc = subprocess.run([pg_restore, '-l', archive], capture_output=True, text=True)
    if toc.returncode != 0:
        raise Erreur(f"Sommaire de l'archive illisible : {toc.stderr.strip()[-500:]}")
    with tempfile.NamedTemporaryFile('w', suffix='.list', delete=False) as f:
        f.write(''.join(l + '\n' for l in toc.stdout.splitlines() if not TOC_EXCLUE.match(l)))
        liste = f.name

    info(f"Restauration de {env['PGDATABASE']} ({env['PGHOST']}:{env['PGPORT']}) depuis la sauvegarde "
         f"du {manifeste.get('date')} — tout ou rien…")
    erreurs = tempfile.TemporaryFile('w+')
    try:
        p_psql = subprocess.Popen([psql, '-X', '-q', '--no-password', '-v', 'ON_ERROR_STOP=1', '-f', '-'],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=erreurs, env=env)
        p_rest = subprocess.Popen([pg_restore, '-L', liste, '--clean', '--if-exists', '--no-owner',
                                   '--no-acl', '-f', '-', archive],
                                  stdout=subprocess.PIPE, stderr=erreurs)
        coupe = False
        try:
            p_psql.stdin.write(PRELUDE.encode())
            for bloc in iter(lambda: p_rest.stdout.read(1024 * 1024), b''):
                p_psql.stdin.write(bloc)
        except BrokenPipeError:
            coupe = True  # psql s'est arrêté sur une erreur : rien n'est validé
        # Fermé avant d'attendre : si psql s'est arrêté, pg_restore ne doit pas
        # rester bloqué sur un tuyau que plus personne ne lit.
        p_rest.stdout.close()
        rc_rest = p_rest.wait()
        if not coupe:
            fin = _controle_lignes(manifeste['tables']) + 'COMMIT;\n' if rc_rest == 0 else 'ROLLBACK;\n'
            try:
                p_psql.stdin.write(fin.encode())
            except BrokenPipeError:
                pass
        try:
            p_psql.stdin.close()
        except BrokenPipeError:
            pass
        rc_psql = p_psql.wait()
        erreurs.seek(0)
        journal = erreurs.read()
    finally:
        erreurs.close()
        os.unlink(liste)

    if rc_rest != 0 or rc_psql != 0:
        lignes = [l for l in journal.splitlines() if re.search(r'ERR|FATAL|error', l)]
        raise Erreur("Restauration annulée, la base n'a pas été modifiée : "
                     + ('\n'.join(lignes[-6:]) or journal.strip()[-800:] or f'code {rc_psql}'))

    # Statistiques à jour : sans elles, les requêtes à jointures profondes
    # deviennent très lentes juste après la restauration.
    subprocess.run([psql, '-X', '-q', '--no-password', '-c', 'ANALYZE'], env=env, capture_output=True)
    info(f"  base restaurée : {len(manifeste['tables'])} tables, {manifeste.get('lignes')} lignes, contrôlées")
    resultat = {'base': _resume(manifeste)}
    if fichiers:
        resultat['fichiers'] = restaurer_fichiers(dossier, fichiers)
    return resultat


def _controle_lignes(tables):
    """Bloc SQL, joué avant le COMMIT, qui annule tout si une table n'a pas le
    nombre de lignes noté à la sauvegarde."""
    tests = []
    for nom, attendu in sorted(tables.items()):
        schema, table = nom.split('.', 1)
        tests.append(f"  IF (SELECT count(*) FROM {ident(schema, table)}) <> {int(attendu)} THEN "
                     f"RAISE EXCEPTION 'Contrôle après restauration : {nom.replace(chr(39), chr(39) * 2)} "
                     f"n''a pas {int(attendu)} lignes'; END IF;\n")
    return 'DO $cicada_controle$\nBEGIN\n' + ''.join(tests) + 'END\n$cicada_controle$;\n'


def restaurer_fichiers(dossier, racine):
    """Remplace les fichiers déposés par ceux de la sauvegarde. Toujours une
    **copie** (#922) : un fichier de sauvegarde partagé par lien physique avec
    d'autres sauvegardes ne doit jamais pouvoir être modifié par l'application."""
    mf = lire_json(os.path.join(dossier, MANIFESTE_FICHIERS))
    if not os.path.isdir(racine):
        raise Erreur(f"Dossier des fichiers déposés introuvable : {racine}")
    # Extraction à côté, puis remplacement : une archive qui casse en route
    # laisse les fichiers actuels en place.
    temp = os.path.join(racine, '.restauration')
    shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp)
    if mf.get('format') == FORMAT_DOSSIER:
        source = os.path.join(dossier, mf.get('dossier', DOSSIER_FICHIERS))
        for rel in mf.get('dossiers', []):
            os.makedirs(os.path.join(temp, rel), exist_ok=True)
        for rel, (taille, _mtime, _empreinte) in mf.get('fichiers', {}).items():
            dest = os.path.join(temp, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(os.path.join(source, rel), dest, follow_symlinks=False)
            if os.path.getsize(dest) != taille:
                shutil.rmtree(temp, ignore_errors=True)
                raise Erreur(f"Fichier déposé mal restauré : {rel} — fichiers actuels laissés en place")
        for rel, lien in mf.get('liens', {}).items():
            os.makedirs(os.path.dirname(os.path.join(temp, rel)), exist_ok=True)
            os.symlink(lien, os.path.join(temp, rel))
    else:
        archive = os.path.join(dossier, mf.get('fichier', FICHIER_FICHIERS))
        with tarfile.open(archive, 'r:gz') as tar:
            tar.extractall(temp, filter='data')
    for nom in os.listdir(racine):
        if nom == '.restauration':
            continue
        chemin = os.path.join(racine, nom)
        if os.path.isdir(chemin) and not os.path.islink(chemin):
            shutil.rmtree(chemin)
        else:
            os.remove(chemin)
    for nom in os.listdir(temp):
        os.rename(os.path.join(temp, nom), os.path.join(racine, nom))
    os.rmdir(temp)
    info(f"  fichiers déposés restaurés : {mf.get('nombre')} fichiers")
    return {k: mf[k] for k in ('taille', 'sha256', 'nombre')}


# ---------------------------------------------------------------------------

def main(argv=None):
    os.umask(0o077)  # sauvegarde lisible par son propriétaire seul
    parser = argparse.ArgumentParser(prog='cicada-db', description=__doc__.split('\n\n')[0])
    sous = parser.add_subparsers(dest='action', required=True)
    for nom in ('sauvegarder', 'restaurer'):
        p = sous.add_parser(nom)
        p.add_argument('dossier')
        p.add_argument('--fichiers', help='dossier des fichiers déposés (ex. /app/media)')
    sous.add_parser('verifier').add_argument('dossier')
    sous.add_parser('version')
    args = parser.parse_args(argv)
    try:
        if args.action == 'version':
            resultat = {'outil': VERSION_OUTIL}
        elif args.action == 'sauvegarder':
            resultat = sauvegarder(args.dossier, args.fichiers)
        elif args.action == 'verifier':
            resultat = verifier(args.dossier)
        else:
            resultat = restaurer(args.dossier, args.fichiers)
    except Erreur as e:
        info(f"ÉCHEC : {e}")
        print(json.dumps({'ok': False, 'erreur': str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps({'ok': True, **resultat}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
