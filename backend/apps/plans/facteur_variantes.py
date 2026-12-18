"""#953 — Un facteur d'influence lié à plusieurs enjeux, aux pressions propres
à certains d'entre eux.

Pour l'utilisateur, c'est UN facteur : même intitulé, même description, présent
sous plusieurs enjeux, avec des pressions qui peuvent différer d'un enjeu à
l'autre. En base, un facteur ne porte qu'un jeu de pressions (les siennes et
celles qui lui sont liées, #932), le même sous tous ses enjeux (#552). Un
facteur dont les pressions diffèrent est donc porté par plusieurs **lignes** du
même ``FacteurInfluence.groupe`` : une ligne par jeu de pressions, les pressions
communes étant liées d'une ligne à l'autre (une seule pression, jamais de copie).

Aucun parcours de l'arborescence ne change : chaque enjeu voit sa ligne, comme
un facteur ordinaire. Les invariants tenus ici :

- les lignes d'un groupe ont le même intitulé et la même description
  (:func:`propager`) ;
- un enjeu ne porte qu'une ligne d'un groupe ;
- deux lignes d'un groupe n'ont jamais le même jeu de pressions
  (:func:`fusionner`) : cocher à nouveau tous les enjeux revient à une ligne.

Un facteur qui n'est lié qu'à un jeu de pressions reste une ligne seule dans son
groupe : rien ne change pour lui.
"""
import uuid

from django.db import transaction
from django.db.models import Max

from .models_enjeux import CorFacteurEnjeu, CorPressionFacteur, FacteurInfluence, Pression

# Ce que les lignes d'un même facteur ont en commun.
CHAMPS_COMMUNS = ('libelle', 'description')


class RepartitionRefusee(ValueError):
    """Demande incohérente (enjeu étranger au facteur, aucune place restante…) :
    le message est destiné à l'utilisateur."""


def variantes(facteur):
    """Les lignes du même facteur, celle-ci comprise."""
    return list(FacteurInfluence.objects.filter(groupe=facteur.groupe).order_by('pk'))


def enjeu_ids(facteur):
    """Enjeux de cette seule ligne."""
    return set(CorFacteurEnjeu.objects.filter(
        id_facteur_influence=facteur).values_list('id_enjeu_id', flat=True))


def nb_facteurs(pression):
    """Nombre de facteurs d'influence qui portent la pression, au sens de
    l'utilisateur : les lignes d'un même groupe n'en font qu'un. Une pression
    commune à deux enjeux d'un même facteur n'est pas un « élément lié ».

    Préchargement : ``cor_facteurs__id_facteur_influence``.
    """
    groupes = {pression.id_facteur_influence.groupe}
    groupes.update(c.id_facteur_influence.groupe for c in pression.cor_facteurs.all())
    return len(groupes)


def enjeu_ids_du_groupe(facteur):
    """Enjeux sous lesquels le facteur apparaît, toutes lignes confondues."""
    return set(CorFacteurEnjeu.objects.filter(
        id_facteur_influence__groupe=facteur.groupe).values_list('id_enjeu_id', flat=True))


def ligne_sous(facteur, enjeu_id):
    """La ligne du facteur affichée sous cet enjeu, ou ``None``."""
    return FacteurInfluence.objects.filter(
        groupe=facteur.groupe, enjeux__pk=enjeu_id).first()


def pressions_ordonnees(facteur):
    """``[(id_pression, ordre)]`` des pressions d'une ligne (les siennes et
    celles qui lui sont liées), dans l'ordre d'affichage."""
    lignes = list(Pression.objects.filter(
        id_facteur_influence=facteur).values_list('pk', 'ordre'))
    lignes += list(CorPressionFacteur.objects.filter(
        id_facteur_influence=facteur).values_list('id_pression_id', 'ordre'))
    return sorted(lignes, key=lambda ligne: (ligne[1], ligne[0]))


def _pression_ids(facteur):
    return {pk for pk, _ordre in pressions_ordonnees(facteur)}


def _poser(pression, facteur, ordre=None):
    """La pression apparaît sous cette ligne (liée, si ce n'est pas la sienne)."""
    if pression.id_facteur_influence_id == facteur.pk:
        return
    if ordre is None:
        ordre = max([o for _pk, o in pressions_ordonnees(facteur)], default=-1) + 1
    CorPressionFacteur.objects.get_or_create(
        id_pression=pression, id_facteur_influence=facteur, defaults={'ordre': ordre})


def retirer(pression, facteur_id):
    """Retire la pression d'une ligne (#932). Si c'était son facteur d'origine,
    le premier de ses autres facteurs le devient. Rend ``False`` — sans rien
    changer — quand c'était son dernier facteur : à l'appelant de la supprimer."""
    liens = CorPressionFacteur.objects.filter(id_pression=pression).order_by('ordre', 'pk')
    if facteur_id != pression.id_facteur_influence_id:
        liens.filter(id_facteur_influence_id=facteur_id).delete()
        return True
    suivant = liens.first()
    if suivant is None:
        return False
    pression.id_facteur_influence_id = suivant.id_facteur_influence_id
    pression.ordre = suivant.ordre
    suivant.delete()
    pression.save(update_fields=['id_facteur_influence', 'ordre'])
    return True


