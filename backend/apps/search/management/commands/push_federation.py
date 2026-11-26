"""
Dépose l'index de cette instance sur le hub d'exploration (#636).

Une publication se fait en trois temps — ouvrir un lot, déposer N pages,
basculer — parce que le hub purge à la bascule ce qui n'a pas été revu. Purger
au fil de l'eau viderait le hub de tout ce qui n'est pas encore arrivé si le
réseau tombe en milieu d'envoi.

**En cas d'échec, le lot est abandonné plutôt que basculé.** Un état partiel
basculé dépublierait du contenu parfaitement valide ; un lot abandonné ne
détruit rien et laisse en place la publication précédente, un peu vieille mais
complète. Entre « incomplet » et « périmé », c'est périmé qui est récupérable.

Usage :
    python manage.py push_federation                  # publie tout
    python manage.py push_federation --dry-run        # construit sans envoyer
    python manage.py push_federation --page-size 5    # pages plus petites
    python manage.py push_federation --sans-fiche     # index seul, sans fiches
    python manage.py push_federation --origine nuit   # (tâche planifiée)

Chaque exécution réelle laisse une ligne dans l'historique des publications
(`PublicationHub`, #698) — réussie, en échec ou ignorée — que la page
Administration > Paramètres affiche. Un `--dry-run` n'en laisse aucune.
"""

import json

import requests
from django.core.management.base import BaseCommand, CommandError

from apps.search import identite
from apps.search.models import PublicationHub
from apps.search.push import (
    FORMAT_VERSION, charge_utile, partage_active, plans_a_publier,
)
from apps.search.raccordement import hub_url, jeton_depot
from apps.search.serializers import prefetch_sites

#: Petit par défaut : chaque plan emporte sa fiche rendue, qui mobilise plusieurs
#: centaines d'objets. Une page de 500 comme pour un index nu produirait des
#: charges utiles de plusieurs dizaines de mégaoctets.
TAILLE_PAGE = 10

#: Une publication complète peut être longue ; le hub, lui, n'a qu'à écrire.
DELAI = 120



class HubIndisponible(CommandError):
    """
    Le hub ne peut pas recevoir le dépôt maintenant (#701) : il demande de
    revenir plus tard (429), il est en panne (5xx) ou injoignable.

    Distincte d'un refus (jeton invalide, charge utile rejetée) : là, réessayer
    plus tard a un sens. ``retry_after`` est le délai demandé par le hub
    (en-tête ``Retry-After``, en secondes), ou ``None``.
    """

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(reponse):
    try:
        return int(reponse.headers.get('Retry-After'))
    except (TypeError, ValueError):
        return None

