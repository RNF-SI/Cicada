"""#922 — Fichiers déposés : sauvegarde incrémentale par liens physiques.

`backend/docker/cicada_db.py`, partie fichiers, sans base de données :

- une sauvegarde est un dossier `fichiers/` en clair et un manifeste
  (taille, date de modification, empreinte de chaque fichier) ;
- l'hôte pré-lie l'arborescence de la sauvegarde précédente (même système de
  fichiers) et dépose son manifeste (`fichiers.precedent.json`) : l'outil ne
  recopie que les fichiers nouveaux ou modifiés, jamais en écrivant dans un
  fichier partagé ;
- chaque sauvegarde reste autonome : vérifiée et restaurée seule ;
- l'ancien format (`fichiers.tar.gz`) se vérifie et se restaure toujours.
"""
import importlib.util
import json
import os
import pathlib
import tarfile

import pytest

OUTIL = pathlib.Path(__file__).resolve().parents[3] / 'docker' / 'cicada_db.py'


def charger_outil():
    spec = importlib.util.spec_from_file_location('cicada_db_fichiers', OUTIL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


db = charger_outil()


@pytest.fixture
def media(tmp_path):
    m = tmp_path / 'media'
    (m / 'plans' / '42').mkdir(parents=True)
    (m / 'plans' / '42' / 'arrêté.pdf').write_bytes(b'%PDF-1.4 ' + b'x' * 50_000)
    (m / 'logo.png').write_bytes(b'\x89PNG')
    (m / 'vide').mkdir()
    return m


def sauvegarder(tmp_path, media, nom, precedente=None):
    """Comme l'hôte puis le conteneur : pré-liaison, puis l'outil."""
    dossier = tmp_path / 'sauvegardes' / nom
    dossier.mkdir(parents=True)
    if precedente is not None:
        source = precedente / 'fichiers'
        for haut, _sous, noms in os.walk(source):
            rel = os.path.relpath(haut, source)
            (dossier / 'fichiers' / rel).mkdir(parents=True, exist_ok=True)
            for n in noms:
                if not os.path.islink(os.path.join(haut, n)):
                    os.link(os.path.join(haut, n), dossier / 'fichiers' / rel / n)
        reference = json.loads((precedente / 'fichiers.json').read_text())
        reference['sauvegarde'] = precedente.name
        (dossier / db.REFERENCE_FICHIERS).write_text(json.dumps(reference))
    resultat = db.sauvegarder_fichiers(str(dossier), str(media))
    return dossier, resultat


def contenu(racine):
    racine = pathlib.Path(racine)
    return {str(p.relative_to(racine)): (p.read_bytes() if p.is_file() else None)
            for p in sorted(racine.rglob('*')) if not p.name.startswith('.restauration')}


def inode(p):
    return os.stat(p).st_ino


class TestFormat:
    def test_dossier_en_clair_et_manifeste(self, tmp_path, media):
        dossier, resultat = sauvegarder(tmp_path, media, 's1')
        assert not (dossier / 'fichiers.tar.gz').exists()
        assert (dossier / 'fichiers' / 'plans' / '42' / 'arrêté.pdf').read_bytes().startswith(b'%PDF')
        assert (dossier / 'fichiers' / 'vide').is_dir()
        mf = json.loads((dossier / 'fichiers.json').read_text())
        assert mf['format'] == 'dossier' and mf['outil_minimum'] == 2
        taille, _mtime, empreinte = mf['fichiers']['plans/42/arrêté.pdf']
        assert taille == 50_009 and empreinte == db.sha256(str(media / 'plans/42/arrêté.pdf'))
        assert resultat['nombre'] == 2 and resultat['nouveaux'] == 2 and resultat['partages'] == 0
        assert resultat['reference'] is None
        assert not (dossier / db.REFERENCE_FICHIERS).exists()

    def test_aller_retour(self, tmp_path, media):
        dossier, _ = sauvegarder(tmp_path, media, 's1')
        attendu = contenu(media)
        (media / 'logo.png').unlink()
        (media / 'ajout.txt').write_text('déposé après')
        db.verifier_fichiers(str(dossier))
        db.restaurer_fichiers(str(dossier), str(media))
        assert contenu(media) == attendu


class TestIncrementale:
    def test_inchange_partage_nouveau_copie(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        (media / 'annexe.pdf').write_bytes(b'nouvelle annexe')
        s2, r = sauvegarder(tmp_path, media, 's2', precedente=s1)
        pdf = 'fichiers/plans/42/arrêté.pdf'
        assert inode(s1 / pdf) == inode(s2 / pdf)
        assert r['partages'] == 2 and r['nouveaux'] == 1 and r['octets_nouveaux'] == len(b'nouvelle annexe')
        assert r['reference'] == 's1'

    def test_modifie_meme_taille_recopie_sans_toucher_la_precedente(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        logo = media / 'logo.png'
        avant = (s1 / 'fichiers' / 'logo.png').read_bytes()
        logo.write_bytes(b'\x89PNH')          # même taille
        st = logo.stat()
        os.utime(logo, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        s2, r = sauvegarder(tmp_path, media, 's2', precedente=s1)
        assert (s2 / 'fichiers' / 'logo.png').read_bytes() == b'\x89PNH'
        assert (s1 / 'fichiers' / 'logo.png').read_bytes() == avant   # lien rompu, jamais réécrit
        assert inode(s1 / 'fichiers/logo.png') != inode(s2 / 'fichiers/logo.png')
        assert r['nouveaux'] == 1
        db.verifier_fichiers(str(s1))
        db.verifier_fichiers(str(s2))

    def test_supprime_absent_de_la_suivante_garde_dans_la_precedente(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        (media / 'logo.png').unlink()
        (media / 'vide').rmdir()
        s2, r = sauvegarder(tmp_path, media, 's2', precedente=s1)
        assert not (s2 / 'fichiers' / 'logo.png').exists()
        assert not (s2 / 'fichiers' / 'vide').exists()
        assert (s1 / 'fichiers' / 'logo.png').exists()
        assert r['nombre'] == 1

    def test_sans_reference_copie_complete(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        s2, r = sauvegarder(tmp_path, media, 's2')
        assert r['nouveaux'] == 2 and r['partages'] == 0
        assert inode(s1 / 'fichiers/logo.png') != inode(s2 / 'fichiers/logo.png')

    def test_repli_signale(self, tmp_path, media):
        """L'hôte n'a pas pu lier (autre système de fichiers) : il le dit dans la
        référence, l'outil copie tout et le note au manifeste."""
        s1, _ = sauvegarder(tmp_path, media, 's1')
        s2 = tmp_path / 'sauvegardes' / 's2'
        s2.mkdir()
        (s2 / db.REFERENCE_FICHIERS).write_text(json.dumps(
            {'sauvegarde': 's1', 'repli': 'liens physiques impossibles (Invalid cross-device link)'}))
        r = db.sauvegarder_fichiers(str(s2), str(media))
        assert r['nouveaux'] == 2 and 'cross-device' in r['repli']

    def test_reference_pre_liee_mais_absente_du_disque(self, tmp_path, media):
        """Manifeste de référence sans le fichier lié : recopié, pas supposé là."""
        s1, _ = sauvegarder(tmp_path, media, 's1')
        s2 = tmp_path / 'sauvegardes' / 's2'
        s2.mkdir()
        ref = json.loads((s1 / 'fichiers.json').read_text())
        (s2 / db.REFERENCE_FICHIERS).write_text(json.dumps({**ref, 'sauvegarde': 's1'}))
        r = db.sauvegarder_fichiers(str(s2), str(media))
        assert r['nouveaux'] == 2
        db.verifier_fichiers(str(s2))

    def test_lien_symbolique_conserve(self, tmp_path, media):
        (media / 'raccourci').symlink_to('logo.png')
        s1, _ = sauvegarder(tmp_path, media, 's1')
        s2, _ = sauvegarder(tmp_path, media, 's2', precedente=s1)
        assert os.readlink(s2 / 'fichiers' / 'raccourci') == 'logo.png'
        (media / 'raccourci').unlink()
        db.restaurer_fichiers(str(s2), str(media))
        assert os.readlink(media / 'raccourci') == 'logo.png'


class TestAutonomie:
    def test_reference_supprimee_les_suivantes_restent_completes(self, tmp_path, media):
        import shutil
        s1, _ = sauvegarder(tmp_path, media, 's1')
        (media / 'annexe.pdf').write_bytes(b'annexe')
        s2, _ = sauvegarder(tmp_path, media, 's2', precedente=s1)
        s3, _ = sauvegarder(tmp_path, media, 's3', precedente=s2)
        attendu = contenu(media)
        shutil.rmtree(s1)                     # élagage de la sauvegarde de référence
        shutil.rmtree(s2)
        for nom in list(attendu):
            p = media / nom
            if p.is_file():
                p.unlink()
        db.verifier_fichiers(str(s3))
        db.restaurer_fichiers(str(s3), str(media))
        assert contenu(media) == attendu

    def test_restaurer_copie_et_ne_lie_jamais(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        db.restaurer_fichiers(str(s1), str(media))
        restaure = media / 'plans' / '42' / 'arrêté.pdf'
        assert inode(restaure) != inode(s1 / 'fichiers/plans/42/arrêté.pdf')
        restaure.write_bytes('modifié par l’application'.encode())
        db.verifier_fichiers(str(s1))       # la sauvegarde n'a pas bougé

    def test_mode_d_origine_rendu_a_la_restauration(self, tmp_path, media):
        (media / 'logo.png').chmod(0o644)
        s1, _ = sauvegarder(tmp_path, media, 's1')
        (media / 'logo.png').unlink()
        db.restaurer_fichiers(str(s1), str(media))
        assert (media / 'logo.png').stat().st_mode & 0o777 == 0o644

    def test_fichier_abime_detecte(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        cible = s1 / 'fichiers' / 'plans' / '42' / 'arrêté.pdf'
        cible.write_bytes(b'%PDF-1.4 ' + b'y' * 50_000)
        with pytest.raises(db.Erreur, match='plans/42/arrêté.pdf'):
            db.verifier_fichiers(str(s1))

    def test_fichier_manquant_detecte(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        (s1 / 'fichiers' / 'logo.png').unlink()
        with pytest.raises(db.Erreur, match='logo.png'):
            db.verifier_fichiers(str(s1))

    def test_manifeste_qui_sort_du_dossier_refuse(self, tmp_path, media):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        mf = json.loads((s1 / 'fichiers.json').read_text())
        mf['fichiers']['../../etc/passwd'] = [1, 0, '0' * 64]
        (s1 / 'fichiers.json').write_text(json.dumps(mf))
        with pytest.raises(db.Erreur):
            db.verifier_fichiers(str(s1))

    def test_outil_trop_ancien_refus_clair(self, tmp_path, media, monkeypatch):
        s1, _ = sauvegarder(tmp_path, media, 's1')
        monkeypatch.setattr(db, 'VERSION_OUTIL', 1)
        with pytest.raises(db.Erreur, match='plus récent'):
            db.verifier_fichiers(str(s1))


class TestAncienFormat:
    def test_fichiers_tar_gz_verifie_et_restaure(self, tmp_path, media):
        attendu = contenu(media)
        dossier = tmp_path / 'ancienne'
        dossier.mkdir()
        archive = dossier / 'fichiers.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for nom in sorted(os.listdir(media)):
                tar.add(media / nom, arcname=nom)
        (dossier / 'fichiers.json').write_text(json.dumps({
            'outil': 1, 'date': '2026-11-01T00:45:00+01:00', 'fichier': 'fichiers.tar.gz',
            'taille': archive.stat().st_size, 'sha256': db.sha256(str(archive)), 'nombre': 2}))
        (media / 'logo.png').unlink()
        assert db.verifier_fichiers(str(dossier))['nombre'] == 2
        db.restaurer_fichiers(str(dossier), str(media))
        assert contenu(media) == attendu

    def test_ancienne_sauvegarde_n_est_jamais_une_reference(self, tmp_path, media):
        s2 = tmp_path / 'sauvegardes' / 's2'
        s2.mkdir(parents=True)
        (s2 / db.REFERENCE_FICHIERS).write_text(json.dumps(
            {'sauvegarde': 's1', 'outil': 1, 'fichier': 'fichiers.tar.gz', 'nombre': 2}))
        r = db.sauvegarder_fichiers(str(s2), str(media))
        assert r['nouveaux'] == 2 and r['reference'] is None
