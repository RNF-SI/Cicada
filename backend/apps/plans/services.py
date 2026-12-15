"""
Service de duplication de Plans de Gestion.
"""
import copy
import logging
import uuid

from django.db import transaction
from django.utils.text import slugify

from apps.core import champs_additionnels
from apps.core.services import ActivityService

logger = logging.getLogger(__name__)


class PlanDuplicationService:
    """
    Service pour dupliquer un plan de gestion avec ses éléments configurables.

    Usage:
        new_plan = PlanDuplicationService.duplicate_plan(
            source_plan=plan,
            user=request.user,
            copy_sites=True,
            copy_referents=True,
            copy_fichiers=False,
            copy_enjeux=True,
            copy_sub_elements=True,
        )
    """

    @staticmethod
    def verrouiller_parent(source_plan):
        """#838 — Un seul brouillon enfant par plan : le contrôle se fait sous
        verrou du plan parent, dans la transaction de création. Deux demandes
        simultanées (double clic) se succèdent ; la seconde voit le brouillon
        de la première et est refusée (au lieu d'un 500 sur l'unicité du nom)."""
        from rest_framework.exceptions import ValidationError
        from .models import PlanGestion

        PlanGestion.objects.select_for_update().filter(pk=source_plan.pk).exists()
        if PlanGestion.objects.filter(plan_parent=source_plan, statut='draft').exists():
            raise ValidationError({'error': "Un brouillon est déjà en cours sur ce plan. Validez ou "
                                            "supprimez le brouillon existant avant d'en créer un nouveau."})

    @staticmethod
    @transaction.atomic
    def duplicate_plan(
        source_plan,
        user,
        copy_sites=True,
        copy_referents=True,
        copy_fichiers=False,
        copy_enjeux=True,
        copy_sub_elements=True,
    ):
        """
        Duplique un plan de gestion avec ses relations configurables.

        Args:
            source_plan: PlanGestion source à dupliquer
            user: Utilisateur effectuant la duplication
            copy_sites: Copier les associations site-plan
            copy_referents: Copier les référents
            copy_fichiers: Copier les fichiers (métadonnées + fichiers physiques)
            copy_enjeux: Copier les enjeux/FCR et leurs M2M
            copy_sub_elements: Copier la hiérarchie sous les enjeux
                (facteurs, pressions, OLT, OO, etc.) - nécessite copy_enjeux=True

        Returns:
            PlanGestion: Le nouveau plan créé
        """
        from .models import PlanGestion, CorSitePg, CorPgFichier, CorRolePlan
        from .models_enjeux import (
            Enjeu, FacteurInfluence, Pression,
            ObjectifLongTerme, NiveauExigence,
            ObjectifOperationnel, ResultatAttendu,
            CorEnjeuTaxon, CorEnjeuHabitat, CorEnjeuGeologie,
        )
        from .models_indicateurs import (
            Indicateur, Metrique,
            CorIndicateurGeologie,
        )

        PlanDuplicationService.verrouiller_parent(source_plan)

        # If sub_elements requested without enjeux, ignore
        if copy_sub_elements and not copy_enjeux:
            copy_sub_elements = False

        # 1. Generate unique name
        new_name = PlanDuplicationService._generate_unique_name(
            source_plan.nom, PlanGestion
        )

        # 2. Copy plan (linked as new version via plan_parent).
        # #377 — copie TOUTES les métadonnées (dont les validations
        # administratives CSRPN), sauf le statut (repart en draft).
        source_id = source_plan.id_pg
        new_plan = PlanDuplicationService.build_version_plan(
            source_plan, user,
            nom=new_name,
            version=source_plan.get_next_version(),
        )
        # Skip automatic activity signal - we'll log manually
        new_plan._skip_activity_signal = True
        new_plan.save()

        # 3. Copy sites
        if copy_sites:
            for cor_site in CorSitePg.objects.filter(
                plan_de_gestion_id=source_id
            ):
                CorSitePg.objects.create(
                    site=cor_site.site,
                    plan_de_gestion=new_plan,
                    rang=cor_site.rang,
                    commentaire=cor_site.commentaire,
                )

        # 4. Copy referents
        if copy_referents:
            referents = list(
                PlanGestion.objects.get(pk=source_id).referents.all()
            )
            new_plan.referents.set(referents)

        # 5. Copy fichiers
        if copy_fichiers:
            PlanDuplicationService._copy_fichiers(
                source_id, new_plan, user
            )

        # 6. Copy enjeux + hierarchy (+ suivis & opérations si sous-éléments).
        # #377 — Une nouvelle version doit copier TOUT le contenu pour pouvoir
        # être éditée sans impacter les anciennes versions.
        if copy_enjeux:
            indicateur_map, metrique_map = PlanDuplicationService._copy_enjeux(
                source_id, new_plan, user, copy_sub_elements
            )
            if copy_sub_elements:
                # Postes d'abord : les lignes RH des opérations pointent
                # dessus et doivent être remappées vers les copies (#560).
                poste_map = PlanDuplicationService._copy_postes(
                    source_id, new_plan, user
                )
                PlanDuplicationService._copy_suivis_and_operations(
                    source_id, new_plan, user, indicateur_map, metrique_map,
                    poste_map,
                )

        # 7. Recalculate geometry
        if copy_sites:
            new_plan.update_geometrie()

        # 8. Auto-grant access: the duplicating user becomes referent of the new
        # plan (la ligne membre en fait un référent, #789). #736 — sauf super
        # admin et rédacteur principal, qui ont déjà tous les droits.
        from .access import has_global_plan_access
        if not has_global_plan_access(user):
            CorRolePlan.objects.get_or_create(
                id_role=user,
                plan_de_gestion=new_plan,
                defaults={'referent': True, 'commentaire': 'Créateur par duplication'},
            )

        # 9. Log activity manually
        ActivityService.log_plan_activity(
            plan=new_plan,
            action='create',
            actor=user,
            description=f'Plan de gestion "{new_plan.nom}" créé par duplication de "{source_plan.nom}"',
            metadata={
                'source_plan_id': source_id,
                'source_plan_nom': source_plan.nom,
                'duplication': True,
                'options': {
                    'copy_sites': copy_sites,
                    'copy_referents': copy_referents,
                    'copy_fichiers': copy_fichiers,
                    'copy_enjeux': copy_enjeux,
                    'copy_sub_elements': copy_sub_elements,
                }
            },
        )

        return new_plan

    @staticmethod
    def _generate_unique_name(original_name, model_class):
        """
        Generate a unique name for the duplicated plan.
        Pattern: [En cours d'élaboration] name, [En cours d'élaboration 2] name...
        Truncates original name if needed to stay under 255 chars.
        """
        prefix = "[En cours d'élaboration]"
        max_length = 255

        # Strip existing prefix if present (both old [COPIE] and new format)
        clean_name = original_name
        import re
        match = re.match(r'^\[(COPIE|En cours d\'élaboration)(?:\s+\d+)?\]\s*', clean_name)
        if match:
            clean_name = clean_name[match.end():]

        # Truncate name to leave room for prefix
        max_name_len = max_length - len(prefix) - 1  # -1 for space
        if len(clean_name) > max_name_len:
            clean_name = clean_name[:max_name_len]

        candidate = f"{prefix} {clean_name}"
        if not model_class.objects.filter(nom=candidate).exists():
            return candidate

        # Try incrementing
        counter = 2
        while True:
            prefix_n = f"[En cours d'élaboration {counter}]"
            max_name_len = max_length - len(prefix_n) - 1
            truncated = clean_name[:max_name_len] if len(clean_name) > max_name_len else clean_name
            candidate = f"{prefix_n} {truncated}"
            if not model_class.objects.filter(nom=candidate).exists():
                return candidate
            counter += 1
            if counter > 100:
                raise ValueError("Impossible de générer un nom unique après 100 tentatives")

    @staticmethod
    def _copy_fichiers(source_plan_id, new_plan, user):
        """Copy file metadata and physical files."""
        from .fichiers_documents import copier
        from .models import CorPgFichier

        for fichier in CorPgFichier.objects.filter(
            plan_de_gestion_id=source_plan_id
        ):
            old_path = fichier.chemin_fichier
            new_fichier = CorPgFichier(
                plan_de_gestion=new_plan,
                nom_fichier=fichier.nom_fichier,
                type_fichier=fichier.type_fichier,
                taille_fichier=fichier.taille_fichier,
                extension=fichier.extension,
                titre=fichier.titre,
                description=fichier.description,
                auteur=fichier.auteur,
                date_document=fichier.date_document,
                public=fichier.public,
                ordre_affichage=fichier.ordre_affichage,
                id_utilisateur_upload=user,
            )

            # #833 — source résolue comme au téléchargement (relative à
            # MEDIA_ROOT ou absolue), copie par le stockage : nom unique, deux
            # homonymes restent distincts. Une copie d'une transaction annulée
            # est ramassée par la tâche des orphelins.
            new_fichier.chemin_fichier = copier(
                old_path, f"plans/{new_plan.id_pg}", fichier.nom_fichier or f'document-{fichier.pk}')
            new_fichier.save()

    @staticmethod
    @transaction.atomic
    def copy_content(source_plan, new_plan, user):
        """Copie tout le contenu (enjeux + hiérarchie + suivis + opérations) d'un
        plan source vers un nouveau plan déjà créé (#377).

        Utilisé par les flux de création de version qui n'utilisent pas
        `duplicate_plan` (évaluation mi-parcours, rang suivant). Le nouveau plan
        devient pleinement éditable sans impact sur la version source.
        """
        source_id = getattr(source_plan, 'id_pg', source_plan)
        indicateur_map, metrique_map = PlanDuplicationService._copy_enjeux(
            source_id, new_plan, user, copy_sub_elements=True
        )
        # Les postes sont copiés AVANT les opérations : les lignes RH
        # prévisionnelles pointent dessus et doivent être remappées (#560).
        poste_map = PlanDuplicationService._copy_postes(
            source_id, new_plan, user
        )
        PlanDuplicationService._copy_suivis_and_operations(
            source_id, new_plan, user, indicateur_map, metrique_map, poste_map
        )

    @staticmethod
    @transaction.atomic
    def creer_version(source_plan, user, description=None, **overrides):
        """Crée un brouillon de version (prolongation, rang suivant, évaluation)
        avec ses sites, référents, membres et tout son contenu — **tout ou rien**
        (#830) : une copie interrompue laissait un brouillon enfant à moitié
        copié, et `has_draft_child()` refusait ensuite tout nouvel essai.
        """
        from .models import CorRolePlan, CorSitePg

        PlanDuplicationService.verrouiller_parent(source_plan)

        new_plan = PlanDuplicationService.build_version_plan(source_plan, user, **overrides)
        # #837 — une seule entrée d'historique, qui dit d'où vient la version
        # (le signal générique écrirait « Plan … créé » en plus).
        new_plan._skip_activity_signal = True
        new_plan.save()
        for cor_site in source_plan.sites.all():
            CorSitePg.objects.create(
                plan_de_gestion=new_plan, site=cor_site.site, rang=cor_site.rang)
        new_plan.referents.set(source_plan.referents.all())
        for membre in source_plan.membres.all():
            # Les référents copiés ci-dessus ont déjà leur ligne (signal #789).
            CorRolePlan.objects.get_or_create(
                id_role=membre.id_role, plan_de_gestion=new_plan,
                defaults={'referent': membre.referent})
        PlanDuplicationService.copy_content(source_plan, new_plan, user)
        new_plan.update_geometrie()
        new_plan._skip_activity_signal = False
        ActivityService.log_plan_activity(
            plan=new_plan, action='create', actor=user,
            description=description or f"Nouvelle version créée depuis « {source_plan.nom} »",
        )
        return new_plan

    @staticmethod
    def build_version_plan(source_plan, user, **overrides):
        """Construit (NON sauvegardé) un nouveau plan-version à partir d'un plan
        source.

        Copie TOUTES les métadonnées du plan de gestion — y compris les
        validations administratives CSRPN (`date_avis_csrpn`,
        `date_validation_comite`, `date_arrete_pref`, `numero_arrete_pref`,
        `validation_step`) — puis réinitialise les champs de contrôle et de
        cycle de vie. Le statut repart à `draft` ; ce qui désigne ce document-là
        (`uuid_plan`, champs additionnels « non repris ») n'est pas recopié.

        Les `overrides` fixent les champs propres au flux appelant (nom,
        version, id_type_document, rang, années…). #377 / copie des métadonnées.
        """
        new_plan = PlanDuplicationService._dup(
            source_plan, user,
            slug='',                 # régénéré à la sauvegarde
            # #645 — Identifiant propre. `_dup` recopie tous les champs
            # concrets, dont l'UUID : sans ce tirage, l'INSERT violerait
            # l'unicité — et, s'il passait, une GED tierce verrait la nouvelle
            # version écraser la précédente, les deux portant la même clé.
            uuid_plan=uuid.uuid4(),
            # #458 / #126 — Un champ additionnel « non repris » désigne UN
            # document (son identifiant dans la GED de la FCEN, par exemple) :
            # deux documents, deux identifiants. Le recopier ferait pointer la
            # nouvelle version sur la fiche GED de la précédente ; il reste à
            # saisir sur la nouvelle version.
            champs_additionnels=champs_additionnels.reprendre(
                'plan', source_plan.champs_additionnels),
            plan_parent=source_plan,
            statut='draft',          # métadonnée NON copiée
            geometrie=None,          # recalculée depuis les sites
            # Attributs de cycle de vie (non métadonnées) : repartent à zéro
            is_mi_parcours=False,
            en_revision=False,
            next_rang_plan=None,
            annees_extension=0,
        )
        for key, value in overrides.items():
            setattr(new_plan, key, value)
        return new_plan

    @staticmethod
    def _dup(old, user, **overrides):
        """Clone superficiel d'une instance (copy + pk=None).

        Réinitialise le PK (l'INSERT générera un nouvel id) et les champs
        d'audit utilisateur, puis applique les overrides (FK remappées, etc.).
        Les timestamps auto_now/auto_now_add sont régénérés à la sauvegarde.
        Retourne l'instance NON sauvegardée (le M2M et les enfants sont gérés
        par l'appelant). #377
        """
        new = copy.copy(old)
        new.pk = None
        # `copy.copy` est superficiel : sans cela `new._state` (et les caches de
        # relations) seraient PARTAGÉS avec `old` — muter l'état du clone
        # corromprait alors l'instance source (db=None → M2M cassés). On donne
        # donc au clone son propre état et on purge les caches hérités.
        new._state = copy.copy(old._state)
        new._state.adding = True
        new._state.db = None
        new._prefetched_objects_cache = {}
        if hasattr(new, '_state') and hasattr(new._state, 'fields_cache'):
            new._state.fields_cache = {}
        concrete = {f.name for f in old._meta.concrete_fields}
        if 'id_utilisateur_ajout' in concrete:
            new.id_utilisateur_ajout = user
        if 'id_utilisateur_maj' in concrete:
            new.id_utilisateur_maj = user
        # #803 — Une copie n'hérite pas du lien de l'original vers SA propre
        # origine : seule la copie d'une version la pose (override explicite).
        # Une action copiée dans le même plan (element_copy) part sans suivi.
        if 'origine' in concrete:
            new.origine = None
        if 'suivi_poursuivi_dans' in concrete:
            new.suivi_poursuivi_dans = None
        # Série d'un indicateur ou d'une métrique : la copie d'une version ou
        # d'un rang (origine posée) reste dans la série de l'original ; une copie
        # dans le plan (element_copy) est un autre indicateur, nouvelle série.
        if 'uuid_serie' in concrete and overrides.get('origine') is None:
            new.uuid_serie = uuid.uuid4()
        if 'uuid_suivi' in concrete:
            new.uuid_suivi = uuid.uuid4()
        for key, value in overrides.items():
            setattr(new, key, value)
        return new

    @staticmethod
    def _copy_enjeux(source_plan_id, new_plan, user, copy_sub_elements):
        """Copie les enjeux/FCR (+ liens taxon/habitat/géologie) et, si demandé,
        toute la hiérarchie : facteurs → pressions → OO → RA → indicateurs →
        métriques (+ blocs de score #247), et OLT → NE → indicateurs → métriques.

        Copie l'INTÉGRALITÉ des champs de chaque entité (#377). Les données
        empiriques (mesures, saisies annuelles) ne sont volontairement PAS
        copiées : elles appartiennent à la version d'origine.

        Retourne (indicateur_map, metrique_map) : mappings old_id → nouvelle
        instance, utilisés pour relier les opérations copiées.
        """
        from .models_enjeux import (
            Enjeu, FacteurInfluence, Pression,
            ObjectifLongTerme, NiveauExigence,
            ObjectifOperationnel, ResultatAttendu,
            CorEnjeuTaxon, CorEnjeuHabitat, CorEnjeuGeologie,
            CorFacteurEnjeu, CorOoEnjeu, CorPressionFacteur,
        )
        from .models_indicateurs import (
            Indicateur, Metrique, MetriqueScoreBlock,
            CorIndicateurGeologie, CorIndicateurNe, CorIndicateurRa,
        )
        from .models_enjeux import CorNeOlt, CorRaOo

        dup = PlanDuplicationService._dup
        indicateur_map = {}
        metrique_map = {}
        # #552 — Facteurs et OO peuvent être partagés entre plusieurs enjeux du
        # plan. Ces maps vivent donc HORS de la boucle enjeu (portée = plan) :
        # l'élément et son sous-arbre ne sont copiés qu'une fois, puis re-liés à
        # chaque nouvel enjeu. Sinon le partage se perdrait à la duplication
        # (N copies indépendantes au lieu d'un élément commun).
        #   - facteur partagé  → M2M `enjeux` (CorFacteurEnjeu)
        #   - OO partagé       → M2M `pressions`, un même OO pouvant être
        #     rattaché aux pressions de DEUX facteurs, donc de deux enjeux.
        facteur_map = {}
        groupe_map = {}  # #953 — ancien groupe de facteur → groupe de la copie
        pression_map = {}  # #932 — pour reposer les liens pression ↔ facteur
        oo_map = {}
        # #552 — ancien enjeu → nouvel enjeu, pour recopier l'ordre des OO
        # propre à chaque enjeu (CorOoEnjeu) une fois tous les OO créés.
        enjeu_map = {}
        # #942 — RA et niveaux d'exigence copiés, pour reposer les partages
        # #585 (un RA sous plusieurs OO, un indicateur sous plusieurs NE / RA).
        ra_map = {}
        ne_map = {}
        olt_map = {}  # #963 — pour reposer les NE partagés entre OLT

        def _copy_indicateur(old_ind, **parent_override):
            # #803 — `origine` relie la copie à l'original : le suivi (mesures,
            # scores) suit ainsi le plan d'une version à l'autre au même rang.
            new_ind = dup(old_ind, user, origine=old_ind, **parent_override)
            new_ind.save()
            indicateur_map[old_ind.id_indicateur] = new_ind

            for cor in CorIndicateurGeologie.objects.filter(id_indicateur=old_ind):
                CorIndicateurGeologie.objects.create(
                    id_indicateur=new_ind, id_inpg=cor.id_inpg, nom=cor.nom,
                )

            # Métriques + blocs de score complémentaires (#247)
            for old_met in Metrique.objects.filter(id_indicateur=old_ind):
                new_met = dup(old_met, user, id_indicateur=new_ind, origine=old_met)
                new_met.save()
                metrique_map[old_met.id_metrique] = new_met
                for blk in MetriqueScoreBlock.objects.filter(id_metrique=old_met):
                    new_blk = dup(blk, user, id_metrique=new_met)
                    new_blk.save()
            return new_ind

        def _copy_oo(old_oo):
            """Copie un OO une seule fois (#552), avec ses RA et leurs indicateurs.

            Le rattachement direct à un enjeu / FCR (#337) est reposé après la
            boucle, quand tous les enjeux sont copiés : laissé tel quel, la copie
            pointerait sur le FCR du plan source (#931).
            """
            if old_oo.id_oo in oo_map:
                return oo_map[old_oo.id_oo]
            new_oo = dup(old_oo, user, id_enjeu=None)
            new_oo.save()
            oo_map[old_oo.id_oo] = new_oo
            for old_ra in ResultatAttendu.objects.filter(id_oo=old_oo):
                new_ra = dup(old_ra, user, id_oo=new_oo)
                new_ra.save()
                ra_map[old_ra.pk] = new_ra
                for old_ind in Indicateur.objects.filter(id_resultat_attendu=old_ra):
                    _copy_indicateur(old_ind, id_ne=None, id_resultat_attendu=new_ra)
            return new_oo

        for old_enjeu in Enjeu.objects.filter(id_pg_id=source_plan_id):
            new_enjeu = dup(old_enjeu, user, id_pg=new_plan, slug='')
            new_enjeu.save()
            enjeu_map[old_enjeu.pk] = new_enjeu

            for cor in CorEnjeuTaxon.objects.filter(id_enjeu=old_enjeu):
                CorEnjeuTaxon.objects.create(
                    id_enjeu=new_enjeu, cd_nom=cor.cd_nom,
                    nom_complet=cor.nom_complet, nom_vern=cor.nom_vern,
                )
            for cor in CorEnjeuHabitat.objects.filter(id_enjeu=old_enjeu):
                CorEnjeuHabitat.objects.create(
                    id_enjeu=new_enjeu, cd_hab=cor.cd_hab, lb_hab_fr=cor.lb_hab_fr,
                )
            for cor in CorEnjeuGeologie.objects.filter(id_enjeu=old_enjeu):
                CorEnjeuGeologie.objects.create(
                    id_enjeu=new_enjeu, id_inpg=cor.id_inpg, nom=cor.nom,
                )

            if not copy_sub_elements:
                continue

            # Facteurs (partagés, #552) → Pressions → OO (M2M, dédupliqués)
            # → RA → Indicateurs
            for old_cor in CorFacteurEnjeu.objects.filter(id_enjeu=old_enjeu):
                old_fi = old_cor.id_facteur_influence

                # Facteur déjà copié via un autre enjeu : on le re-lie au nouvel
                # enjeu sans recopier son sous-arbre (il est partagé, #552).
                if old_fi.pk in facteur_map:
                    CorFacteurEnjeu.objects.create(
                        id_facteur_influence=facteur_map[old_fi.pk],
                        id_enjeu=new_enjeu,
                        ordre=old_cor.ordre,
                    )
                    continue

                # #953 — les lignes d'un même facteur (pressions propres à
                # certains enjeux) restent groupées entre elles dans la copie,
                # sans rester liées à celles du plan d'origine.
                new_fi = dup(old_fi, user, groupe=groupe_map.setdefault(old_fi.groupe, uuid.uuid4()))
                new_fi.save()
                facteur_map[old_fi.pk] = new_fi
                # L'ordre est porté par la liaison, propre à chaque enjeu (#552).
                CorFacteurEnjeu.objects.create(
                    id_facteur_influence=new_fi,
                    id_enjeu=new_enjeu,
                    ordre=old_cor.ordre,
                )
                for old_pr in Pression.objects.filter(id_facteur_influence=old_fi):
                    new_pr = dup(old_pr, user, id_facteur_influence=new_fi)
                    new_pr.save()
                    new_pr.types_pression_complementaires.set(  # #929
                        old_pr.types_pression_complementaires.all())
                    pression_map[old_pr.pk] = new_pr
                    for old_oo in old_pr.objectifs_operationnels.all():
                        _copy_oo(old_oo).pressions.add(new_pr)

            # OLT → Niveaux d'exigence → Indicateurs
            for old_olt in ObjectifLongTerme.objects.filter(id_enjeu=old_enjeu):
                new_olt = dup(old_olt, user, id_enjeu=new_enjeu)
                new_olt.save()
                olt_map[old_olt.pk] = new_olt
                for old_ne in NiveauExigence.objects.filter(id_olt=old_olt):
                    new_ne = dup(old_ne, user, id_olt=new_olt)
                    new_ne.save()
                    ne_map[old_ne.pk] = new_ne
                    for old_ind in Indicateur.objects.filter(id_ne=old_ne):
                        _copy_indicateur(old_ind, id_ne=new_ne, id_resultat_attendu=None)

        # #932 — pressions liées à d'autres facteurs : le lien suit, entre les
        # copies, quand la pression et le facteur ont tous deux été copiés.
        for cor in CorPressionFacteur.objects.filter(
            id_pression_id__in=pression_map.keys(),
            id_facteur_influence_id__in=facteur_map.keys(),
        ):
            CorPressionFacteur.objects.get_or_create(
                id_pression=pression_map[cor.id_pression_id],
                id_facteur_influence=facteur_map[cor.id_facteur_influence_id],
                defaults={'ordre': cor.ordre},
            )

        # #337 / #931 — OO rattachés directement à un enjeu / FCR, sans pression :
        # aucun facteur n'y mène, la boucle ci-dessus ne les rencontre pas. Ceux
        # qui ont aussi une pression sont déjà copiés : seul le lien est reposé.
        if copy_sub_elements and enjeu_map:
            directs = ObjectifOperationnel.objects.filter(
                id_enjeu_id__in=enjeu_map.keys()
            ).order_by('ordre', 'id_oo')
            for old_oo in directs:
                new_oo = _copy_oo(old_oo)
                new_oo.id_enjeu = enjeu_map[old_oo.id_enjeu_id]
                new_oo.save(update_fields=['id_enjeu'])

        # #552 — Ordre des OO propre à chaque enjeu (CorOoEnjeu). Recopié en
        # dernier, une fois OO et enjeux créés, via les deux maps. Sans ça, une
        # nouvelle version perdrait l'ordonnancement par enjeu des OO partagés
        # (retour à l'ordre global).
        if copy_sub_elements and oo_map and enjeu_map:
            for cor in CorOoEnjeu.objects.filter(id_enjeu_id__in=enjeu_map.keys()):
                new_oo = oo_map.get(cor.id_oo_id)
                new_enjeu = enjeu_map.get(cor.id_enjeu_id)
                if new_oo is not None and new_enjeu is not None:
                    CorOoEnjeu.objects.create(
                        id_oo=new_oo, id_enjeu=new_enjeu, ordre=cor.ordre,
                    )

        # #942 — Partages #585 : la copie n'a créé que le lien au porteur (à
        # l'enregistrement). Les autres liens, et l'ordre propre à chaque
        # parent, sont reposés entre les copies.
        for modele, enfant, parent, enfants, parents in (
            (CorRaOo, 'id_ra', 'id_oo', ra_map, oo_map),
            (CorNeOlt, 'id_ne', 'id_olt', ne_map, olt_map),
            (CorIndicateurNe, 'id_indicateur', 'id_ne', indicateur_map, ne_map),
            (CorIndicateurRa, 'id_indicateur', 'id_resultat_attendu', indicateur_map, ra_map),
        ):
            if not enfants or not parents:
                continue
            for cor in modele.objects.filter(**{f'{enfant}_id__in': list(enfants)}):
                nouveau_parent = parents.get(getattr(cor, f'{parent}_id'))
                if nouveau_parent is None:
                    continue
                modele.objects.update_or_create(
                    **{enfant: enfants[getattr(cor, f'{enfant}_id')], parent: nouveau_parent},
                    defaults={'ordre': cor.ordre},
                )

        return indicateur_map, metrique_map

    @staticmethod
    def _copy_postes(source_plan_id, new_plan, user):
        """Copie les postes du PG et leurs fonctions (#560).

        Les postes sont rattachés à un plan : une nouvelle version doit avoir
        les siens, éditables sans impacter la version source. L'organisme du
        poste est repris tel quel (entité indépendante du plan).

        Les fonctions du **socle** sont partagées : on les réutilise. Celles
        **propres au plan source** (#631) sont recréées à l'identique pour le
        nouveau plan, sinon la nouvelle version pointerait sur une fonction
        qu'elle n'a pas le droit de voir.

        Retourne {ancien id_poste: nouveau Poste} pour remapper les lignes RH
        des opérations.
        """
        from .models_operations import Fonction, Poste, PosteFonction

        dup = PlanDuplicationService._dup
        fonction_map = {}

        def fonction_pour_le_nouveau_plan(fonction):
            """Socle → telle quelle ; fonction du plan source → sa copie."""
            if fonction is None or fonction.id_pg_id != source_plan_id:
                return fonction
            if fonction.id_fonction not in fonction_map:
                copie, _ = Fonction.objects.get_or_create(
                    libelle=fonction.libelle,
                    id_pg=new_plan,
                    defaults={
                        'type_poste': fonction.type_poste,
                        'finance_par_defaut': fonction.finance_par_defaut,
                        'actif': fonction.actif,
                        'is_socle': False,
                    },
                )
                fonction_map[fonction.id_fonction] = copie
            return fonction_map[fonction.id_fonction]

        poste_map = {}
        for old_poste in Poste.objects.filter(id_pg_id=source_plan_id):
            new_poste = dup(old_poste, user, id_pg=new_plan, origine=old_poste)  # #803
            new_poste.save()
            poste_map[old_poste.id_poste] = new_poste
            for old_fonction in PosteFonction.objects.filter(id_poste=old_poste):
                new_fonction = dup(
                    old_fonction, user, id_poste=new_poste,
                    id_fonction=fonction_pour_le_nouveau_plan(old_fonction.id_fonction),
                )
                new_fonction.save()
        return poste_map

    @staticmethod
    def _copy_suivis_and_operations(source_plan_id, new_plan, user,
                                    indicateur_map, metrique_map,
                                    poste_map=None):
        """Copie les suivis/inventaires du plan puis les opérations (actions),
        en re-reliant chaque opération aux nouvelles entités copiées (#377).

        Une opération est rattachée au plan via son indicateur, ses métriques
        (M2M) ou son suivi. On la clone avec ses années (+ organismes, + lignes
        RH prévisionnelles #560) et ses financements. Les données « réalisées »
        (RealisationOperationAnnee et ses lignes RH) ne sont pas copiées :
        elles concernent la version d'origine.
        """
        from .models_operations import (
            SuiviInventaire, Operation, OperationAnnee,
            OperationAnneeOrganisme, OperationAnneeRH, FinanceOperation,
            CorOperationSite, CorOperationMetrique, CorOperationTypeAction, Financeur,
        )

        poste_map = poste_map or {}

        dup = PlanDuplicationService._dup

        # 1. Suivis / inventaires (rattachés directement au plan).
        suivi_map = {}
        for old_suivi in SuiviInventaire.objects.filter(
            id_pg_id=source_plan_id
        ).prefetch_related('protocoles'):
            new_suivi = dup(old_suivi, user, id_pg=new_plan)
            new_suivi.save()
            # Les protocoles sont clonés et non partagés : sans cela le plan copié
            # pointerait les mêmes lignes que la source, et les éditer depuis la
            # nouvelle version modifierait aussi l'ancienne (#252).
            for old_proto in old_suivi.protocoles.all():
                new_proto = dup(old_proto, user)
                new_proto.save()
                new_suivi.protocoles.add(new_proto)
            suivi_map[old_suivi.id_suivi_inventaire] = new_suivi

        # 2. Identifier les opérations du plan (indicateur, métriques ou suivi).
        op_ids = set()
        if indicateur_map:
            op_ids |= set(
                Operation.objects.filter(id_indicateur_id__in=indicateur_map.keys())
                .values_list('id_operation', flat=True)
            )
            op_ids |= set(
                Operation.objects.filter(metriques__id_metrique__in=metrique_map.keys())
                .values_list('id_operation', flat=True)
            )
        if suivi_map:
            op_ids |= set(
                Operation.objects.filter(id_suivi_id__in=suivi_map.keys())
                .values_list('id_operation', flat=True)
            )

        for old_op in Operation.objects.filter(id_operation__in=op_ids):
            overrides = {}
            if old_op.id_indicateur_id:
                overrides['id_indicateur'] = indicateur_map.get(old_op.id_indicateur_id)
            if old_op.id_suivi_id:
                overrides['id_suivi'] = suivi_map.get(old_op.id_suivi_id)
            # #803 — lien durable action ↔ copie : le suivi de l'action la suit
            # à la validation de la nouvelle version (apps/plans/suivi_version.py).
            new_op = dup(old_op, user, origine=old_op, **overrides)
            new_op.save()

            # M2M métriques (via through) — remappées vers les nouvelles métriques.
            for old_met in old_op.metriques.all():
                new_met = metrique_map.get(old_met.id_metrique)
                if new_met is not None:
                    CorOperationMetrique.objects.create(
                        id_operation=new_op, id_metrique=new_met
                    )
            # M2M sites (via through) — mêmes sites (entités indépendantes du plan).
            for site in old_op.sites.all():
                CorOperationSite.objects.create(id_operation=new_op, id_site=site)
            # #792 — types d'action complémentaires (nomenclatures communes).
            CorOperationTypeAction.copier(old_op, new_op)

            # Années de programmation (+ ventilation par organisme).
            # #735 — `tous` : la ligne globale (sans année) est copiée aussi.
            for old_oa in OperationAnnee.tous.filter(id_operation=old_op):
                new_oa = dup(old_oa, user, id_operation=new_op)
                new_oa.save()
                for old_org in OperationAnneeOrganisme.objects.filter(id_operation_annee=old_oa):
                    new_org = dup(old_org, user, id_operation_annee=new_oa)
                    new_org.save()
                # Lignes RH prévisionnelles (#560) : le poste est remappé vers
                # la copie du plan ; l'organisme, entité indépendante du plan,
                # reste partagé. Un poste absent de la map (donnée incohérente)
                # dégrade en « temps non affecté » plutôt que de pointer vers
                # la version source.
                for old_rh in OperationAnneeRH.objects.filter(id_operation_annee=old_oa):
                    new_rh = dup(
                        old_rh, user,
                        id_operation_annee=new_oa,
                        id_poste=poste_map.get(old_rh.id_poste_id),
                    )
                    new_rh.save()

            # Financements — rattachés aux financeurs de la nouvelle version
            # (même nom, même catégorie), montant prévu compris (#790).
            for old_fin in FinanceOperation.objects.filter(
                    id_operation=old_op).select_related('id_financeur'):
                new_fin = dup(old_fin, user, id_operation=new_op)
                if old_fin.id_financeur_id:
                    f = old_fin.id_financeur
                    new_fin.id_financeur = Financeur.pour(
                        new_plan, f.nom, f.id_categorie_id, f.categorie_libre)
                new_fin.save()