class Command(BaseCommand):
    help = "Dépose l'index de cette instance sur le hub d'exploration"

    def add_arguments(self, parser):
        parser.add_argument(
            '--hub', help="URL du hub (défaut : CICADA_HUB_URL, sinon celle de l'adhésion)",
        )
        parser.add_argument(
            '--token', help="Jeton de dépôt (défaut : CICADA_HUB_PUSH_TOKEN, sinon celui de l'adhésion)",
        )
        parser.add_argument(
            '--origine', choices=[
                PublicationHub.ORIGINE_MANUELLE, PublicationHub.ORIGINE_NUIT,
                PublicationHub.ORIGINE_RELANCE,
            ], default=PublicationHub.ORIGINE_MANUELLE,
            help="Origine inscrite dans l'historique des publications (défaut : manuelle)",
        )
        parser.add_argument(
            '--page-size', type=int, default=TAILLE_PAGE,
            help=f"Nombre de plans par page (défaut : {TAILLE_PAGE})",
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help="Construit les charges utiles sans rien envoyer",
        )
        parser.add_argument(
            '--sans-fiche', action='store_true',
            help="N'envoie pas les fiches rendues (dépôt plus rapide, fiches "
                 "distantes indisponibles côté hub)",
        )

    def handle(self, *args, **options):
        self.origine = options['origine']
        self.dry_run = options['dry_run']
        # Une publication part sous l'identité du moment, relue en base.
        identite.oublier()
        try:
            self._publier(options)
        except Exception as erreur:
            # L'échec est consigné avant de remonter : la tâche de nuit n'a
            # pas de témoin, et le journal Celery n'est lu par personne. Le
            # message d'une `CommandError` est déjà rédigé pour un humain.
            self._historiser(PublicationHub.RESULTAT_ECHEC, message=str(erreur))
            raise

    def _historiser(self, resultat, **valeurs):
        if self.dry_run:
            return
        PublicationHub.enregistrer(self.origine, resultat, **valeurs)

    def _publier(self, options):
        self.stdout.write(self.style.MIGRATE_HEADING(
            f"=== DÉPÔT VERS LE HUB — instance « {identite.instance_id()} » ==="
        ))

        if not partage_active():
            # Refus franc plutôt que dépôt silencieux. La commande peut être
            # appelée par une tâche planifiée : si elle publiait malgré un
            # partage désactivé, la décision de la structure serait contournée
            # par une automatisation que personne ne relit.
            raise CommandError(
                "Le partage avec l'exploration nationale est désactivé sur cette "
                "instance : rien n'est publié. Un super administrateur peut "
                "l'activer dans les paramètres. Pour retirer des données déjà "
                "publiées, utiliser « retrait_federation »."
            )

        self.hub = (options['hub'] or hub_url()).rstrip('/')
        self.jeton = options['token'] or jeton_depot()
        avec_fiche = not options['sans_fiche']

        # Le nom de l'instance accompagne chaque plan publié : c'est lui, et
        # non l'identifiant technique, qui s'affiche chez les autres structures
        # comme provenance. Sans nom, rien ne part.
        if not (identite.libelle() or '').strip():
            raise CommandError(
                "Cette instance n'a pas de nom : c'est ce nom qui s'affiche chez "
                "les autres structures comme provenance de vos plans. "
                "Renseignez-le dans Administration > Paramètres > Exploration "
                "fédérée (ou CICADA_INSTANCE_LABEL) avant de publier."
            )

        if not self.dry_run:
            if not self.hub:
                raise CommandError(
                    "Aucun hub configuré. Renseignez CICADA_HUB_URL ou --hub, "
                    "ou demandez l'adhésion depuis Administration > Paramètres."
                )
            if not self.jeton:
                raise CommandError(
                    "Aucun jeton de dépôt. Renseignez CICADA_HUB_PUSH_TOKEN "
                    "ou --token, ou faites accepter l'adhésion de l'instance."
                )

        plans = plans_a_publier().prefetch_related(prefetch_sites())
        total = plans.count()
        self.stdout.write(f"  {total} plan(s) explorable(s) à publier.")
        if not total:
            self.stdout.write(self.style.WARNING(
                "  Rien à publier. Un dépôt vide DÉPUBLIERAIT tout ce que le hub "
                "connaît de cette instance : le lot n'est pas ouvert."
            ))
            self._historiser(
                PublicationHub.RESULTAT_IGNOREE,
                message="Rien à publier : aucun plan explorable.",
            )
            return

        self._verifier_index(total)

        lot = None if self.dry_run else self._ouvrir()
        try:
            envoyes = self._deposer_pages(plans, options['page_size'], avec_fiche, lot)
        except Exception as erreur:
            if lot:
                self._abandonner(lot)
                self.stderr.write(self.style.ERROR(
                    f"  Lot {lot} abandonné : la publication précédente reste en "
                    f"place, complète."
                ))
            if isinstance(erreur, HubIndisponible):
                # #701 — la tâche de nuit réessaiera : le motif doit survivre.
                raise HubIndisponible(
                    f"Dépôt interrompu : {erreur}", retry_after=erreur.retry_after,
                ) from erreur
            raise CommandError(f"Dépôt interrompu : {erreur}") from erreur

        if self.dry_run:
            self.stdout.write(self.style.SUCCESS(
                f"  [dry-run] {envoyes} plan(s) construits, rien envoyé."
            ))
            return

        if not partage_active():
            # Décoché pendant le dépôt : basculer republierait des plans que la
            # structure vient de retirer (le retrait est déjà parti au hub).
            self._abandonner(lot)
            raise CommandError(
                "Le partage a été désactivé pendant la publication : le lot est "
                "abandonné, rien n'est republié."
            )
        resultat = self._basculer(lot)
        self._historiser(
            PublicationHub.RESULTAT_REUSSIE,
            plans=resultat.get('plans_recus', 0),
            documents=resultat.get('contenus_recus', 0),
            depublies=resultat.get('plans_purges', 0),
        )
        from apps.search.raccordement import publication_reussie

        if publication_reussie():
            self.stdout.write("  Première publication : l'exploration nationale est ouverte.")
        self.stdout.write(self.style.SUCCESS(
            f"  {resultat['plans_recus']} plan(s) et "
            f"{resultat['contenus_recus']} document(s) publiés, "
            f"{resultat['plans_purges']} plan(s) dépublié(s)."
        ))

    # ------------------------------------------------------------------ #

    def _verifier_index(self, total_plans):
        """
        Refuse de publier des plans dont le contenu ne serait pas trouvé.

        La charge utile ne retient que les lignes d'index portant l'identité de
        cette instance. Si l'index a été construit sous une autre — identité
        changée, ou restée vide avant d'être renseignée — la publication
        réussirait en déposant des plans **sans aucun document**. L'exploration
        les afficherait alors en mode « plan », mais aucune recherche de contenu
        ne les trouverait : un échec silencieux, et difficile à relier à sa
        cause des semaines plus tard.
        """
        from apps.search.models import ContenuIndexe

        moi = identite.instance_id()
        if ContenuIndexe.objects.filter(instance_id=moi).exists():
            return

        autres = sorted(
            ContenuIndexe.objects
            .exclude(instance_id=moi)
            .values_list('instance_id', flat=True)
            .distinct()
        )
        if not autres:
            raise CommandError(
                f"L'index local est vide alors que {total_plans} plan(s) sont "
                f"explorables. Lancez `rebuild_search_index` avant de publier."
            )

        etiquettes = ', '.join(repr(autre) for autre in autres)
        raise CommandError(
            f"Aucun document indexé pour l'instance « {moi} », mais l'index en "
            f"contient pour : {etiquettes}. L'identité de l'instance a changé "
            f"depuis l'indexation. Lancez `rebuild_search_index --purge` pour "
            f"réindexer sous la nouvelle identité."
        )

    def _entetes(self):
        return {
            'X-Federation-Token': self.jeton,
            'Content-Type': 'application/json',
        }

    def _appel(self, methode, chemin, corps=None):
        try:
            reponse = requests.request(
                methode, f"{self.hub}{chemin}",
                headers=self._entetes(),
                data=json.dumps(corps) if corps is not None else None,
                allow_redirects=False, timeout=DELAI,
            )
        except requests.RequestException as erreur:
            raise HubIndisponible(f"{methode} {chemin} → hub injoignable : {erreur}") from erreur
        if reponse.status_code == 429 or reponse.status_code >= 500:
            raise HubIndisponible(
                f"{methode} {chemin} → {reponse.status_code} : {reponse.text[:500]}",
                retry_after=_retry_after(reponse),
            )
        if reponse.status_code >= 400:
            raise RuntimeError(
                f"{methode} {chemin} → {reponse.status_code} : {reponse.text[:500]}"
            )
        # #847 — une redirection ou une page HTML (maintenance du hub ou de son
        # proxy) n'est pas un refus : le hub n'est pas en état de recevoir.
        if reponse.status_code >= 300:
            raise HubIndisponible(
                f"{methode} {chemin} → redirection {reponse.status_code} "
                f"vers {reponse.headers.get('Location', '?')}")
        if not reponse.content:
            return {}
        try:
            return reponse.json()
        except ValueError as erreur:
            raise HubIndisponible(
                f"{methode} {chemin} → réponse illisible : {reponse.text[:200]}") from erreur

    def _ouvrir(self):
        # L'instance se nomme à l'ouverture du lot, en plus de s'authentifier.
        # Le hub n'a autrement que l'identifiant technique à afficher devant un
        # résultat distant, et « rnf » ne dit pas à un gestionnaire de quelle
        # structure vient le plan qu'il consulte. Le libellé n'autorise rien :
        # l'émetteur reste déduit du jeton.
        corps = self._appel(
            'POST', '/api/federation/lots/', {
                'format_version': FORMAT_VERSION,
                'libelle': identite.libelle(),
                'url_publique': identite.url_publique(),
            }
        )
        self.stdout.write(f"  Lot {corps['lot_id']} ouvert.")
        return corps['lot_id']

    def _deposer_pages(self, plans, taille, avec_fiche, lot):
        envoyes = 0
        page = []

        # `iterator()` pour ne pas charger les ~4 400 plans en mémoire, chacun
        # traînant son arborescence prefetchée.
        for plan in plans.iterator(chunk_size=taille):
            page.append(charge_utile(plan, avec_fiche=avec_fiche))
            if len(page) >= taille:
                envoyes += self._deposer(page, lot)
                page = []

        if page:
            envoyes += self._deposer(page, lot)
        return envoyes

    def _deposer(self, page, lot):
        if self.dry_run:
            self.stdout.write(f"    [dry-run] page de {len(page)} plan(s)")
            return len(page)
        # Relu à chaque page : une publication dure (jusqu'à deux heures), et
        # le consentement peut être retiré entre-temps.
        if not partage_active():
            raise CommandError("Le partage a été désactivé pendant la publication.")

        corps = self._appel(
            'POST', f'/api/federation/lots/{lot}/plans/', {'plans': page}
        )
        self.stdout.write(
            f"    page de {corps['plans_recus']} plan(s), "
            f"{corps['contenus_recus']} document(s)"
        )
        return corps['plans_recus']

    def _basculer(self, lot):
        return self._appel('POST', f'/api/federation/lots/{lot}/bascule/')

    def _abandonner(self, lot):
        try:
            self._appel('DELETE', f'/api/federation/lots/{lot}/')
        except Exception as erreur:  # noqa: BLE001 — on est déjà en train d'échouer
            # Un lot non abandonné n'est pas grave : il n'a jamais été basculé,
            # donc il n'a rien purgé. Il expire.
            self.stderr.write(self.style.WARNING(
                f"  Abandon du lot {lot} impossible ({erreur}) — sans effet : "
                f"un lot non basculé ne purge rien."
            ))
