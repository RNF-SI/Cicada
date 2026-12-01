"""#867 § 4 — Outils pour tester une migration de données dans son état
historique : la base est ramenée juste avant la migration, les données y sont
créées par les modèles de cet état, puis la migration est appliquée.

Règle : toute migration ``RunPython`` qui touche au suivi ou aux montants a un
test de ce type (``test_migrations_historiques_867.py``). Le test porte
``django_db(transaction=True, serialized_rollback=True)`` et appelle
``revenir_au_dernier_etat()`` dans un ``finally``."""
from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor


def migrer(*cibles):
    """Amène la base à ``cibles`` ((app, migration), …) ; rend le registre de
    modèles historiques de cet état."""
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(list(cibles))
    executor.loader.build_graph()
    return executor.loader.project_state(list(cibles)).apps


def revenir_au_dernier_etat():
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


def auteur(apps):
    return apps.get_model('users', 'Role').objects.create(email='migration.historique@test.fr')


def plan_et_action(apps, qui, numero=1, parent=None, rang=1, statut='valide', **action):
    """Un plan et une action reliée par l'arborescence (enjeu → OLT → NE →
    indicateur → métrique), créés avec les modèles historiques."""
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    a = {'id_utilisateur_ajout': qui}
    annee = date.today().year
    Nomenclature, TypeNomenclature = apps.get_model('core', 'Nomenclature'), apps.get_model('core', 'TypeNomenclature')
    type_cat, _ = TypeNomenclature.objects.get_or_create(mnemonique='CAT_HISTORIQUE', defaults={'label': 'Catégorie'})
    categorie, _ = Nomenclature.objects.get_or_create(id_type=type_cat, cd_nomenclature='PR',
                                                      defaults={'label': 'Prairies'})
    plan = m('PlanGestion').objects.create(
        nom=f'Réserve — v{numero}', statut=statut, rang=rang, version=numero, plan_parent=parent,
        annee_debut=annee - 2, annee_fin=annee + 3, slug=f'reserve-historique-v{numero}', **a)
    enjeu = m('Enjeu').objects.create(id_pg=plan, libelle='Prairies', id_categorie=categorie,
                                      slug=f'prairies-v{numero}', **a)
    olt = m('ObjectifLongTerme').objects.create(id_enjeu=enjeu, libelle='Maintenir', **a)
    ne = m('NiveauExigence').objects.create(id_olt=olt, libelle='Bon état', **a)
    indicateur = m('Indicateur').objects.create(id_ne=ne, nom_indicateur='Hauteur d’herbe', **a)
    metrique = m('Metrique').objects.create(id_indicateur=indicateur, nom_metrique='Hauteur', **a)
    champs = {'code_operation': 'PR-01', 'libelle': 'Fauche tardive',
              'annee_min': annee - 1, 'annee_max': annee + 1, **action}
    operation = m('Operation').objects.create(**champs, **a)
    operation.metriques.add(metrique)
    return plan, operation, metrique
