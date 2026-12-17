"""
Signals Django pour les plans de gestion.
"""
import logging

from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_delete, sender='plans.CorFacteurEnjeu')
def delete_orphaned_facteur_influence(sender, instance, **kwargs):
    """Supprime un facteur d'influence qui n'est plus rattaché à aucun enjeu (#552).

    Depuis le passage au partage M2M, `FacteurInfluence` n'a plus de FK vers
    `Enjeu` : plus rien ne le cascade. Supprimer un enjeu (ou un plan entier)
    n'effaçait donc que les liaisons, laissant derrière le facteur ET tout son
    sous-arbre (pressions → OO → RA → indicateurs).

    On raisonne sur la liaison plutôt que sur l'enjeu, ce qui couvre tous les
    chemins (suppression d'enjeu, de plan, ou simple retrait du facteur d'un
    enjeu) : dès qu'une liaison disparaît, le facteur n'est supprimé que s'il ne
    reste rattaché à aucun autre enjeu — un facteur partagé survit donc à la
    suppression de l'un de ses enjeux, ce qui est tout l'intérêt de #552.
    """
    from django.db.models import QuerySet

    from .models_enjeux import CorFacteurEnjeu, FacteurInfluence

    facteur_id = instance.id_facteur_influence_id
    if facteur_id is None:
        return

    # Le facteur est lui-même à l'origine de la suppression : Django efface ses
    # liaisons (cascade) puis le facteur. Sans ce garde-fou on le supprimerait
    # ici, sous les pieds du collector, qui ne trouverait plus rien à effacer.
    origin = kwargs.get('origin')
    origin_model = origin.model if isinstance(origin, QuerySet) else type(origin)
    if origin_model is FacteurInfluence:
        return

    if CorFacteurEnjeu.objects.filter(id_facteur_influence_id=facteur_id).exists():
        return

    logger.debug(
        "Suppression du facteur d'influence orphelin %s (plus aucun enjeu lié)",
        facteur_id,
    )
    FacteurInfluence.objects.filter(pk=facteur_id).delete()


def oo_orphelin(oo_id) -> bool:
    """#832 — Un OO sans pression ni enjeu direct (FCR) n'est plus rattaché à
    aucun plan."""
    from .models_enjeux import CorOoPression, ObjectifOperationnel

    return (ObjectifOperationnel.objects.filter(pk=oo_id, id_enjeu__isnull=True).exists()
            and not CorOoPression.objects.filter(id_oo_id=oo_id).exists())


@receiver(post_delete, sender='plans.CorOoPression')
def delete_orphaned_objectif_operationnel(sender, instance, **kwargs):
    """#832 — Supprime l'OO qui n'est plus rattaché à aucune pression ni enjeu.

    L'OO tient à ses pressions par une table de liaison : supprimer une
    pression, un facteur, un enjeu ou un plan n'effaçait que les liaisons et
    laissait l'OO et tout son sous-arbre (RA, indicateurs, actions…) sans
    rattachement. Même mécanique que les facteurs ci-dessus. La garde du suivi
    (#829, `suivi_porte`) compte ces OO dans ce qu'une suppression emporte.
    """
    from django.db.models import QuerySet

    from .models_enjeux import ObjectifOperationnel

    origin = kwargs.get('origin')
    origin_model = origin.model if isinstance(origin, QuerySet) else type(origin)
    if origin_model is ObjectifOperationnel:
        return  # l'OO lui-même part : ses liaisons avec lui
    if instance.id_oo_id is None or not oo_orphelin(instance.id_oo_id):
        return
    from .suivi_porte import reattacher_partages

    oo = ObjectifOperationnel.objects.filter(pk=instance.id_oo_id).first()
    if oo is None:
        return
    logger.debug("Suppression de l'OO orphelin %s (plus aucune pression)", oo.pk)
    reattacher_partages(oo)  # un RA partagé reste sous son autre objectif
    oo.delete()


