"""
Lecture d'exploration des écrans réels d'un plan (#683).

L'exploration des données ouvrait un résultat sur une **fiche publique**
distincte des écrans du plan. Les utilisateurs veulent arriver sur ce qu'ils
connaissent : la page du plan, son arborescence, sa fiche action. Pour un plan
validé — le seul explorable — ces écrans doivent donc s'ouvrir à tout
utilisateur connecté, **mais sans les données sensibles** : mesures,
réalisations, budget, RH, personnes (les documents sortent par leur adresse
publique depuis #747). C'est le même périmètre que la
fiche publique (cf. ``apps/search/serializers_fiche.py``), servi cette fois
par l'API normale.

Le mécanisme tient dans :class:`LectureExplorationMixin`, à poser sur un
ViewSet de **structure** :

1. pour les seules actions listées dans ``actions_exploration`` (lecture d'un
   objet, lecture « par parent »), le périmètre de lecture s'élargit aux plans
   validés (:func:`apps.plans.access.q_exploration`) ;
2. l'action **ancre** la réponse sur un plan (:meth:`ancrer`, automatique pour
   ``retrieve``) ;
3. si le lecteur ne voit ce plan *que* par l'exploration, la réponse est
   **élaguée** de ses clés sensibles avant d'être rendue
   (:func:`elaguer`), et porte ``acces_exploration: true``.

L'élagage se fait sur la réponse rendue et non sérialiseur par sérialiseur :
les données sensibles sont imbriquées profondément (un enjeu → ses indicateurs
→ leurs métriques → leurs mesures ; une action → ses années → leur budget et
leurs réalisations) et une trentaine de sérialiseurs portent `createur_nom`.
En nommer la liste **une fois**, ici, est ce qui rend le cloisonnement
vérifiable — c'est l'approche de ``TestFichePubliqueCloisonnement``.

Les listes « à plat » (``list``) ne sont **pas** ouvertes à l'exploration :
elles mêlent des plans de périmètres différents et servent les écrans de
gestion. Les ViewSets de suivi (mesures, réalisations, postes, bilan…) ne
portent pas ce mixin et gardent leur périmètre strict. Les écritures restent
soumises à ``IsReferentOrReadOnly`` et ``CanModifyOnlyDraftPlan``.
"""

from rest_framework.permissions import SAFE_METHODS

from .access import lecture_exploration, user_can_access_suivi
from .models import PlanGestion

#: Clés retirées d'une réponse servie à un lecteur d'exploration, où qu'elles
#: soient dans l'arbre. Chaque entrée nomme ce qu'elle protège.
CLES_SENSIBLES = frozenset({
    # Personnes
    'createur_nom', 'id_utilisateur_ajout', 'id_utilisateur_maj',
    'utilisateur_ajout', 'utilisateur_maj',
    'referents', 'membres', 'referents_ids',
    'redacteur_nom', 'redacteurs', 'relecteurs', 'autres_contributeurs',
    # Commentaires internes. Les documents sortent depuis #747 (titre, type,
    # adresse publique) — mais ni leur auteur, ni leur chemin sur le serveur,
    # ni leur date de dépôt.
    'commentaire', 'auteur', 'chemin_fichier', 'date_upload',
    # #126 — Champs additionnels : informations de gestion propres à la
    # structure (identifiant dans sa GED…), jamais vers un autre organisme.
    'champs_additionnels', 'champs_additionnels_affiches',
    # Mesures et évaluations d'indicateurs
    'mesures', 'nb_mesures', 'score_overrides', 'global_score_override',
    'annual_mesures',
    # Programmation, budget, RH, financement
    'operation_annees', 'nb_operation_annees', 'finances', 'nb_finances',
    # Programmation globale (#735) : budget, temps et coûts par organisme de
    # la période — tests/integrite/test_canari.py le vérifie par la valeur.
    'operation_annee_globale',
    'financeurs', 'financeurs_bilan', 'ventilation_mode', 'declinaison_par_poste',
    'declinaison_par_type_cout', 'cout_salarial_auto',
    'rh_lignes', 'organismes_annee',
    # Charge de travail d'un cycle de protocole : du RH (exclue de la fiche
    # publique, serializers_fiche.py).
    'nb_etp_cycle',
    # Coût annuel d'un suivi (module Inventaires) : un budget. Il ne sort pas
    # aujourd'hui (absent des écrans publiés) ; nommé avant que les suivis ne
    # soient indexés pour le hub (21-federation.md § Évolutions prévues).
    'prix_indicatif',
    # Réalisations
    'realisation', 'realisations',
    'niveau_realisation_global_mnemonique', 'niveau_realisation_global_label',
    'niveau_realisation_global_manuel', 'niveau_realisation_global_commentaire',
    # Réglages du suivi (#741, #752)
    'declinaison_par_type_cout_realise', 'cout_salarial_auto_realise',
    'declinaison_par_poste_realise',
})

