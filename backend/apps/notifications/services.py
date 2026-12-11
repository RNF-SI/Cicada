"""
Services metier pour les notifications et validations.
"""
from django.db.models import Q
from django.utils import timezone

from apps.users.models import Role, BibOrganismes, Site, CorRoleSite, CorOgSite


class NotificationService:
    """Service pour la gestion des notifications."""

    @staticmethod
    def create_notification(
        recipient,
        notification_type,
        title,
        message,
        priority='medium',
        related_user=None,
        related_site=None,
        related_plan=None,
        related_organisme=None,
        related_validation=None,
        action_url=None,
        send_email=False,
        reference='',
    ):
        """
        Cree une nouvelle notification.

        Args:
            recipient: Role destinataire
            notification_type: Type de notification
            title: Titre
            message: Message
            priority: Priorite (low, medium, high, critical)
            related_*: Objets lies optionnels
            action_url: URL d'action frontend
            send_email: Envoyer un email en plus
            reference: événement d'origine (#920), pour retrouver ses notifications

        Returns:
            Notification creee
        """
        from .models import Notification

        notification = Notification.objects.create(
            recipient=recipient,
            notification_type=notification_type,
            title=title,
            message=message,
            priority=priority,
            related_user=related_user,
            related_site=related_site,
            related_plan=related_plan,
            related_organisme=related_organisme,
            related_validation=related_validation,
            action_url=action_url,
            reference=reference,
        )

        # Envoyer email si demande et priorite haute/critique — #831 : après le
        # commit, sinon le worker ne trouve pas encore la notification.
        if send_email or priority in ['high', 'critical']:
            from .tasks import mettre_en_file_apres_commit, send_notification_email
            mettre_en_file_apres_commit(send_notification_email, notification.id)

        return notification

    @staticmethod
    def notify_validators(validation_request):
        """
        Notifie tous les validateurs potentiels d'une nouvelle demande.

        Args:
            validation_request: ValidationRequest
        """
        validators = ValidationService.get_validators_for_request(validation_request)

        for validator in validators:
            NotificationService.create_notification(
                recipient=validator,
                notification_type='validation_request',
                title=f"Nouvelle demande: {validation_request.get_request_type_display()}",
                message=NotificationService._build_validation_message(validation_request),
                priority='high',
                related_validation=validation_request,
                action_url=f"/administration/validations?open={validation_request.id}",
                send_email=True
            )

    @staticmethod
    def _build_validation_message(validation_request):
        """Construit le message de notification pour une demande de validation."""
        requester_name = str(validation_request.requester) if validation_request.requester else "Nouvel utilisateur"

        if validation_request.request_type == 'user_registration':
            pending_user = getattr(validation_request, 'pending_user', None)
            if pending_user:
                return f"{pending_user.get_full_name()} ({pending_user.email}) demande a s'inscrire."
            return "Une nouvelle demande d'inscription est en attente."

        elif validation_request.request_type == 'site_access':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            return f"{requester_name} demande l'acces au site {site_name}."

        elif validation_request.request_type == 'plan_access':
            plan_name = validation_request.target_plan.nom if validation_request.target_plan else "un plan"
            return f"{requester_name} demande l'acces au plan de gestion {plan_name}."

        elif validation_request.request_type == 'admin_deactivation':
            target_name = str(validation_request.target_user) if validation_request.target_user else "un administrateur"
            return f"{requester_name} demande la désactivation de {target_name}."

        elif validation_request.request_type == 'admin_promotion':
            target_name = str(validation_request.target_user) if validation_request.target_user else "un utilisateur"
            return f"{requester_name} demande la promotion de {target_name} en administrateur."

        elif validation_request.request_type == 'admin_demotion':
            target_name = str(validation_request.target_user) if validation_request.target_user else "un administrateur"
            return f"{requester_name} demande la rétrogradation de {target_name} en utilisateur simple."

        elif validation_request.request_type == 'site_org_link':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            org_name = validation_request.requested_organisme.nom_organisme if validation_request.requested_organisme else "l'organisme"
            return f"{requester_name} demande à lier le site {site_name} à {org_name}."

        elif validation_request.request_type == 'site_org_unlink':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            org_name = validation_request.requested_organisme.nom_organisme if validation_request.requested_organisme else "l'organisme"
            return f"{requester_name} demande à retirer {org_name} du site {site_name}."

        elif validation_request.request_type == 'site_creation':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un nouveau site"
            return f"{requester_name} a créé le site {site_name} et demande sa validation."

        elif validation_request.request_type == 'referent_validation':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            return f"{requester_name} demande à devenir référent du site {site_name}."

        elif validation_request.request_type == 'invite_org_to_site':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            org_name = validation_request.requested_organisme.nom_organisme if validation_request.requested_organisme else "votre organisme"
            return f"{requester_name} invite {org_name} à rejoindre le site {site_name}."

        elif validation_request.request_type == 'invite_user_to_site':
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            target_user_name = str(validation_request.target_user) if validation_request.target_user else "un utilisateur"
            return f"{requester_name} invite {target_user_name} à rejoindre le site {site_name}."

        elif validation_request.request_type == 'plan_site_link':
            plan_name = validation_request.target_plan.nom if validation_request.target_plan else "un plan"
            site_name = validation_request.target_site.nom_site if validation_request.target_site else "un site"
            return f"{requester_name} demande à lier le site {site_name} au plan de gestion {plan_name}."

        elif validation_request.request_type == 'module_access':
            from apps.core.models import Module
            mod = Module.objects.filter(code=validation_request.target_module).first()
            mod_name = mod.name if mod else (validation_request.target_module or "un module")
            res_label = (validation_request.requested_data or {}).get('resource_label', '')
            if res_label:
                return f"{requester_name} demande l'accès à « {res_label} » dans le module {mod_name}."
            if validation_request.target_resource:
                return f"{requester_name} demande l'accès à {validation_request.target_resource} dans le module {mod_name}."
            return f"{requester_name} demande l'accès au module {mod_name}."

        return f"Nouvelle demande de {requester_name}."

    @staticmethod
    def notify_validation_result(validation_request, approved=True):
        """
        Notifie le demandeur du resultat de sa demande.

        Args:
            validation_request: ValidationRequest
            approved: True si approuve, False si rejete
        """
        if not validation_request.requester:
            # Pour les inscriptions, pas de destinataire Role
            return

        # Auto-validation : ne pas se notifier soi-même (le créateur est validateur)
        if validation_request.validator_id and \
                validation_request.validator_id == validation_request.requester_id:
            return

        notification_type = 'validation_approved' if approved else 'validation_rejected'
        title = "Demande approuvée" if approved else "Demande rejetée"

        if approved:
            message = f"Votre demande de {validation_request.get_request_type_display().lower()} a été approuvée."
        else:
            message = f"Votre demande de {validation_request.get_request_type_display().lower()} a été rejetée."
            if validation_request.validation_comment:
                message += f" Motif : {validation_request.validation_comment}"

        NotificationService.create_notification(
            recipient=validation_request.requester,
            notification_type=notification_type,
            title=title,
            message=message,
            priority='high',
            related_validation=validation_request,
            send_email=True
        )

    @staticmethod
    def notify_other_validators(validation_request, processed_by, approved=True):
        """
        Notifie les autres validateurs qu'une demande a ete traitee par quelqu'un d'autre.

        Args:
            validation_request: ValidationRequest traitee
            processed_by: Role qui a traite la demande
            approved: True si approuvee, False si rejetee
        """
        from .models import Notification

        # Obtenir tous les validateurs potentiels
        validators = ValidationService.get_validators_for_request(validation_request)

        # Exclure celui qui a traite la demande ET le demandeur (deja notifie via notify_validation_result)
        requester_id = validation_request.requester.id_role if validation_request.requester else None
        other_validators = [
            v for v in validators
            if v.id_role != processed_by.id_role and v.id_role != requester_id
        ]

        if not other_validators:
            return

        processor_name = f"{processed_by.prenom_role or ''} {processed_by.nom_role or ''}".strip() or processed_by.email
        status_text = "approuvée" if approved else "rejetée"
        request_type_display = validation_request.get_request_type_display().lower()

        # Construire le message avec details du demandeur
        if validation_request.request_type == 'user_registration':
            pending_user = getattr(validation_request, 'pending_user', None)
            if pending_user:
                requester_info = f"{pending_user.get_full_name()} ({pending_user.email})"
            else:
                # Si approuvée, PendingUser a été supprimé, chercher dans le message original
                requester_info = "un nouvel utilisateur"
        elif validation_request.requester:
            requester_info = str(validation_request.requester)
        else:
            requester_info = "un utilisateur"

        title = f"Demande déjà {status_text}"
        message = (
            f"La demande de {request_type_display} de {requester_info} "
            f"a été {status_text} par {processor_name}."
        )

        for validator in other_validators:
            # Marquer les anciennes notifications de cette validation comme lues
            Notification.objects.filter(
                recipient=validator,
                related_validation=validation_request,
                notification_type='validation_request',
                read=False
            ).update(read=True)

            # Creer une notification informative
            NotificationService.create_notification(
                recipient=validator,
                notification_type='info',
                title=title,
                message=message,
                priority='low',
                related_validation=validation_request,
                related_user=processed_by,
                send_email=False  # Pas besoin d'email pour cette info
            )

    @staticmethod
    def _notify_other_validators_registration(validation_request, processed_by, requester_info, approved=True):
        """
        Notifie les autres validateurs pour une inscription (cas special car PendingUser est supprime).

        Args:
            validation_request: ValidationRequest traitee
            processed_by: Role qui a traite la demande
            requester_info: String avec les infos du demandeur (sauvegarde avant suppression)
            approved: True si approuvee, False si rejetee
        """
        from .models import Notification

        # Obtenir tous les validateurs potentiels
        validators = ValidationService.get_validators_for_request(validation_request)

        # Exclure celui qui a traite la demande
        other_validators = [v for v in validators if v.id_role != processed_by.id_role]

        if not other_validators:
            return

        processor_name = f"{processed_by.prenom_role or ''} {processed_by.nom_role or ''}".strip() or processed_by.email
        status_text = "approuvée" if approved else "rejetée"

        title = f"Demande déjà {status_text}"
        message = (
            f"La demande d'inscription de {requester_info} "
            f"a été {status_text} par {processor_name}."
        )

        for validator in other_validators:
            # Marquer les anciennes notifications de cette validation comme lues
            Notification.objects.filter(
                recipient=validator,
                related_validation=validation_request,
                notification_type='validation_request',
                read=False
            ).update(read=True)

            # Creer une notification informative
            NotificationService.create_notification(
                recipient=validator,
                notification_type='info',
                title=title,
                message=message,
                priority='low',
                related_validation=validation_request,
                related_user=processed_by,
                send_email=False
            )

    @staticmethod
    def notify_super_admins(notification_type, title, message, **kwargs):
        """
        Notifie tous les super admins.

        Args:
            notification_type: Type de notification
            title: Titre
            message: Message
            **kwargs: Arguments additionnels pour create_notification
        """
        super_admins = Role.objects.filter(
            role_level='super_admin',
            active=True
        )

        for admin in super_admins:
            NotificationService.create_notification(
                recipient=admin,
                notification_type=notification_type,
                title=title,
                message=message,
                **kwargs
            )

    @staticmethod
    def notify_site_orphaned(site):
        """
        Notifie les admins qu'un site n'a plus d'utilisateurs.

        Notification in-app uniquement (pas d'email) : l'etat orphelin est aussi
        consultable a la demande via la page Administration > Orphelins. On evite
        ainsi de saturer la boite mail des admins (cf. suppression de l'audit
        hebdomadaire par email).
        """
        title = f"Site orphelin : {site.nom_site}"
        message = f"Le site {site.nom_site} n'a plus aucun utilisateur associé."

        NotificationService.notify_super_admins(
            notification_type='site_orphaned',
            title=title,
            message=message,
            priority='medium',
            related_site=site,
            action_url="/administration/orphelins",
            send_email=False
        )

        # Notifier aussi les admin_og de l'organisme gestionnaire principal
        # (#522 : un organisme simplement partenaire ne se sentait pas concerné) ;
        # à défaut de principal, ceux de chaque organisme rattaché.
        rattachements = CorOgSite.objects.filter(id_site=site)
        if rattachements.filter(principal=True).exists():
            rattachements = rattachements.filter(principal=True)
        for cor_og in rattachements:
            admin_ogs = Role.objects.filter(
                id_organisme=cor_og.uuid_og,
                role_level='admin_og',
                active=True
            )
            for admin in admin_ogs:
                NotificationService.create_notification(
                    recipient=admin,
                    notification_type='site_orphaned',
                    title=title,
                    message=message,
                    priority='medium',
                    related_site=site,
                    action_url="/administration/orphelins",
                    send_email=False
                )

    @staticmethod
    def notify_organisme_no_admin(organisme):
        """Notifie les super admins qu'un organisme n'a plus d'admin_og."""
        title = f"Organisme sans administrateur: {organisme.nom_organisme}"
        message = f"L'organisme {organisme.nom_organisme} n'a plus d'administrateur (admin_og)."

        NotificationService.notify_super_admins(
            notification_type='organisme_no_admin',
            title=title,
            message=message,
            priority='critical',
            related_organisme=organisme,
            action_url=f"/administration/organismes/{organisme.id_organisme}",
            send_email=True
        )

    @staticmethod
    def notify_first_login(user):
        """
        Previent les admin_og de l'organisme d'un utilisateur de sa premiere
        connexion (#706). En connexion GeoNature, le compte est cree a ce
        moment-la sans qu'aucun admin ne l'ait vu passer.

        Organisme sans admin_og (ou utilisateur sans organisme) : les super
        admins prennent le relais, faute de quoi personne ne serait prevenu.
        In-app uniquement.
        """
        nom = f"{user.prenom_role or ''} {user.nom_role or ''}".strip() or user.email
        organisme = user.id_organisme
        title = f"Première connexion : {nom}"
        if organisme:
            message = f"{nom} ({user.email}) s'est connecté pour la première fois à CICADA " \
                      f"au titre de l'organisme {organisme.nom_organisme}."
        else:
            message = f"{nom} ({user.email}) s'est connecté pour la première fois à CICADA, " \
                      f"sans organisme de rattachement."

        destinataires = Role.objects.none()
        if organisme:
            destinataires = Role.objects.filter(
                id_organisme=organisme, role_level='admin_og', active=True,
            ).exclude(pk=user.pk)
        if not destinataires.exists():
            destinataires = Role.objects.filter(
                role_level='super_admin', active=True,
            ).exclude(pk=user.pk)

        for destinataire in destinataires:
            NotificationService.create_notification(
                recipient=destinataire,
                notification_type='user_first_login',
                title=title,
                message=message,
                priority='low',
                related_user=user,
                related_organisme=organisme,
                action_url="/administration/utilisateurs",
                send_email=False,
            )

    @staticmethod
    def notify_organisme_fournisseur(user, fournisseur, constat, noms=(), organisme=None):
        """
        Previent les super admins de ce que la reprise de l'organisme transmis
        par un fournisseur d'identite laisse a regarder
        (`apps.authentication.providers.oidc_organismes`) : organisme cree,
        organisme inconnu de CICADA, plusieurs organismes transmis, plusieurs
        organismes de meme nom. Une fois par compte et par constat (par
        organisme cree). In-app.
        """
        from .models import Notification

        nom = f"{user.prenom_role or ''} {user.nom_role or ''}".strip() or user.email
        transmis = ' », « '.join(noms)
        action_url = "/administration/utilisateurs"
        reference = f"organisme-fournisseur:{user.pk}:{constat}"
        if constat == 'organisme_cree':
            reference = f"organisme-fournisseur-cree:{organisme.pk}"
            action_url = "/administration/organismes"
            title = f"Organisme créé : {organisme.nom_organisme}"
            message = (f"L'organisme « {organisme.nom_organisme} » a été créé à la connexion de {nom} "
                       f"({user.email}) par {fournisseur}. Vérifiez qu'il ne fait pas doublon avec un "
                       f"organisme existant, puis complétez sa fiche.")
        elif constat == 'organisme_inconnu':
            title = f"Organisme inconnu : {transmis}"
            message = (f"{nom} ({user.email}) s'est connecté par {fournisseur} au titre de l'organisme "
                       f"« {transmis} », que CICADA ne connaît pas : son compte reste sans organisme. "
                       f"Créez l'organisme sous ce nom (le compte y sera rattaché à sa prochaine connexion) "
                       f"ou assignez-lui un organisme.")
        elif constat == 'plusieurs_organismes':
            title = f"Organisme à choisir : {nom}"
            message = (f"{nom} ({user.email}) appartient à plusieurs organismes chez {fournisseur} "
                       f"(« {transmis} ») : son compte reste sans organisme, à assigner.")
        elif constat == 'organismes_homonymes':
            title = f"Organisme à choisir : {nom}"
            message = (f"Plusieurs organismes de CICADA portent le nom « {transmis} », transmis par "
                       f"{fournisseur} pour {nom} ({user.email}) : son compte reste sans organisme, à assigner.")
        else:
            return
        if Notification.objects.filter(reference=reference).exists():
            return

        for destinataire in Role.objects.filter(role_level='super_admin', active=True).exclude(pk=user.pk):
            NotificationService.create_notification(
                recipient=destinataire,
                notification_type='info',
                title=title[:255],
                message=message,
                priority='low',
                related_user=user,
                related_organisme=organisme,
                action_url=action_url,
                send_email=False,
                reference=reference,
            )

    @staticmethod
    def notify_site_fournisseur(user, fournisseur, constat, code):
        """
        Previent les super admins d'un site transmis par un fournisseur
        d'identite que CICADA n'a pas pu rattacher
        (`apps.authentication.providers.oidc_sites`) : code inconnu, ou porte
        par plusieurs sites. Une fois par fournisseur et par code, quel que
        soit le nombre de personnes concernees. In-app.
        """
        from .models import Notification

        nom = f"{user.prenom_role or ''} {user.nom_role or ''}".strip() or user.email
        champ = fournisseur.get_champ_site_display().lower()
        reference = f"site-fournisseur:{fournisseur.code}:{constat}:{code}"[:255]
        if constat == 'site_inconnu':
            title = f"Site inconnu : {code}"
            message = (f"{nom} ({user.email}) s'est connecté par {fournisseur.libelle} au titre du site "
                       f"« {code} », que CICADA ne connaît pas (aucun site actif dont le champ "
                       f"« {champ} » vaut ce code). Créez le site ou renseignez ce champ, puis rattachez-y "
                       f"cette personne : le fournisseur n'est écouté qu'une fois par compte.")
        elif constat == 'sites_homonymes':
            title = f"Site à départager : {code}"
            message = (f"Plusieurs sites de CICADA portent le code « {code} » (champ « {champ} »), transmis par "
                       f"{fournisseur.libelle} pour {nom} ({user.email}) : personne n'y est rattaché. "
                       f"Corrigez ce champ sur l'un des sites.")
        else:
            return
        if Notification.objects.filter(reference=reference).exists():
            return

        for destinataire in Role.objects.filter(role_level='super_admin', active=True).exclude(pk=user.pk):
            NotificationService.create_notification(
                recipient=destinataire,
                notification_type='info',
                title=title[:255],
                message=message,
                priority='low',
                related_user=user,
                action_url="/sites",
                send_email=False,
                reference=reference,
            )

    @staticmethod
    def notify_site_deleted(site_name, site_id, deleted_by, referent_ids, org_ids):
        """
        Notifie les acteurs liés lors de la suppression d'un site.

        - Référents du site (directs)
        - Admin_og des organismes liés
        - Super admins

        Args:
            site_name: Nom du site supprimé
            site_id: ID du site supprimé (pour référence, le site n'existe plus)
            deleted_by: Role qui a effectué la suppression
            referent_ids: Liste des IDs des référents du site
            org_ids: Liste des UUID des organismes liés
        """
        from apps.users.models import Role, BibOrganismes

        deleted_by_name = str(deleted_by) if deleted_by else "Système"
        title = f"Site supprimé : {site_name}"
        message = (
            f"Le site \"{site_name}\" a été supprimé par {deleted_by_name}. "
            "Les plans de gestion qui étaient liés à ce site restent conservés "
            "mais pourraient se retrouver sans site associé."
        )

        recipients = set()

        # Référents du site
        for uid in referent_ids:
            if uid != deleted_by.id_role:
                recipients.add(uid)

        # Admin_og des organismes liés
        admin_og_ids = Role.objects.filter(
            id_organisme__in=org_ids,
            role_level='admin_og',
            active=True,
        ).exclude(id_role=deleted_by.id_role).values_list('id_role', flat=True)
        recipients.update(admin_og_ids)

        # Super admins
        super_admin_ids = Role.objects.filter(
            role_level='super_admin',
            active=True,
        ).exclude(id_role=deleted_by.id_role).values_list('id_role', flat=True)
        recipients.update(super_admin_ids)

        # Envoi
        for uid in recipients:
            try:
                user = Role.objects.get(id_role=uid)
            except Role.DoesNotExist:
                continue
            NotificationService.create_notification(
                recipient=user,
                notification_type='site_deleted',
                title=title,
                message=message,
                priority='high',
                send_email=True,
            )

    @staticmethod
    def notify_plan_deleted(plan_name, plan_id, deleted_by, referent_ids, org_ids, member_ids=None):
        """
        Notifie les acteurs liés lors de la suppression d'un plan de gestion.

        - Auteur de la suppression (confirmation)
        - Référents du plan
        - Membres du plan (CorRolePlan)
        - Admin_og des organismes rédacteurs
        - Super admins

        Args:
            plan_name: Nom du plan supprimé
            plan_id: ID du plan supprimé (pour référence, le plan n'existe plus)
            deleted_by: Role qui a effectué la suppression
            referent_ids: Liste des IDs des référents du plan
            org_ids: Liste des UUID des organismes rédacteurs
            member_ids: Liste des IDs des membres CorRolePlan (optionnel)
        """
        from apps.users.models import Role

        deleted_by_name = str(deleted_by) if deleted_by else "Système"
        deleted_by_id = deleted_by.id_role if deleted_by else None
        title = f"Plan de gestion supprimé : {plan_name}"
        message = (
            f"Le plan de gestion \"{plan_name}\" a été supprimé par {deleted_by_name}. "
            "Toutes les données associées (sites liés, enjeux, opérations, fichiers) "
            "ont été retirées."
        )

        recipients = set()

        # Référents et membres du plan
        for uid in referent_ids or []:
            if uid != deleted_by_id:
                recipients.add(uid)
        for uid in member_ids or []:
            if uid != deleted_by_id:
                recipients.add(uid)

        # Admin_og des organismes rédacteurs
        if org_ids:
            admin_og_ids = Role.objects.filter(
                id_organisme__in=org_ids,
                role_level='admin_og',
                active=True,
            ).exclude(id_role=deleted_by_id).values_list('id_role', flat=True)
            recipients.update(admin_og_ids)

        # Super admins
        super_admin_ids = Role.objects.filter(
            role_level='super_admin',
            active=True,
        ).exclude(id_role=deleted_by_id).values_list('id_role', flat=True)
        recipients.update(super_admin_ids)

        # Envoi
        for uid in recipients:
            try:
                user = Role.objects.get(id_role=uid)
            except Role.DoesNotExist:
                continue
            NotificationService.create_notification(
                recipient=user,
                notification_type='plan_deleted',
                title=title,
                message=message,
                priority='high',
                send_email=True,
            )

        # Confirmation pour l'auteur de la suppression
        if deleted_by and deleted_by.active:
            NotificationService.create_notification(
                recipient=deleted_by,
                notification_type='plan_deleted',
                title=f"Vous avez supprimé le plan : {plan_name}",
                message=(
                    f"Vous avez supprimé le plan de gestion \"{plan_name}\". "
                    "Toutes les données associées (sites liés, enjeux, opérations, fichiers) "
                    "ont été retirées."
                ),
                priority='high',
                send_email=False,
            )

    # #328 — Suppression de l'audit hebdomadaire « organismes sans admin » par
    # email (notify_organismes_no_admin_summary + _send_audit_summary_email).
    # Comme pour les sites/plans orphelins, l'état « organisme sans admin » est
    # un état persistant (et non un événement) : il est détecté en temps réel
    # par les signaux Django (notify_organisme_no_admin) et consultable à la
    # demande. Le récap hebdomadaire ne faisait que saturer la boîte mail des
    # super-admins.

    @staticmethod
    def notify_plans_need_reassignment(site, organisme=None):
        """
        Notifie les admins que des plans liés à un site rejeté doivent être réassignés.

        Args:
            site: Le site qui a été rejeté/supprimé
            organisme: L'organisme concerné (optionnel, pour cibler les admin_og)
        """
        from apps.plans.models import CorSitePg, PlanGestion

        # Trouver tous les plans liés à ce site
        plans_linked = PlanGestion.objects.filter(sites__site=site).distinct()

        if not plans_linked.exists():
            return  # Pas de plans liés, rien à faire

        plan_count = plans_linked.count()
        plan_names = ", ".join([p.nom for p in plans_linked[:3]])
        if plan_count > 3:
            plan_names += f" et {plan_count - 3} autre(s)"

        title = f"Plans à réassigner: site {site.nom_site}"
        message = (
            f"Le site '{site.nom_site}' a été rejeté ou supprimé. "
            f"{plan_count} plan(s) de gestion doi(ven)t être réassigné(s) à un autre site: {plan_names}. "
            f"Un plan de gestion doit toujours être lié à au moins un site valide."
        )

        notified_users = set()

        # Notifier les admin_og de l'organisme concerné
        if organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=organisme,
                role_level='admin_og',
                active=True
            )
            for admin in admin_ogs:
                if admin.id_role not in notified_users:
                    for plan in plans_linked:
                        NotificationService.create_notification(
                            recipient=admin,
                            notification_type='plan_needs_reassignment',
                            title=title,
                            message=message,
                            priority='high',
                            related_site=site,
                            related_plan=plan,
                            action_url=f"/plans/{plan.id_pg}",
                            send_email=True
                        )
                    notified_users.add(admin.id_role)

        # Notifier aussi les référents des plans concernés
        for plan in plans_linked:
            for referent in plan.referents.filter(active=True):
                if referent.id_role not in notified_users:
                    NotificationService.create_notification(
                        recipient=referent,
                        notification_type='plan_needs_reassignment',
                        title=title,
                        message=message,
                        priority='high',
                        related_site=site,
                        related_plan=plan,
                        action_url=f"/plans/{plan.id_pg}",
                        send_email=True
                    )
                    notified_users.add(referent.id_role)

        # Notifier les super admins
        NotificationService.notify_super_admins(
            notification_type='plan_needs_reassignment',
            title=title,
            message=message,
            priority='high',
            related_site=site,
            action_url=f"/administration/plans?site_invalide={site.id_site}",
            send_email=True
        )

    @staticmethod
    def notify_site_invitation_done(site, inviter, invited_organisme=None, invited_user=None):
        """
        Notifie les parties prenantes qu'un referent a directement ajoute
        un organisme ou un utilisateur a un site (sans demande de validation).

        Args:
            site: Le site concerne
            inviter: Role qui a fait l'invitation (referent)
            invited_organisme: BibOrganismes invite (si invitation d'organisme)
            invited_user: Role de l'utilisateur invite (si invitation d'utilisateur)
        """
        inviter_name = inviter.get_full_name() or inviter.email

        if invited_organisme:
            title = f"Organisme ajoute au site {site.nom_site}"
            message = f"{inviter_name} a ajoute l'organisme {invited_organisme.nom_organisme} au site {site.nom_site}."
        else:
            invited_user_name = invited_user.get_full_name() or invited_user.email if invited_user else "un utilisateur"
            title = f"Utilisateur ajoute au site {site.nom_site}"
            message = f"{inviter_name} a ajoute {invited_user_name} au site {site.nom_site}."

        notified_ids = set()
        # Ne pas notifier l'inviter lui-meme
        notified_ids.add(inviter.id_role)

        # 1. Admin_og de l'organisme de l'inviter
        if inviter.id_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=inviter.id_organisme,
                role_level='admin_og',
                active=True
            )
            for admin in admin_ogs:
                if admin.id_role not in notified_ids:
                    NotificationService.create_notification(
                        recipient=admin,
                        notification_type='info',
                        title=title,
                        message=message,
                        priority='medium',
                        related_site=site,
                        action_url=f'/sites/{site.id_site}',
                    )
                    notified_ids.add(admin.id_role)

        # 2. Admin_og de l'organisme invite (pour organisme) ou de l'utilisateur invite (pour user)
        if invited_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=invited_organisme,
                role_level='admin_og',
                active=True
            )
            for admin in admin_ogs:
                if admin.id_role not in notified_ids:
                    NotificationService.create_notification(
                        recipient=admin,
                        notification_type='info',
                        title=title,
                        message=message,
                        priority='medium',
                        related_site=site,
                        action_url=f'/sites/{site.id_site}',
                    )
                    notified_ids.add(admin.id_role)
        elif invited_user and invited_user.id_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=invited_user.id_organisme,
                role_level='admin_og',
                active=True
            )
            for admin in admin_ogs:
                if admin.id_role not in notified_ids:
                    NotificationService.create_notification(
                        recipient=admin,
                        notification_type='info',
                        title=title,
                        message=message,
                        priority='medium',
                        related_site=site,
                        action_url=f'/sites/{site.id_site}',
                    )
                    notified_ids.add(admin.id_role)

        # 3. Referents du site (sauf l'inviter)
        referent_roles = CorRoleSite.objects.filter(
            id_site=site,
            referent=True,
            referent_valid=True
        ).values_list('id_role', flat=True)
        for referent in Role.objects.filter(id_role__in=referent_roles, active=True):
            if referent.id_role not in notified_ids:
                NotificationService.create_notification(
                    recipient=referent,
                    notification_type='info',
                    title=title,
                    message=message,
                    priority='medium',
                    related_site=site,
                    action_url=f'/sites/{site.id_site}',
                )
                notified_ids.add(referent.id_role)

        # 4. Super admins
        super_admins = Role.objects.filter(
            role_level='super_admin',
            active=True
        )
        for admin in super_admins:
            if admin.id_role not in notified_ids:
                NotificationService.create_notification(
                    recipient=admin,
                    notification_type='info',
                    title=title,
                    message=message,
                    priority='low',
                    related_site=site,
                    action_url=f'/sites/{site.id_site}',
                )
                notified_ids.add(admin.id_role)

        # 5. L'utilisateur invite lui-meme (si invitation d'utilisateur)
        # Note: Pour les utilisateurs, le signal post_save de CorRoleSite
        # cree deja une notification user_associated_site automatiquement.
        # On ne cree donc pas de doublon ici.

    @staticmethod
    def notify_user_reactivated(user):
        """#908 — prévient la personne que son compte est de nouveau actif.

        Par e-mail aussi : tant qu'elle se croit désactivée, elle ne se connecte
        pas pour lire ses notifications.
        """
        NotificationService.create_notification(
            recipient=user,
            notification_type='account_activated',
            title="Votre compte a été réactivé",
            message="Votre compte a été réactivé par un administrateur : "
                    "vous pouvez de nouveau vous connecter.",
            priority='high',
            send_email=True,
        )

    @staticmethod
    def notify_user_deactivated(user, deactivated_by, reason=None):
        """Prévient la personne que son compte est désactivé (#897).

        Le motif saisi par l'administrateur n'est pas recopié : c'est un texte
        libre écrit pour les administrateurs, il reste dans le journal
        d'activité (`reason` n'est gardé que pour la compatibilité des appels).
        Les autres super administrateurs sont informés dans l'application, sans
        e-mail ; l'auteur du geste ne l'est pas.
        """
        NotificationService.create_notification(
            recipient=user,
            notification_type='account_deactivated',
            title="Votre compte a été désactivé",
            message="Votre compte a été désactivé par un administrateur. Si vous pensez "
                    "qu'il s'agit d'une erreur, contactez un administrateur de votre structure.",
            priority='critical',
            related_user=deactivated_by,
            send_email=True
        )

        for admin in Role.objects.filter(role_level='super_admin', active=True).exclude(
                pk__in=[user.pk, getattr(deactivated_by, 'pk', None)]):
            NotificationService.create_notification(
                recipient=admin,
                notification_type='account_deactivated',
                title=f"Compte désactivé : {user}",
                message=f"Le compte de {user} a été désactivé par {deactivated_by}.",
                priority='medium',
                related_user=user,
                send_email=False
            )

    @staticmethod
    def notify_csrpn_transition(plan, old_status, new_status, triggered_by):
        """#277 — Notifie les référents d'un plan d'une transition du workflow CSRPN.

        Une notification + email est envoyée à chaque référent du plan pour
        chaque transition CSRPN (entrée/sortie / changement d'étape). Reçoit
        des valeurs de `validation_step` (incluant None pour signaler la
        sortie du workflow). L'utilisateur déclencheur n'est pas notifié.
        """
        from apps.plans.models import PlanGestion

        # Ne notifier que pour les transitions impliquant une étape CSRPN.
        # Sortie du workflow (None → None) ignorée.
        steps = PlanGestion.VALIDATION_STEPS
        is_csrpn_transition = (
            (new_status in steps) or (old_status in steps)
        )
        if not is_csrpn_transition:
            return

        labels = dict(PlanGestion.VALIDATION_STEP_CHOICES)
        labels[None] = "Aucune étape CSRPN"
        old_label = labels.get(old_status, old_status or "Aucune étape CSRPN")
        new_label = labels.get(new_status, new_status or "Aucune étape CSRPN")
        triggered_by_name = (
            triggered_by.get_full_name() if triggered_by else "Système"
        )
        title = f"Plan « {plan.nom} » — {new_label}"
        message = (
            f"Le plan « {plan.nom} » est passé de \"{old_label}\" à "
            f"\"{new_label}\". Action effectuée par {triggered_by_name}."
        )

        recipients = list(plan.referents.filter(active=True))
        for referent in recipients:
            if triggered_by and referent.pk == triggered_by.pk:
                continue
            NotificationService.create_notification(
                recipient=referent,
                notification_type='plan_csrpn_transition',
                title=title,
                message=message,
                priority='high',
                related_plan=plan,
                related_user=triggered_by,
                action_url=f"/plans/{plan.slug}",
                send_email=True,
            )