@receiver(post_delete, sender='plans.CorOperationMetrique')
def supprimer_indicateurs_reponse_de_l_action(sender, instance, **kwargs):
    """#970 — Un indicateur de réponse part avec sa dernière action.

    Il tient à l'action par sa métrique : supprimer l'action n'effaçait que la
    liaison, et l'indicateur restait en base, sans action, invisible. Seule la
    suppression d'une action est concernée (``origin``) : délier une action
    d'une métrique (#964) ou supprimer la métrique ne passe pas par ici. La
    garde du suivi (`suivi_porte`) compte ces indicateurs dans ce que la
    suppression de l'action emporte.
    """
    from django.db.models import QuerySet

    from .indicateurs_reponse import sans_action
    from .models_indicateurs import Metrique
    from .models_operations import Operation

    origin = kwargs.get('origin')
    origin_model = origin.model if isinstance(origin, QuerySet) else type(origin)
    if origin_model is not Operation:
        return
    indicateur_id = (Metrique.objects.filter(pk=instance.id_metrique_id)
                     .values_list('id_indicateur_id', flat=True).first())
    if indicateur_id is None:
        return
    for indicateur in sans_action(ids=[indicateur_id]):
        logger.debug("Suppression de l'indicateur de réponse %s avec sa dernière action",
                     indicateur.pk)
        indicateur.delete()


@receiver(post_save, sender='plans.CorRolePlan')
def rattacher_organisme_du_redacteur_membre(sender, instance, created, **kwargs):
    """#714 — un rédacteur externe rattaché au plan rend son organisme rédacteur."""
    if kwargs.get('raw'):
        return
    from .redacteurs import rattacher_organisme_redacteur

    rattacher_organisme_redacteur(instance.plan_de_gestion, instance.id_role)


def rattacher_organisme_du_redacteur_referent(sender, instance, action, pk_set, reverse, **kwargs):
    """#714 — même règle pour le M2M ``PlanGestion.referents``."""
    if action != 'post_add' or not pk_set:
        return
    from apps.users.models import Role

    from .models import PlanGestion
    from .redacteurs import rattacher_organisme_redacteur

    if reverse:
        # ``role.plans_referents.add(plan)`` : instance = utilisateur
        for plan in PlanGestion.objects.filter(pk__in=pk_set):
            rattacher_organisme_redacteur(plan, instance)
    else:
        for user in Role.objects.filter(pk__in=pk_set, role_level='redacteur'):
            rattacher_organisme_redacteur(instance, user)


def aligner_membres_sur_referents(sender, instance, action, pk_set, reverse, **kwargs):
    """#789 — un référent du plan a toujours sa ligne ``CorRolePlan(referent=True)``.

    Le retrait d'un utilisateur du plan (``remove_member``) et la liste
    « Utilisateurs du plan » lisent ``CorRolePlan`` ; plusieurs chemins (créateur,
    formulaire, duplications) n'écrivaient que ``PlanGestion.referents``. Les
    écritures passent par ``update()`` : pas de ``post_save``, donc pas d'aller-retour
    avec ``aligner_referents_sur_membre``.
    """
    from .models import CorRolePlan

    if action == 'pre_clear':
        lignes = (CorRolePlan.objects.filter(id_role=instance) if reverse
                  else CorRolePlan.objects.filter(plan_de_gestion=instance))
        lignes.update(referent=False)
        return
    if action not in ('post_add', 'post_remove') or not pk_set:
        return
    paires = ([(instance.pk, pk) for pk in pk_set] if not reverse
              else [(pk, instance.pk) for pk in pk_set])
    for plan_id, role_id in paires:
        lignes = CorRolePlan.objects.filter(plan_de_gestion_id=plan_id, id_role_id=role_id)
        if action == 'post_add':
            if not lignes.update(referent=True):
                CorRolePlan.objects.bulk_create(
                    [CorRolePlan(plan_de_gestion_id=plan_id, id_role_id=role_id, referent=True)],
                    ignore_conflicts=True,
                )
        else:
            # Retirer le rôle de référent garde l'utilisateur comme membre.
            lignes.update(referent=False)


@receiver(post_save, sender='plans.CorRolePlan')
def aligner_referents_sur_membre(sender, instance, **kwargs):
    """#789 — sens inverse : la ligne membre fait foi pour la relation ``referents``."""
    if kwargs.get('raw'):
        return
    plan = instance.plan_de_gestion
    present = plan.referents.filter(pk=instance.id_role_id).exists()
    if instance.referent and not present:
        plan.referents.add(instance.id_role_id)
    elif not instance.referent and present:
        plan.referents.remove(instance.id_role_id)