CLE_ACCES = 'acces_exploration'


#: Ce qu'un utilisateur lié au plan mais sans accès aux suivis ne lit pas.
CLES_DU_SUIVI = frozenset({
    'realisation', 'realisations', 'financeurs_bilan',
    'niveau_realisation_global_mnemonique', 'niveau_realisation_global_label',
    'niveau_realisation_global_manuel', 'niveau_realisation_global_commentaire',
    'declinaison_par_type_cout_realise', 'cout_salarial_auto_realise',
    'declinaison_par_poste_realise', 'mesures', 'annual_mesures',
})


def elaguer(donnees, cles=CLES_SENSIBLES):
    """Retire récursivement les clés ``cles`` d'une structure JSON-like."""
    if isinstance(donnees, dict):
        return {
            cle: elaguer(valeur, cles)
            for cle, valeur in donnees.items()
            if cle not in cles
        }
    if isinstance(donnees, list):
        return [elaguer(element, cles) for element in donnees]
    return donnees


def plan_de(objet):
    """Le plan auquel un objet de l'arborescence se rattache."""
    if isinstance(objet, PlanGestion):
        return objet
    getter = getattr(objet, 'get_plan_de_gestion', None)
    return getter() if getter else None


class LectureExplorationMixin:
    """
    Élargit la lecture d'un ViewSet de structure aux plans validés (#683), et
    élague la réponse quand le lecteur n'est là que par l'exploration.

    ``actions_exploration`` : noms des actions concernées. ``retrieve`` s'ancre
    seul (via ``get_object``) ; une action « par parent » appelle
    ``self.ancrer(parent)`` après l'avoir résolu.
    """

    actions_exploration = ('retrieve',)

    def lecture_exploration(self):
        """Vrai si cette requête peut bénéficier du périmètre d'exploration."""
        return (
            self.request.method in SAFE_METHODS
            and getattr(self, 'action', None) in self.actions_exploration
        )

    def ancrer(self, objet):
        """Désigne le plan sur lequel la réponse porte."""
        self._plan_ancre = plan_de(objet)

    def get_object(self):
        objet = super().get_object()
        if self.lecture_exploration():
            self.ancrer(objet)
        return objet

    def _elaguer_liste_du_suivi(self, request, response):
        """Une liste couvre plusieurs plans : on retire les clés du suivi des
        éléments dont le plan n'ouvre pas ses suivis au lecteur (rédacteur
        externe, membre de l'organisme non rattaché). Sans cela, la liste des
        actions donnait leur niveau de réalisation à qui ne lit pas le suivi."""
        from .access import has_global_plan_access, scope_suivi_by_plan
        chemins = getattr(self, '_PG_PATHS', None)
        if (chemins is None or request.method not in SAFE_METHODS
                or getattr(self, 'action', None) != 'list'
                or not 200 <= response.status_code < 300 or response.data is None
                or has_global_plan_access(request.user)):
            return response
        elements = response.data.get('results') if isinstance(response.data, dict) else response.data
        if not isinstance(elements, list) or not elements:
            return response
        modele = self.get_queryset().model
        cle = modele._meta.pk.attname
        pks = [e.get(cle) for e in elements if isinstance(e, dict) and e.get(cle) is not None]
        permis = set(scope_suivi_by_plan(
            modele.objects.filter(pk__in=pks), request.user, chemins, lecture=True,
        ).values_list('pk', flat=True))
        elagues = [e if not isinstance(e, dict) or e.get(cle) in permis else elaguer(e, CLES_DU_SUIVI)
                   for e in elements]
        if isinstance(response.data, dict):
            response.data['results'] = elagues
        else:
            response.data = elagues
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response = self._elaguer_liste_du_suivi(request, response)
        plan = getattr(self, '_plan_ancre', None)
        if (
            plan is None
            or not self.lecture_exploration()
            or not 200 <= response.status_code < 300
            or response.data is None
        ):
            return response
        exploration = lecture_exploration(request.user, plan)
        if exploration:
            response.data = elaguer(response.data)
        elif not user_can_access_suivi(request.user, plan, lecture=True):
            # Lié au plan sans accès aux suivis (#740) — rédacteur externe
            # (#700), membre de l'organisme non rattaché : le contenu, oui ;
            # les réalisations imbriquées dans les actions, non.
            response.data = elaguer(response.data, CLES_DU_SUIVI)
        if isinstance(response.data, dict):
            # Dit au client dans quel mode il lit : c'est lui qui masque les
            # entrées (suivis, exports, fichiers…) dont l'API ne répondrait
            # de toute façon pas.
            response.data[CLE_ACCES] = exploration
        return response