def _separer(facteur, enjeux, user, *, sans_pression=None, groupe=None):
    """Nouvelle ligne pour ``enjeux`` (une partie de ceux de ``facteur``), avec
    les mêmes pressions, liées — sauf ``sans_pression``. Même groupe, à moins
    qu'un autre soit donné (facteur dupliqué, indépendant)."""
    from .services import PlanDuplicationService

    nouvelle = PlanDuplicationService._dup(facteur, user)
    if groupe is not None:
        nouvelle.groupe = groupe
    nouvelle.save()
    # La liaison change de ligne : l'ordre du facteur sous l'enjeu est gardé,
    # et aucune suppression ne déclenche le ménage des facteurs orphelins.
    CorFacteurEnjeu.objects.filter(
        id_facteur_influence=facteur, id_enjeu_id__in=enjeux,
    ).update(id_facteur_influence=nouvelle)
    CorPressionFacteur.objects.bulk_create([
        CorPressionFacteur(id_pression_id=pk, id_facteur_influence=nouvelle, ordre=ordre)
        for pk, ordre in pressions_ordonnees(facteur) if pk != sans_pression
    ])
    return nouvelle


def _absorber(garde, ligne):
    """``garde`` reprend les enjeux et les pressions de ``ligne``, qui disparaît."""
    presentes = _pression_ids(garde)
    for pression in Pression.objects.filter(
            pk__in=[pk for pk, _o in pressions_ordonnees(ligne) if pk not in presentes]):
        _poser(pression, garde)
    CorFacteurEnjeu.objects.filter(id_facteur_influence=ligne).update(id_facteur_influence=garde)
    # Les pressions dont ``ligne`` était le facteur d'origine passent sous
    # ``garde``, qui les portait déjà par un lien : aucune ne part en cascade.
    for pression in Pression.objects.filter(id_facteur_influence=ligne):
        lien = CorPressionFacteur.objects.get(id_pression=pression, id_facteur_influence=garde)
        pression.id_facteur_influence = garde
        pression.ordre = lien.ordre
        lien.delete()
        pression.save(update_fields=['id_facteur_influence', 'ordre'])
    ligne.delete()


def fusionner(groupe):
    """Les lignes d'un groupe qui portent les mêmes pressions n'en font qu'une."""
    gardees = {}
    for ligne in FacteurInfluence.objects.filter(groupe=groupe).order_by('pk'):
        cle = frozenset(_pression_ids(ligne))
        if cle in gardees:
            _absorber(gardees[cle], ligne)
        else:
            gardees[cle] = ligne


@transaction.atomic
def reunir(lignes):
    """Import d'un classeur : des lignes créées séparément forment un même
    facteur. Elles prennent le groupe, l'intitulé et la description de la
    première ; deux lignes aux mêmes pressions n'en font qu'une."""
    garde, *autres = lignes
    for ligne in autres:
        ligne.groupe = garde.groupe
        for champ in CHAMPS_COMMUNS:
            setattr(ligne, champ, getattr(garde, champ))
        ligne.save(update_fields=['groupe', *CHAMPS_COMMUNS])
    fusionner(garde.groupe)


@transaction.atomic
def regrouper(facteur):
    """Ramène le facteur à une seule ligne, sous tous ses enjeux et avec toutes
    ses pressions : c'est elle qu'on supprime pour supprimer le facteur partout,
    avec les garde-fous d'une suppression ordinaire (suivi emporté, #829)."""
    garde, *autres = variantes(facteur)
    for ligne in autres:
        _absorber(garde, ligne)
    return garde