@receiver(post_delete, sender='plans.CorRolePlan')
def retirer_referent_avec_membre(sender, instance, **kwargs):
    """#789 — supprimer la ligne membre retire aussi le rôle de référent."""
    from django.db.models import QuerySet

    from apps.users.models import Role

    from .models import PlanGestion

    # Plan ou utilisateur supprimé : Django efface déjà la table de liaison.
    origin = kwargs.get('origin')
    origin_model = origin.model if isinstance(origin, QuerySet) else type(origin)
    if origin_model in (PlanGestion, Role):
        return
    PlanGestion.referents.through.objects.filter(
        plangestion_id=instance.plan_de_gestion_id, role_id=instance.id_role_id,
    ).delete()


def _connecter_referents():
    from .models import PlanGestion

    m2m_changed.connect(
        rattacher_organisme_du_redacteur_referent,
        sender=PlanGestion.referents.through,
        dispatch_uid='plans_rattacher_organisme_redacteur_referent',
    )
    m2m_changed.connect(
        aligner_membres_sur_referents,
        sender=PlanGestion.referents.through,
        dispatch_uid='plans_aligner_membres_sur_referents',
    )


_connecter_referents()


@receiver(post_delete, sender='plans.CorPgFichier')
@receiver(post_delete, sender='plans.CorEnjeuFichier')
def supprimer_fichier_du_document(sender, instance, **kwargs):
    """#833 — Supprimer un document (ou l'enjeu, le plan qui le porte) supprime
    son fichier, une fois la transaction validée : jamais si elle est annulée,
    ni s'il est encore désigné par une autre ligne (`fichiers_documents`)."""
    from .fichiers_documents import supprimer_apres_commit
    supprimer_apres_commit(instance.chemin_fichier)


# #835 — Élément suivi par le journal d'un passage de référentiel (objet_id,
# sans clé étrangère) : sa suppression clôt ses lignes « à actualiser », qui
# sortent du bandeau au lieu d'y rester sans pouvoir être soldées.
CIBLES_DU_JOURNAL = {
    'CorEnjeuTaxon': 'enjeu_taxon',
    'CorResponsabiliteTaxon': 'responsabilite_taxon',
    'CorEnjeuHabitat': 'enjeu_habitat',
    'CorResponsabiliteHabitat': 'responsabilite_habitat',
    'Pression': 'pression',
    'SuiviInventaire': 'suivi_habitat',
}


def clore_lignes_du_journal(sender, instance, **kwargs):
    from .models_referentiel import PassageReferentielObjet

    PassageReferentielObjet.objects.filter(
        cible=CIBLES_DU_JOURNAL[sender.__name__], objet_id=instance.pk,
        statut=PassageReferentielObjet.STATUT_A_ACTUALISER,
    ).update(statut=PassageReferentielObjet.STATUT_RETIRE)


for _modele in CIBLES_DU_JOURNAL:
    post_delete.connect(clore_lignes_du_journal, sender=f'plans.{_modele}',
                        dispatch_uid=f'clore_lignes_du_journal_{_modele}')


def actions_propres_au_plan(plan_id):
    """#941 — Actions de ``plan_id`` qu'aucun autre plan ne porte."""
    from .access import OPERATION_TO_PG_PATHS
    from .models_operations import Operation

    actions, partagees = set(), set()
    for path in OPERATION_TO_PG_PATHS:
        ids = set(Operation.objects.filter(**{path: plan_id}).values_list('pk', flat=True))
        actions |= ids
    if not actions:
        return set()
    for path in OPERATION_TO_PG_PATHS:
        for pk, autre in Operation.objects.filter(pk__in=actions).values_list('pk', path):
            if autre is not None and autre != plan_id:
                partagees.add(pk)
    return actions - partagees


@receiver(pre_delete, sender='plans.PlanGestion')
def supprimer_les_actions_du_plan(sender, instance, **kwargs):
    """#941 — Une action tient à son plan par ses métriques (plusieurs-à-
    plusieurs) : la cascade du plan n'emporte que la liaison, et l'action
    restait en base, invisible, avec sa programmation, ses postes et son
    suivi. Elles partent avec le plan, sauf celles qu'un autre plan porte."""
    from .models_operations import Operation

    ids = actions_propres_au_plan(instance.pk)
    if ids:
        Operation.objects.filter(pk__in=ids).delete()
