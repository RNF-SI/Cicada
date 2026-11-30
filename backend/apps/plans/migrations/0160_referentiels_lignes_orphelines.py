"""
#835 — Lignes du journal des passages de référentiel dont l'élément a disparu.

Le formulaire d'un enjeu ou d'une responsabilité supprimait puis recréait ses
taxons et habitats à chaque enregistrement : la ligne « à actualiser » d'un
passage TaxRef / HabRef désignait alors une ligne disparue (``objet_id``, sans
clé étrangère), impossible à solder et comptée sans fin dans le bandeau.

Une fois par instance (mise à jour par le bouton) :
- la ligne est rattachée à la ligne recréée quand celle-ci se retrouve sans
  ambiguïté (même code, même plan, suivie par aucune autre ligne) ;
- sinon elle est close (« Élément retiré »), comme le fait désormais le signal
  à la suppression de l'élément.
Le retour ne rouvre rien (noop) : le nouveau statut disparaît avec le choix.
"""
import logging

from django.db import migrations, models

logger = logging.getLogger('apps.plans')

# cible → (modèle, champ du code, code entier, chemin du plan du parent)
LIAISONS = {
    'enjeu_taxon': ('CorEnjeuTaxon', 'cd_nom', True, 'id_enjeu__id_pg'),
    'responsabilite_taxon': ('CorResponsabiliteTaxon', 'cd_nom', True, None),
    'enjeu_habitat': ('CorEnjeuHabitat', 'cd_hab', False, 'id_enjeu__id_pg'),
    'responsabilite_habitat': ('CorResponsabiliteHabitat', 'cd_hab', False, None),
}
AUTRES = {'pression': 'Pression', 'suivi_habitat': 'SuiviInventaire'}


def reparer(apps, schema_editor):
    Ligne = apps.get_model('plans', 'PassageReferentielObjet')
    rattachees = closes = 0
    a_actualiser = Ligne.objects.filter(statut='a_actualiser', objet_id__isnull=False)
    for cible, (nom, champ, entier, chemin_plan) in LIAISONS.items():
        Modele = apps.get_model('plans', nom)
        lignes = list(a_actualiser.filter(cible=cible))
        existants = set(Modele.objects.filter(pk__in=[l.objet_id for l in lignes]).values_list('pk', flat=True))
        suivis = set(Ligne.objects.filter(cible=cible).exclude(statut='retire')
                     .values_list('objet_id', flat=True))
        for ligne in lignes:
            if ligne.objet_id in existants:
                continue
            try:
                code = int(ligne.ancien_code) if entier else ligne.ancien_code
            except (TypeError, ValueError):
                code = None
            candidats = Modele.objects.none()
            if code not in (None, ''):
                candidats = Modele.objects.filter(**{champ: code}).exclude(pk__in=suivis)
                if chemin_plan:
                    candidats = candidats.filter(**{chemin_plan: ligne.plan_id}) if ligne.plan_id else Modele.objects.none()
            candidats = list(candidats.values_list('pk', flat=True)[:2])
            if len(candidats) == 1:
                ligne.objet_id = candidats[0]
                ligne.save(update_fields=['objet_id'])
                suivis.add(candidats[0])
                rattachees += 1
            else:
                ligne.statut = 'retire'
                ligne.save(update_fields=['statut'])
                closes += 1
    for cible, nom in AUTRES.items():
        Modele = apps.get_model('plans', nom)
        lignes = a_actualiser.filter(cible=cible)
        disparus = (set(lignes.values_list('objet_id', flat=True))
                    - set(Modele.objects.values_list('pk', flat=True)))
        closes += lignes.filter(objet_id__in=disparus).update(statut='retire')
    if rattachees or closes:
        logger.info("#835 — journal des référentiels : %s ligne(s) rattachée(s) à l'élément recréé, "
                    "%s ligne(s) close(s) (élément retiré)", rattachees, closes)


class Migration(migrations.Migration):

    dependencies = [
        ("plans", "0159_oo_orphelins"),
    ]

    operations = [
        migrations.AlterField(
            model_name="passagereferentielobjet",
            name="statut",
            field=models.CharField(
                choices=[
                    ("applique", "Changé automatiquement"),
                    ("a_actualiser", "À actualiser"),
                    ("actualise", "Actualisé"),
                    ("retire", "Élément retiré"),
                ],
                max_length=20,
                verbose_name="Statut",
            ),
        ),
        migrations.RunPython(reparer, migrations.RunPython.noop),
    ]