@transaction.atomic
def repartir(pression, facteur, enjeux, user):
    """La pression apparaît sous ``enjeux`` exactement, parmi ceux du facteur
    (toutes lignes du groupe). Les lignes se séparent ou se rejoignent au
    besoin ; la pression reste la même partout, avec son sous-arbre."""
    voulus = {int(e) for e in enjeux}
    if not voulus <= enjeu_ids_du_groupe(facteur):
        raise RepartitionRefusee(
            "Une pression ne se répartit qu'entre les enjeux de son facteur d'influence.")
    lignes = variantes(facteur)
    if not voulus:
        du_groupe = {ligne.pk for ligne in lignes}
        ailleurs = {pression.id_facteur_influence_id, *CorPressionFacteur.objects.filter(
            id_pression=pression).values_list('id_facteur_influence_id', flat=True)} - du_groupe
        if not ailleurs:
            raise RepartitionRefusee(
                "Cochez au moins un enjeu : pour retirer la pression de tous, supprimez-la.")

    a_retirer = []
    for ligne in lignes:
        siens = enjeu_ids(ligne)
        gardes = siens & voulus
        presente = pression.pk in _pression_ids(ligne)
        if gardes == siens:
            if not presente:
                _poser(pression, ligne)
        elif not gardes:
            if presente:
                a_retirer.append(ligne.pk)
        elif presente:
            # Sous une partie de ses enjeux seulement : les autres passent sur
            # une ligne sans cette pression.
            _separer(ligne, siens - gardes, user, sans_pression=pression.pk)
        else:
            _poser(pression, _separer(ligne, gardes, user))
    # Les retraits après les ajouts : la pression garde toujours un facteur.
    for facteur_id in a_retirer:
        retirer(pression, facteur_id)
    fusionner(facteur.groupe)
    pression.id_utilisateur_maj = user
    pression.save(update_fields=['id_utilisateur_maj', 'date_maj'])
    return pression


@transaction.atomic
def lier_a_un_enjeu(facteur, enjeu, user, pression_ids=None):
    """#552 — Le facteur apparaît aussi sous ``enjeu``. #953 — avec toutes ses
    pressions (``pression_ids`` absent : même ligne), ou avec celles choisies
    parmi les pressions du facteur. Rend la ligne affichée sous cet enjeu."""
    if enjeu.pk in enjeu_ids(facteur) and pression_ids is None:
        return facteur
    if enjeu.pk in enjeu_ids_du_groupe(facteur):
        raise RepartitionRefusee("Ce facteur d'influence est déjà présent sous cet enjeu.")
    dernier = CorFacteurEnjeu.objects.filter(id_enjeu=enjeu).aggregate(m=Max('ordre'))['m']
    ordre = 0 if dernier is None else dernier + 1
    if pression_ids is None:
        CorFacteurEnjeu.objects.create(id_facteur_influence=facteur, id_enjeu=enjeu, ordre=ordre)
        return facteur

    choisies = {int(pk) for pk in pression_ids}
    # Les pressions du facteur, toutes lignes confondues, celles de la ligne
    # d'où part le geste en premier (leur ordre fait foi).
    connues = {}
    for ligne in [facteur] + [v for v in variantes(facteur) if v.pk != facteur.pk]:
        for pk, _ordre in pressions_ordonnees(ligne):
            connues.setdefault(pk, len(connues))
    if not choisies <= set(connues):
        raise RepartitionRefusee("Seules les pressions de ce facteur d'influence peuvent le suivre.")

    from .services import PlanDuplicationService

    nouvelle = PlanDuplicationService._dup(facteur, user)
    nouvelle.save()
    CorFacteurEnjeu.objects.create(id_facteur_influence=nouvelle, id_enjeu=enjeu, ordre=ordre)
    CorPressionFacteur.objects.bulk_create([
        CorPressionFacteur(id_pression_id=pk, id_facteur_influence=nouvelle, ordre=rang)
        for rang, pk in enumerate(sorted(choisies, key=connues.get))
    ])
    fusionner(facteur.groupe)
    return ligne_sous(facteur, enjeu.pk)


@transaction.atomic
def propager(facteur):
    """Les autres lignes du facteur prennent son intitulé et sa description."""
    for ligne in FacteurInfluence.objects.filter(groupe=facteur.groupe).exclude(pk=facteur.pk):
        if all(getattr(ligne, champ) == getattr(facteur, champ) for champ in CHAMPS_COMMUNS):
            continue
        for champ in CHAMPS_COMMUNS:
            setattr(ligne, champ, getattr(facteur, champ))
        ligne.id_utilisateur_maj = facteur.id_utilisateur_maj
        ligne.save(update_fields=[*CHAMPS_COMMUNS, 'id_utilisateur_maj', 'date_maj'])


@transaction.atomic
def detacher(facteur, enjeu_id, user, **champs):
    """« Dupliquer pour cet enjeu » : sous ``enjeu_id``, le facteur devient un
    autre facteur (autre groupe), modifiable sans toucher aux autres enjeux.
    Ses pressions restent les mêmes, liées. ``champs`` : ce qui change sur le
    facteur dupliqué (intitulé, description)."""
    ligne = ligne_sous(facteur, int(enjeu_id))
    if ligne is None:
        raise RepartitionRefusee("Ce facteur d'influence n'est pas présent sous cet enjeu.")
    groupe = uuid.uuid4()
    if enjeu_ids(ligne) == {int(enjeu_id)}:
        ligne.groupe = groupe
    else:
        ligne = _separer(ligne, {int(enjeu_id)}, user, groupe=groupe)
    for champ in CHAMPS_COMMUNS:
        if champ in champs:
            setattr(ligne, champ, champs[champ])
    ligne.id_utilisateur_maj = user
    ligne.save()
    return ligne