class ValidationService:
    """Service pour la gestion des validations."""

    @staticmethod
    def get_validators_for_request(validation_request):
        """
        Determine les utilisateurs qui peuvent valider une demande.

        Args:
            validation_request: ValidationRequest

        Returns:
            QuerySet de Role pouvant valider
        """
        validators = set()

        if validation_request.request_type == 'user_registration':
            validators = ValidationService._get_registration_validators(validation_request)

        elif validation_request.request_type == 'site_access':
            validators = ValidationService._get_site_access_validators(validation_request)

        elif validation_request.request_type == 'plan_access':
            validators = ValidationService._get_plan_access_validators(validation_request)

        elif validation_request.request_type == 'admin_deactivation':
            # Seuls les super_admin peuvent valider
            validators = set(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        elif validation_request.request_type == 'admin_promotion':
            # Seuls les super_admin peuvent valider
            validators = set(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        elif validation_request.request_type == 'admin_demotion':
            # Seuls les super_admin peuvent valider
            validators = set(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        elif validation_request.request_type == 'referent_validation':
            validators = ValidationService._get_site_access_validators(validation_request)

        elif validation_request.request_type == 'site_creation':
            validators = ValidationService._get_site_creation_validators(validation_request)

        elif validation_request.request_type == 'site_org_link':
            # Validateurs: admin_og de l'organisme demandeur
            validators = ValidationService._get_org_link_validators(validation_request)

        elif validation_request.request_type == 'site_org_unlink':
            # Validateurs: admin_og de l'organisme a retirer
            validators = ValidationService._get_org_unlink_validators(validation_request)

        elif validation_request.request_type == 'invite_org_to_site':
            # Validateurs: admin_og de l'organisme invite
            validators = ValidationService._get_invite_org_validators(validation_request)

        elif validation_request.request_type == 'invite_user_to_site':
            # Validateurs: admin_og de l'organisme de l'utilisateur invite
            validators = ValidationService._get_invite_user_validators(validation_request)

        elif validation_request.request_type == 'plan_site_link':
            # Validateurs: referents du site + admin_og des organismes du site
            validators = ValidationService._get_plan_site_link_validators(validation_request)

        elif validation_request.request_type == 'organisme_creation':
            # Création d'un organisme : seuls les super_admin peuvent valider
            validators = set(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        # Fallback: si aucun validateur trouve, super_admin
        if not validators:
            validators = set(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        return validators

    @staticmethod
    def serialize_validators(validators, exclude=None):
        """Sérialise une liste/QuerySet de Role validateurs pour l'API/UI.

        Retourne une liste de dicts triée par nom :
        `{id, name, email, role_level, role_label, organisme}`.

        Args:
            validators: itérable de Role.
            exclude: Role à exclure (ex: le demandeur lui-même).
        """
        exclude_id = getattr(exclude, 'id_role', None)
        result = []
        for v in validators:
            if exclude_id is not None and v.id_role == exclude_id:
                continue
            name = f"{v.prenom_role or ''} {v.nom_role or ''}".strip() or v.email
            result.append({
                'id': v.id_role,
                'name': name,
                'email': v.email,
                'role_level': v.role_level,
                'role_label': v.get_role_level_display(),
                'organisme': v.id_organisme.nom_organisme if v.id_organisme else None,
            })
        return sorted(result, key=lambda d: d['name'].lower())

    @staticmethod
    def preview_site_creation_validators(user):
        """Validateurs qui seraient notifiés si `user` créait un site maintenant.

        Réutilise la logique de `_get_site_creation_validators` sans nécessiter
        de site/demande (les validateurs ne dépendent que de l'organisme du
        demandeur). Sert à l'aperçu côté formulaire avant soumission.
        """
        validators = set()
        if user.id_organisme:
            validators.update(Role.objects.filter(
                id_organisme=user.id_organisme,
                role_level='admin_og',
                active=True,
            ))
        validators.update(Role.objects.filter(
            role_level='super_admin',
            active=True,
        ))
        return validators

    @staticmethod
    def _get_registration_validators(validation_request):
        """Validateurs pour une inscription."""
        validators = set()

        if validation_request.requested_organisme:
            # admin_og de l'organisme demande
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.requested_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Si pas d'admin_og, super_admin
        if not validators:
            validators.update(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        return validators

    @staticmethod
    def _get_org_link_validators(validation_request):
        """Validateurs pour un lien site-organisme."""
        validators = set()

        # Valide par l'admin_og de l'organisme demandeur
        if validation_request.requested_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.requested_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Toujours notifier les super_admins
        validators.update(Role.objects.filter(
            role_level='super_admin',
            active=True
        ))

        return validators

    @staticmethod
    def _get_org_unlink_validators(validation_request):
        """
        Validateurs pour un retrait site-organisme.
        Valide par l'admin_og de l'organisme a retirer.
        """
        validators = set()

        # L'organisme a retirer est dans requested_organisme
        if validation_request.requested_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.requested_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Si pas d'admin_og, super_admin
        if not validators:
            validators.update(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        return validators

    @staticmethod
    def _get_invite_org_validators(validation_request):
        """
        Validateurs pour une invitation d'organisme vers un site.
        Valide par l'admin_og de l'organisme invite.
        """
        validators = set()

        # L'organisme invite est dans requested_organisme
        if validation_request.requested_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.requested_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Si pas d'admin_og, super_admin
        if not validators:
            validators.update(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        return validators

    @staticmethod
    def _get_invite_user_validators(validation_request):
        """
        Validateurs pour une invitation d'utilisateur vers un site.
        Valide par l'admin_og de l'organisme de l'utilisateur invite.
        """
        validators = set()

        # L'utilisateur invite est dans target_user
        if validation_request.target_user and validation_request.target_user.id_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.target_user.id_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Si pas d'admin_og, super_admin
        if not validators:
            validators.update(Role.objects.filter(
                role_level='super_admin',
                active=True
            ))

        return validators

    @staticmethod
    def _get_plan_site_link_validators(validation_request):
        """
        Validateurs pour un lien plan-site.

        Deux cas:
        - Si le demandeur est referent du plan: valide par les referents du site
          + admin_og des organismes du site (le plan est ok, il faut l'accord du site)
        - Si le demandeur est simple membre du plan: valide par les referents du plan
          + super_admin (il faut l'accord du plan)
        """
        validators = set()
        plan = validation_request.target_plan
        site = validation_request.target_site
        requester = validation_request.requester

        # Verifier si le demandeur est referent du plan
        is_plan_referent = plan and plan.referents.filter(pk=requester.pk).exists() if requester else False

        if is_plan_referent:
            # Referent du plan → besoin de l'accord du site
            if site:
                referent_roles = CorRoleSite.objects.filter(
                    id_site=site,
                    referent=True,
                    referent_valid=True
                ).values_list('id_role', flat=True)
                validators.update(Role.objects.filter(
                    id_role__in=referent_roles,
                    active=True
                ))

                for cor_og in CorOgSite.objects.filter(id_site=site):
                    admin_ogs = Role.objects.filter(
                        id_organisme=cor_og.uuid_og,
                        role_level='admin_og',
                        active=True
                    )
                    validators.update(admin_ogs)
        else:
            # Simple membre du plan → besoin de l'accord du plan
            if plan:
                validators.update(plan.referents.filter(active=True))

        return validators

    @staticmethod
    def _site_refuse_supprimable(site):
        """Un site dont la création est refusée se supprime s'il ne porte encore
        aucune donnée saisie : supprimer le site efface en cascade ses liens aux
        plans, aux actions et ses responsabilités."""
        from apps.plans.models import CorSitePg
        from apps.plans.models_enjeux import Responsabilite
        from apps.plans.models_operations import CorOperationSite

        return not (
            CorSitePg.objects.filter(site=site).exists()
            or CorOperationSite.objects.filter(id_site=site).exists()
            or Responsabilite.objects.filter(id_site=site).exists()
        )

    @staticmethod
    def _get_site_creation_validators(validation_request):
        """
        Validateurs pour une creation de site.
        Valide par l'admin_og de l'organisme du createur + super_admin.
        """
        validators = set()

        # Admin_og de l'organisme du createur
        if validation_request.requester and validation_request.requester.id_organisme:
            admin_ogs = Role.objects.filter(
                id_organisme=validation_request.requester.id_organisme,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        # Toujours ajouter les super_admin (ils peuvent valider aussi)
        validators.update(Role.objects.filter(
            role_level='super_admin',
            active=True
        ))

        return validators

    @staticmethod
    def _get_site_access_validators(validation_request):
        """Validateurs pour un acces site."""
        validators = set()
        site = validation_request.target_site

        if not site:
            return validators

        # Referents valides du site
        referent_roles = CorRoleSite.objects.filter(
            id_site=site,
            referent=True,
            referent_valid=True
        ).values_list('id_role', flat=True)
        validators.update(Role.objects.filter(
            id_role__in=referent_roles,
            active=True
        ))

        # admin_og des organismes gestionnaires du site
        for cor_og in CorOgSite.objects.filter(id_site=site):
            admin_ogs = Role.objects.filter(
                id_organisme=cor_og.uuid_og,
                role_level='admin_og',
                active=True
            )
            validators.update(admin_ogs)

        return validators

    @staticmethod
    def _get_plan_access_validators(validation_request):
        """Validateurs pour un acces plan."""
        validators = set()
        plan = validation_request.target_plan

        if not plan:
            return validators

        # Referents du plan
        validators.update(plan.referents.filter(active=True))

        # Referents des sites du plan
        for cor_site_pg in plan.sites.all():
            site = cor_site_pg.site
            referent_roles = CorRoleSite.objects.filter(
                id_site=site,
                referent=True,
                referent_valid=True
            ).values_list('id_role', flat=True)
            validators.update(Role.objects.filter(
                id_role__in=referent_roles,
                active=True
            ))

            # admin_og des organismes gestionnaires
            for cor_og in CorOgSite.objects.filter(id_site=site):
                admin_ogs = Role.objects.filter(
                    id_organisme=cor_og.uuid_og,
                    role_level='admin_og',
                    active=True
                )
                validators.update(admin_ogs)

        return validators

    @staticmethod
    def can_validate_request(user, validation_request):
        """
        Verifie si un utilisateur peut valider une demande.

        Args:
            user: Role
            validation_request: ValidationRequest

        Returns:
            bool
        """
        # Super admin peut tout valider
        if user.is_super_admin():
            return True

        # Jamais sa propre demande : un référent de site validateur des accès
        # aux plans de son site s'accordait sinon lui-même l'accès en saisie.
        if validation_request.requester_id and validation_request.requester_id == user.pk:
            return False

        validators = ValidationService.get_validators_for_request(validation_request)
        return user in validators

    # #908 — champs dont dépendent les validateurs de chaque type (lus par
    # `get_validators_for_request` et ses `_get_*_validators`). Deux demandes de
    # même type et de mêmes valeurs ont les mêmes validateurs : ils ne se
    # calculent qu'une fois. Un type absent d'ici se calcule demande par demande.
    # Toute dépendance nouvelle d'un `_get_*_validators` s'ajoute ici (garde-fou :
    # test_comptes_validations_908.py, même résultat que le calcul unitaire).
    CHAMPS_DES_VALIDATEURS = {
        'user_registration': ('requested_organisme_id',),
        'site_access': ('target_site_id',),
        'referent_validation': ('target_site_id',),
        'plan_access': ('target_plan_id',),
        'admin_deactivation': (),
        'admin_promotion': (),
        'admin_demotion': (),
        'organisme_creation': (),
        'site_creation': ('requester_id',),
        'site_org_link': ('requested_organisme_id',),
        'site_org_unlink': ('requested_organisme_id',),
        'invite_org_to_site': ('requested_organisme_id',),
        'invite_user_to_site': ('target_user_id',),
        'plan_site_link': ('target_plan_id', 'target_site_id', 'requester_id'),
    }

    @staticmethod
    def validateurs_par_demande(demandes):
        """#908 — validateurs de plusieurs demandes : {id de la demande: set de Role}.

        Même résultat que `get_validators_for_request` appelé pour chacune, sans
        recalculer les demandes qui partagent type et cible.
        """
        cache = {}
        resultat = {}
        for demande in demandes:
            champs = ValidationService.CHAMPS_DES_VALIDATEURS.get(demande.request_type)
            cle = ((demande.request_type,) + tuple(getattr(demande, c) for c in champs)
                   if champs is not None else ('demande', demande.pk))
            if cle not in cache:
                cache[cle] = ValidationService.get_validators_for_request(demande)
            resultat[demande.id] = cache[cle]
        return resultat

    @staticmethod
    def _demandes_validables_par(user, demandes):
        """Ids des demandes de `demandes` que `user` peut valider (règles de
        `can_validate_request`, validateurs calculés une fois par groupe)."""
        validateurs = ValidationService.validateurs_par_demande(demandes)
        return [d.id for d in demandes
                if not (d.requester_id and d.requester_id == user.pk)
                and user in validateurs[d.id]]

    @staticmethod
    def _demandes_en_attente():
        from .models import ValidationRequest
        return list(ValidationRequest.objects.filter(status='pending').select_related(
            'requester__id_organisme', 'target_site', 'target_plan', 'target_user',
            'requested_organisme'))

    @staticmethod
    def get_pending_requests_for_user(user):
        """
        Retourne les demandes en attente qu'un utilisateur peut valider.

        Args:
            user: Role

        Returns:
            QuerySet de ValidationRequest
        """
        from .models import ValidationRequest

        pending = ValidationRequest.objects.filter(status='pending')

        if user.is_super_admin():
            return pending

        # Filtrer selon le role (#908 : validateurs calculés une fois par groupe)
        result_ids = ValidationService._demandes_validables_par(
            user, ValidationService._demandes_en_attente())

        return ValidationRequest.objects.filter(id__in=result_ids)

    @staticmethod
    def get_all_requests_for_user(user):
        """
        Retourne toutes les demandes qu'un utilisateur peut voir (en attente ou traitees).

        Inclut:
        - Les demandes en attente que l'utilisateur peut valider
        - Les demandes que l'utilisateur a validees
        - Les demandes liees a l'organisme de l'utilisateur (si admin_og)

        Args:
            user: Role

        Returns:
            QuerySet de ValidationRequest
        """
        from .models import ValidationRequest
        from django.db.models import Q

        if user.is_super_admin():
            return ValidationRequest.objects.all()

        result_ids = set()

        # 1. Demandes que l'utilisateur a validees
        validated_by_user = ValidationRequest.objects.filter(validator=user)
        result_ids.update(validated_by_user.values_list('id', flat=True))

        # 2. Pour admin_og: toutes les demandes liees a son organisme
        if user.role_level == 'admin_og' and user.id_organisme:
            org_requests = ValidationRequest.objects.filter(
                requested_organisme=user.id_organisme
            )
            result_ids.update(org_requests.values_list('id', flat=True))

        # 3. Demandes en attente que l'utilisateur peut encore valider
        result_ids.update(ValidationService._demandes_validables_par(
            user, ValidationService._demandes_en_attente()))

        return ValidationRequest.objects.filter(id__in=result_ids)

    @staticmethod
    def approve_registration(validation_request, validator, comment=None, organisme_override=None):
        """
        Approuve une inscription et cree le compte utilisateur.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
            organisme_override: BibOrganismes a utiliser si la demande n'en a pas
                (cas ou l'organisme initial a ete supprime entre temps)

        Returns:
            Role cree
        """
        from django.contrib.auth.hashers import check_password
        from apps.users.models import BibOrganismes

        if validation_request.request_type != 'user_registration':
            raise ValueError("Cette demande n'est pas une inscription")

        if not hasattr(validation_request, 'pending_user'):
            raise ValueError("Pas de donnees d'inscription trouvees")

        pending = validation_request.pending_user

        # Si une demande de creation d'organisme liee est encore en attente, elle
        # doit etre approuvee d'abord : elle rattachera l'organisme au compte.
        if pending.requested_organisme is None and organisme_override is None:
            pending_org_request = validation_request.linked_requests.filter(
                request_type='organisme_creation', status='pending'
            ).first()
            if pending_org_request:
                nom_org = (pending_org_request.requested_data or {}).get('nom_organisme')
                raise ValueError(
                    f"Veuillez d'abord approuver la demande de création de l'organisme « {nom_org} »."
                    if nom_org else
                    "Veuillez d'abord approuver la demande de création d'organisme associée."
                )

        # Determiner l'organisme final (pending OU override fourni par l'admin)
        final_organisme = pending.requested_organisme or organisme_override
        if final_organisme is None:
            raise ValueError(
                "Cette demande d'inscription n'a pas d'organisme associe "
                "(probablement supprime depuis). Veuillez fournir 'organisme_id_override' "
                "pour attribuer manuellement un organisme."
            )

        # Sauvegarder les infos du demandeur avant suppression (pour notifier les autres validateurs)
        requester_info_for_notification = f"{pending.get_full_name()} ({pending.email})"

        # Verifier si un utilisateur avec cet email existe deja
        existing_user = Role.objects.filter(email__iexact=pending.email).first()
        if existing_user:
            # L'utilisateur existe deja - peut arriver si seed_testdata est relance apres une approbation
            # Si l'utilisateur existant n'a pas d'organisme, on lui attribue celui de la demande
            if not existing_user.id_organisme:
                existing_user.id_organisme = final_organisme
                existing_user.save(update_fields=['id_organisme'])
            # Lier la ValidationRequest a l'utilisateur existant pour conserver la reference
            validation_request.requester = existing_user
            validation_request.approve(validator, comment)
            pending.delete()

            # Notifier les autres validateurs que la demande a ete traitee
            NotificationService._notify_other_validators_registration(
                validation_request, validator, requester_info_for_notification, approved=True
            )

            # Retourner l'utilisateur existant (le compte existait deja)
            return existing_user

        # Creer le Role
        user = Role.objects.create(
            email=pending.email,
            identifiant=pending.identifiant,
            nom_role=pending.nom_role,
            prenom_role=pending.prenom_role,
            id_organisme=final_organisme,
            role_level='utilisateur',
            active=True,
            pending_validation=False,
        )
        # Le mot de passe est deja hashe
        user.password = pending.password_hash
        user.save()

        # Lier la ValidationRequest au nouveau Role (Option B)
        # Ceci permet d'acceder au nom du demandeur via validation_request.requester
        validation_request.requester = user

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Supprimer PendingUser (les donnees sont maintenant dans Role)
        pending.delete()

        # Construire le message de bienvenue detaille
        validator_name = f"{validator.prenom_role or ''} {validator.nom_role or ''}".strip() or validator.email
        organisme_info = ""
        if user.id_organisme:
            organisme_info = f" au sein de {user.id_organisme.nom_organisme}"

        # Notification de bienvenue
        NotificationService.create_notification(
            recipient=user,
            notification_type='welcome',
            title="Bienvenue sur la plateforme !",
            message=f"Votre compte a ete cree avec succes{organisme_info}. "
                    "Vous pouvez maintenant explorer l'application et acceder a vos espaces de travail.",
            priority='high',
            action_url='/accueil',
            send_email=True
        )

        # Notification d'approbation avec details
        NotificationService.create_notification(
            recipient=user,
            notification_type='validation_approved',
            title="Inscription approuvée",
            message=f"Votre demande d'inscription a été approuvée par {validator_name}.",
            priority='medium',
            related_user=validator,
            related_validation=validation_request,
        )

        # Notifier les autres validateurs que la demande a ete traitee
        # On passe les infos sauvegardees car PendingUser a ete supprime
        NotificationService._notify_other_validators_registration(
            validation_request, validator, requester_info_for_notification, approved=True
        )

        return user

    @staticmethod
    def approve_organisme_creation(validation_request, validator, comment=None):
        """
        Approuve une demande de création d'organisme.

        Crée le BibOrganismes à partir des données soumises, puis rattache le
        nouvel organisme à l'inscription liée (PendingUser + ValidationRequest)
        afin que l'approbation du compte puisse ensuite aboutir.

        Args:
            validation_request: ValidationRequest (type organisme_creation)
            validator: Role qui approuve (super_admin)
            comment: Commentaire optionnel

        Returns:
            BibOrganismes créé
        """
        from apps.users.models import BibOrganismes

        if validation_request.request_type != 'organisme_creation':
            raise ValueError("Cette demande n'est pas une création d'organisme")

        data = validation_request.requested_data or {}
        nom = (data.get('nom_organisme') or '').strip()
        if not nom:
            raise ValueError("Nom de l'organisme manquant dans la demande.")

        parent = None
        parent_id = data.get('parent_id')
        if parent_id:
            parent = BibOrganismes.objects.filter(id_organisme=parent_id).first()

        organisme = BibOrganismes.objects.create(
            nom_organisme=nom,
            adresse_organisme=data.get('adresse_organisme') or None,
            cp_organisme=data.get('cp_organisme') or None,
            ville_organisme=data.get('ville_organisme') or None,
            tel_organisme=data.get('tel_organisme') or None,
            email_organisme=data.get('email_organisme') or None,
            url_organisme=data.get('url_organisme') or None,
            id_parent=parent,
        )

        # Rattacher l'organisme a l'inscription liee (compte en attente)
        linked = validation_request.related_request
        if linked and linked.request_type == 'user_registration':
            if not linked.requested_organisme:
                linked.requested_organisme = organisme
                linked.save(update_fields=['requested_organisme', 'updated_at'])
            if hasattr(linked, 'pending_user'):
                pending = linked.pending_user
                if not pending.requested_organisme:
                    pending.requested_organisme = organisme
                    pending.save(update_fields=['requested_organisme'])

        validation_request.approve(validator, comment)

        return organisme

    # ==================== Auto-approval helper ====================

    # Request types qui supportent l'auto-approbation par un role privilegie
    AUTO_APPROVABLE_TYPES = frozenset({
        'site_access',
        'referent_validation',
        'site_org_link',
        'site_org_unlink',
        'plan_site_link',
    })

    @staticmethod
    def _can_auto_approve(requester, validation_request):
        """
        Determine si le demandeur peut auto-approuver sa propre demande selon son role
        et le scope de l'organisme pour un admin_og.
        - super_admin / redacteur_principal : toujours
        - admin_og : uniquement si la demande concerne son organisme (scope check par type)
        - utilisateur : jamais
        """
        if validation_request.request_type not in ValidationService.AUTO_APPROVABLE_TYPES:
            return False

        if requester.is_super_admin() or requester.is_redacteur_principal():
            return True

        if not requester.is_admin_organisme():
            return False

        admin_org = requester.id_organisme
        if not admin_org:
            return False

        rtype = validation_request.request_type
        site = validation_request.target_site

        if rtype in ('site_access', 'referent_validation', 'plan_site_link'):
            # admin_og peut auto-approuver si son organisme est lie au site cible
            if not site:
                return False
            return CorOgSite.objects.filter(uuid_og=admin_org, id_site=site).exists()

        if rtype in ('site_org_link', 'site_org_unlink'):
            # admin_og peut auto-approuver si la liaison concerne son organisme
            return validation_request.requested_organisme_id == admin_org.id_organisme

        return False

    @staticmethod
    def try_auto_approve(validation_request, requester):
        """
        Auto-approuve la demande si le requester en a les droits.
        La demande reste dans la queue avec status='approved' et validator=requester.

        Returns:
            bool: True si auto-approuve, False sinon
        """
        if not ValidationService._can_auto_approve(requester, validation_request):
            return False

        rtype = validation_request.request_type
        if rtype == 'site_access':
            ValidationService.approve_site_access(validation_request, requester)
        elif rtype == 'referent_validation':
            ValidationService.approve_referent_validation(validation_request, requester)
        elif rtype == 'site_org_link':
            ValidationService.approve_site_org_link(validation_request, requester)
        elif rtype == 'site_org_unlink':
            ValidationService.approve_site_org_unlink(validation_request, requester)
        elif rtype == 'plan_site_link':
            ValidationService.approve_plan_site_link(validation_request, requester)
        else:
            return False
        return True

    @staticmethod
    def approve_site_access(validation_request, validator, comment=None, override_referent=None):
        """
        Approuve un acces site et cree la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
            override_referent: Si defini, surcharge request_as_referent (bool)
        """
        if validation_request.request_type != 'site_access':
            raise ValueError("Cette demande n'est pas un acces site")

        # Determiner si l'utilisateur devient referent
        if override_referent is not None:
            is_referent = override_referent
        else:
            is_referent = validation_request.request_as_referent

        # Creer ou mettre a jour CorRoleSite
        CorRoleSite.objects.update_or_create(
            id_site=validation_request.target_site,
            id_role=validation_request.requester,
            defaults={
                'referent': is_referent,
                'referent_valid': is_referent,  # Valide automatiquement si approuve
                'conservateur': False,
            }
        )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_plan_access(validation_request, validator, comment=None, override_referent=None):
        """
        Approuve un acces plan et cree la liaison membre (CorRolePlan).

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
            override_referent: Si defini, surcharge request_as_referent (bool) :
                le validateur peut accorder un simple acces en consultation a
                quelqu'un qui demandait a etre referent.
        """
        from apps.plans.models import PlanGestion, CorRolePlan

        if validation_request.request_type != 'plan_access':
            raise ValueError("Cette demande n'est pas un acces plan")

        plan = validation_request.target_plan
        requester = validation_request.requester
        if override_referent is not None:
            is_referent = override_referent
        else:
            is_referent = validation_request.request_as_referent

        # Creer CorRolePlan (membre ou referent selon la demande)
        cor, created = CorRolePlan.objects.get_or_create(
            id_role=requester,
            plan_de_gestion=plan,
            defaults={'referent': is_referent}
        )
        if not created and is_referent and not cor.referent:
            cor.referent = True
            cor.save(update_fields=['referent'])

        # Garder plan.referents M2M pour compatibilite (utilise dans get_queryset)
        if is_referent:
            plan.referents.add(requester)

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_plan_site_link(validation_request, validator, comment=None):
        """
        Approuve un lien plan-site et cree la liaison CorSitePg.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        from apps.plans.models import CorSitePg

        if validation_request.request_type != 'plan_site_link':
            raise ValueError("Cette demande n'est pas un lien plan-site")

        plan = validation_request.target_plan
        site = validation_request.target_site

        if not plan or not site:
            raise ValueError("Plan ou site manquant dans la demande")

        # Creer le lien plan-site
        CorSitePg.objects.get_or_create(
            site=site,
            plan_de_gestion=plan,
            defaults={'rang': 0}
        )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

        # Notifier les referents du plan que le site a ete lie
        requester = validation_request.requester
        for referent in plan.referents.filter(active=True):
            # Ne pas notifier le validateur (il sait deja) ni le demandeur (notifie ci-dessus)
            if referent.pk == validator.pk or (requester and referent.pk == requester.pk):
                continue
            NotificationService.create_notification(
                recipient=referent,
                notification_type='info',
                title=f"Site lié au plan {plan.nom}",
                message=f"Le site {site.nom_site} a été lié au plan de gestion {plan.nom}.",
                priority='medium',
                related_plan=plan,
                related_site=site,
                action_url=f"/plans/{plan.slug or plan.id_pg}",
            )

    @staticmethod
    def approve_site_org_link(validation_request, validator, comment=None):
        """
        Approuve un lien site-organisme et cree la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'site_org_link':
            raise ValueError("Cette demande n'est pas un lien site-organisme")

        # Creer le lien CorOgSite (non principal par defaut)
        CorOgSite.objects.get_or_create(
            id_site=validation_request.target_site,
            uuid_og=validation_request.requested_organisme,
            defaults={
                'principal': False,
            }
        )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_site_org_unlink(validation_request, validator, comment=None):
        """
        Approuve un retrait site-organisme et supprime la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'site_org_unlink':
            raise ValueError("Cette demande n'est pas un retrait site-organisme")

        site = validation_request.target_site
        organisme = validation_request.requested_organisme

        if not site or not organisme:
            raise ValueError("Site ou organisme manquant")

        # Supprimer le lien CorOgSite
        try:
            cor_og_site = CorOgSite.objects.get(id_site=site, uuid_og=organisme)
            cor_og_site.delete()
        except CorOgSite.DoesNotExist:
            # Le lien n'existe plus, on continue quand meme
            pass

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_referent_validation(validation_request, validator, comment=None):
        """
        Approuve une demande de devenir referent et met a jour la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'referent_validation':
            raise ValueError("Cette demande n'est pas une demande de referent")

        site = validation_request.target_site
        requester = validation_request.requester

        if not site or not requester:
            raise ValueError("Site ou demandeur manquant")

        # Verifier que l'utilisateur est bien lie au site
        try:
            cor_role_site = CorRoleSite.objects.get(id_site=site, id_role=requester)
        except CorRoleSite.DoesNotExist:
            raise ValueError("L'utilisateur n'est pas lie a ce site")

        # Mettre a jour le statut referent
        cor_role_site.referent = True
        cor_role_site.referent_valid = True
        cor_role_site.save()

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_invite_org_to_site(validation_request, validator, comment=None):
        """
        Approuve une invitation d'organisme vers un site et cree la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'invite_org_to_site':
            raise ValueError("Cette demande n'est pas une invitation d'organisme")

        site = validation_request.target_site
        organisme = validation_request.requested_organisme

        if not site or not organisme:
            raise ValueError("Site ou organisme manquant")

        # Creer le lien CorOgSite (non principal par defaut)
        CorOgSite.objects.get_or_create(
            id_site=site,
            uuid_og=organisme,
            defaults={
                'principal': False,
            }
        )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_invite_user_to_site(validation_request, validator, comment=None):
        """
        Approuve une invitation d'utilisateur vers un site et cree la liaison.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'invite_user_to_site':
            raise ValueError("Cette demande n'est pas une invitation d'utilisateur")

        site = validation_request.target_site
        user = validation_request.target_user

        if not site or not user:
            raise ValueError("Site ou utilisateur manquant")

        # Creer le lien CorRoleSite (non referent par defaut)
        # Note: Le signal post_save sur CorRoleSite notifiera automatiquement l'utilisateur
        CorRoleSite.objects.get_or_create(
            id_site=site,
            id_role=user,
            defaults={
                'referent': False,
                'referent_valid': False,
                'conservateur': False,
            }
        )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le demandeur (l'admin qui a cree l'invitation)
        NotificationService.notify_validation_result(validation_request, approved=True)

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_site_creation(validation_request, validator, comment=None, override_referent=None, notify_requester=True):
        """
        Approuve une creation de site et active le site.
        Le createur devient referent ou simple utilisateur selon request_as_referent.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve
            comment: Commentaire optionnel
            override_referent: Si defini, surcharge request_as_referent (bool)
            notify_requester: Si False, ne notifie pas le demandeur (cas de la
                validation automatique où le créateur est lui-même validateur).
        """
        if validation_request.request_type != 'site_creation':
            raise ValueError("Cette demande n'est pas une creation de site")

        site = validation_request.target_site
        requester = validation_request.requester

        if not site or not requester:
            raise ValueError("Site ou createur manquant")

        # Determiner si l'utilisateur devient referent
        if override_referent is not None:
            is_referent = override_referent
        else:
            is_referent = validation_request.request_as_referent

        # Activer le site
        site.active = True
        site.save(update_fields=['active'])

        # Creer ou mettre a jour CorRoleSite avec le createur
        CorRoleSite.objects.update_or_create(
            id_site=site,
            id_role=requester,
            defaults={
                'referent': is_referent,
                'referent_valid': is_referent,
                'conservateur': False,
            }
        )

        # Lier l'organisme du createur au site si pas deja fait
        if requester.id_organisme:
            # Verifier si un organisme principal existe deja
            has_principal = CorOgSite.objects.filter(id_site=site, principal=True).exists()
            CorOgSite.objects.get_or_create(
                id_site=site,
                uuid_og=requester.id_organisme,
                defaults={
                    'principal': not has_principal,  # Premier organisme = principal
                }
            )

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier le createur (sauf en validation automatique où il agit lui-même)
        if notify_requester:
            if is_referent:
                message = f"Votre site \"{site.nom_site}\" a ete valide. Vous en etes maintenant le referent."
            else:
                message = f"Votre site \"{site.nom_site}\" a ete valide. Vous avez acces au site en tant qu'utilisateur."

            NotificationService.create_notification(
                recipient=requester,
                notification_type='validation_approved',
                title="Site valide",
                message=message,
                priority='high',
                related_site=site,
                action_url=f'/sites/{site.id_site}',
                send_email=True
            )

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_admin_deactivation(validation_request, validator, comment=None):
        """
        Approuve une demande de desactivation d'admin_og et desactive l'utilisateur.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve (doit etre super_admin)
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'admin_deactivation':
            raise ValueError("Cette demande n'est pas une desactivation d'admin")

        target_user = validation_request.target_user
        if not target_user:
            raise ValueError("Utilisateur cible manquant")

        # Verifier que le validateur est super_admin
        if not validator.is_super_admin():
            raise ValueError("Seul un super administrateur peut approuver cette demande")

        # Desactiver l'utilisateur cible
        target_user.active = False
        target_user.save(update_fields=['active'])

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier l'utilisateur desactive
        NotificationService.create_notification(
            recipient=target_user,
            notification_type='account_deactivated',
            title="Votre compte a ete desactive",
            message=f"Suite a une demande de {validation_request.requester}, "
                    f"votre compte administrateur a ete desactive par un super administrateur.",
            priority='critical',
            related_user=validator,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier le demandeur
        NotificationService.create_notification(
            recipient=validation_request.requester,
            notification_type='validation_approved',
            title="Demande de désactivation approuvée",
            message=f"Votre demande de désactivation de {target_user} a été approuvée.",
            priority='high',
            related_user=target_user,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def apply_admin_role_change(target_user, actor, promote, comment=None):
        """
        Applique **directement** un changement de rôle admin_og (#655).

        Un super administrateur est le validateur final de ce type de demande :
        lui faire déposer une demande qu'il ira ensuite approuver lui-même est un
        aller-retour sans destinataire. On applique donc le changement tout de
        suite, en conservant la trace sous forme de ``ValidationRequest`` déjà
        approuvée (l'historique des changements de rôle reste consultable au
        même endroit que les demandes ordinaires).

        Args:
            target_user: Role dont le niveau change.
            actor: Role qui agit (doit être super_admin).
            promote: True pour promouvoir en admin_og, False pour rétrograder.
            comment: Motif optionnel.

        Returns:
            La ``ValidationRequest`` approuvée qui trace l'opération.
        """
        from .models import ValidationRequest

        if not actor.is_super_admin():
            raise ValueError("Seul un super administrateur peut modifier un rôle directement")

        expected = 'utilisateur' if promote else 'admin_og'
        if target_user.role_level != expected:
            raise ValueError(
                "Cet utilisateur n'est pas un utilisateur simple"
                if promote else "Cet utilisateur n'est pas un admin_og"
            )

        validation_request = ValidationRequest.objects.create(
            request_type='admin_promotion' if promote else 'admin_demotion',
            status='pending',
            requester=actor,
            target_user=target_user,
            requested_organisme=target_user.id_organisme,
            justification=comment or '',
        )

        target_user.role_level = 'admin_og' if promote else 'utilisateur'
        target_user.save(update_fields=['role_level'])

        validation_request.approve(actor, comment)

        actor_name = f"{actor.prenom_role or ''} {actor.nom_role or ''}".strip() or actor.email
        if promote:
            title = "Vous êtes maintenant administrateur"
            message = (
                f"{actor_name} vous a promu administrateur de votre organisme."
            )
        else:
            title = "Changement de rôle"
            message = (
                f"{actor_name} vous a retiré vos droits d'administrateur d'organisme."
            )

        NotificationService.create_notification(
            recipient=target_user,
            notification_type='role_changed',
            title=title,
            message=message,
            priority='high',
            related_user=actor,
            related_validation=validation_request,
            send_email=True
        )

        return validation_request

    @staticmethod
    def approve_admin_promotion(validation_request, validator, comment=None):
        """
        Approuve une demande de promotion d'un utilisateur en admin_og.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve (doit etre super_admin)
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'admin_promotion':
            raise ValueError("Cette demande n'est pas une promotion admin_og")

        target_user = validation_request.target_user
        if not target_user:
            raise ValueError("Utilisateur cible manquant")

        # Verifier que le validateur est super_admin
        if not validator.is_super_admin():
            raise ValueError("Seul un super administrateur peut approuver cette demande")

        # Verifier que l'utilisateur est bien utilisateur simple
        if target_user.role_level != 'utilisateur':
            raise ValueError("Cet utilisateur n'est pas un utilisateur simple")

        # Promouvoir l'utilisateur en admin_og
        target_user.role_level = 'admin_og'
        target_user.save(update_fields=['role_level'])

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier l'utilisateur promu
        NotificationService.create_notification(
            recipient=target_user,
            notification_type='role_changed',
            title="Vous êtes maintenant administrateur",
            message=f"Suite à une demande de {validation_request.requester}, "
                    f"vous avez été promu administrateur de votre organisme.",
            priority='high',
            related_user=validator,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier le demandeur
        NotificationService.create_notification(
            recipient=validation_request.requester,
            notification_type='validation_approved',
            title="Demande de promotion approuvée",
            message=f"Votre demande de promotion de {target_user} en administrateur a été approuvée.",
            priority='high',
            related_user=target_user,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def approve_admin_demotion(validation_request, validator, comment=None):
        """
        Approuve une demande de retrogradation d'un admin_og en utilisateur simple.

        Args:
            validation_request: ValidationRequest
            validator: Role qui approuve (doit etre super_admin)
            comment: Commentaire optionnel
        """
        if validation_request.request_type != 'admin_demotion':
            raise ValueError("Cette demande n'est pas une retrogradation admin_og")

        target_user = validation_request.target_user
        if not target_user:
            raise ValueError("Utilisateur cible manquant")

        # Verifier que le validateur est super_admin
        if not validator.is_super_admin():
            raise ValueError("Seul un super administrateur peut approuver cette demande")

        # Verifier que l'utilisateur est bien admin_og
        if target_user.role_level != 'admin_og':
            raise ValueError("Cet utilisateur n'est pas un admin_og")

        # Retrograder l'utilisateur en utilisateur simple
        target_user.role_level = 'utilisateur'
        target_user.save(update_fields=['role_level'])

        # Approuver la demande
        validation_request.approve(validator, comment)

        # Notifier l'utilisateur retrograde
        NotificationService.create_notification(
            recipient=target_user,
            notification_type='role_changed',
            title="Changement de rôle",
            message=f"Suite à une demande de {validation_request.requester}, "
                    f"vous n'êtes plus administrateur de votre organisme.",
            priority='high',
            related_user=validator,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier le demandeur
        NotificationService.create_notification(
            recipient=validation_request.requester,
            notification_type='validation_approved',
            title="Demande de rétrogradation approuvée",
            message=f"Votre demande de rétrogradation de {target_user} a été approuvée.",
            priority='high',
            related_user=target_user,
            related_validation=validation_request,
            send_email=True
        )

        # Notifier les autres validateurs
        NotificationService.notify_other_validators(validation_request, validator, approved=True)

    @staticmethod
    def reject_request(validation_request, validator, comment):
        """
        Rejette une demande.

        Args:
            validation_request: ValidationRequest
            validator: Role qui rejette
            comment: Commentaire (obligatoire)
        """
        # Pour les inscriptions, sauvegarder les infos pour notifier les autres validateurs
        requester_info_for_notification = None
        if validation_request.request_type == 'user_registration':
            if hasattr(validation_request, 'pending_user'):
                pending = validation_request.pending_user
                requester_info_for_notification = f"{pending.get_full_name()} ({pending.email})"

        validation_request.reject(validator, comment)

        # Pour les inscriptions rejetees
        if validation_request.request_type == 'user_registration':
            if hasattr(validation_request, 'pending_user'):
                pending = validation_request.pending_user
                # Envoyer email de rejet — #831 : seulement si le rejet est validé.
                from .tasks import mettre_en_file_apres_commit, send_registration_rejected_email
                mettre_en_file_apres_commit(send_registration_rejected_email, pending.email, comment)

                # NOTE: On garde le PendingUser pour les rejets (pas de Role a lier)
                # Ceci permet d'acceder au nom via validation_request.pending_user

            # Notifier les autres validateurs
            if requester_info_for_notification:
                NotificationService._notify_other_validators_registration(
                    validation_request, validator, requester_info_for_notification, approved=False
                )
        else:
            # Notifier le demandeur
            NotificationService.notify_validation_result(validation_request, approved=False)

            # Notifier les autres validateurs
            NotificationService.notify_other_validators(validation_request, validator, approved=False)

            # Rejet d'une création de site : le site, créé inactif en attendant
            # la validation, est supprimé (comme à l'annulation, #467) ; sinon il
            # reste affiché dans Administration › Sites. Il est gardé s'il porte
            # déjà des données (plans, actions, responsabilités) : les plans
            # liés sont alors signalés pour être réassignés.
            if validation_request.request_type == 'site_creation':
                site = validation_request.target_site
                if site and not site.active:
                    if ValidationService._site_refuse_supprimable(site):
                        # La demande part en cascade (target_site CASCADE) ; la
                        # notification au demandeur reste (SET_NULL), le journal
                        # d'activité a déjà noté le refus.
                        site.delete()
                    else:
                        NotificationService.notify_plans_need_reassignment(
                            site=site,
                            organisme=validation_request.requested_organisme
                        )

        # Cascade : une demande de création d'organisme et l'inscription liée
        # vont de pair (compte non plaçable sans organisme). Rejeter l'une rejette
        # l'autre. Les gardes is_pending()/status='pending' stoppent la récursion.
        if validation_request.request_type == 'organisme_creation':
            linked = validation_request.related_request
            if linked and linked.is_pending():
                ValidationService.reject_request(linked, validator, comment)
        elif validation_request.request_type == 'user_registration':
            for linked in validation_request.linked_requests.filter(
                request_type='organisme_creation', status='pending'
            ):
                ValidationService.reject_request(linked, validator, comment)
