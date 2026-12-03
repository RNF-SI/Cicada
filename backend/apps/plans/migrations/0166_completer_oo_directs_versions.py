"""#931 — versions créées avant le correctif : les objectifs opérationnels
rattachés directement à un enjeu / FCR (#337), sans pression, n'étaient pas
recopiés par la création d'une version, ni leurs résultats attendus,
indicateurs, métriques et actions.

- **Version en brouillon** : les OO directs de la version précédente qui lui
  manquent sont recopiés, avec leur sous-arbre et leurs actions (programmation,
  sites, types complémentaires, financements ; jamais de suivi), comme le fait
  désormais la création d'une version. Ses référents en sont prévenus.
- **Version validée ou modifiée** : rien n'est modifié ; ses référents sont
  prévenus des OO absents. Une version archivée n'est pas signalée.

Le FCR de la version se retrouve par son libellé (unique dans un plan) : un
plan qui n'est pas une copie de son parent (aucun libellé commun) n'est pas
touché. Un OO déjà présent sous ce FCR (même libellé) n'est pas recopié : la
migration ne fait rien sur une instance saine et se rejoue sans effet.

Un OO qui avait aussi une pression était bien recopié, mais son rattachement
direct pointait encore sur le FCR de la version précédente : il est reposé sur
le FCR de sa propre version.

Copie **figée** : écrite avec les modèles de cet état, elle ne suit pas les
évolutions de ``PlanDuplicationService`` (``services.py``), qui fait foi pour
les nouvelles versions. Retour : rien à défaire.
"""
import uuid

from django.db import migrations

URL_ARBORESCENCE = '/plans/{slug}/tableau-d-arborescence'


def _cle(texte):
    return (texte or '').strip().casefold()


def _cloner(ancien, **valeurs):
    """Clone d'une instance (modèle historique) : nouvel identifiant, champs
    d'audit conservés, origine et séries comme dans PlanDuplicationService."""
    # Construit par la classe historique : ``copy.copy`` d'une instance de
    # modèle passe par ``Model.__reduce__``, qui résout la classe dans le
    # registre global et rend une instance du modèle ACTUEL (colonnes
    # postérieures à cette migration comprises).
    modele = type(ancien)
    nouveau = modele(**{f.attname: getattr(ancien, f.attname) for f in modele._meta.concrete_fields})
    nouveau.pk = None
    champs = {f.name for f in ancien._meta.concrete_fields}
    if 'origine' in champs:
        nouveau.origine = None
    if 'uuid_serie' in champs and valeurs.get('origine') is None:
        nouveau.uuid_serie = uuid.uuid4()
    for nom, valeur in valeurs.items():
        # Clés étrangères posées par identifiant : les modèles historiques ne
        # se reconnaissent pas toujours d'un rendu de l'état à l'autre.
        champ = ancien._meta.get_field(nom)
        if champ.is_relation:
            setattr(nouveau, champ.attname, getattr(valeur, 'pk', valeur))
        else:
            setattr(nouveau, nom, valeur)
    nouveau.save()
    return nouveau


class Reparation:
    def __init__(self, apps):
        self.m = lambda nom, app='plans': apps.get_model(app, nom)  # noqa: E731
        self.OO = self.m('ObjectifOperationnel')
        self.Enjeu = self.m('Enjeu')
        self.Operation = self.m('Operation')
        self.Indicateur = self.m('Indicateur')
        self.Notification = self.m('Notification', 'notifications')

    # ------------------------------------------------------------------ lecture
    def ancetres(self, plan):
        vus, courant = {plan.pk}, plan.plan_parent
        while courant is not None and courant.pk not in vus:
            vus.add(courant.pk)
            yield courant
            courant = courant.plan_parent

    def manquants(self, plan):
        """[(FCR de la version, FCR source, [OO directs absents])]."""
        resultat = []
        for fcr in self.Enjeu.objects.filter(id_pg=plan).order_by('ordre', 'id_enjeu'):
            presents = {_cle(libelle) for libelle in
                        self.OO.objects.filter(id_enjeu=fcr).values_list("libelle", flat=True)}
            for ancetre in self.ancetres(plan):
                source = self.Enjeu.objects.filter(id_pg=ancetre, libelle=fcr.libelle).first()
                if source is None:
                    break
                directs = list(self.OO.objects.filter(id_enjeu=source, pressions__isnull=True)
                               .order_by('ordre', 'id_oo'))
                if directs:
                    absents = [oo for oo in directs if _cle(oo.libelle) not in presents]
                    if absents:
                        resultat.append((fcr, source, absents))
                    break
        return resultat

    def indicateurs_du_plan(self, plan):
        indicateurs = self.Indicateur.objects
        ids = set(indicateurs.filter(id_ne__id_olt__id_enjeu__id_pg=plan).values_list('pk', flat=True))
        ids |= set(indicateurs.filter(id_resultat_attendu__id_oo__id_enjeu__id_pg=plan).values_list('pk', flat=True))
        ids |= set(indicateurs.filter(id_resultat_attendu__id_oo__pressions__id_facteur_influence__enjeux__id_pg=plan)
                   .values_list('pk', flat=True))
        return ids

    def actions_du_plan(self, plan):
        inds = self.indicateurs_du_plan(plan)
        actions = self.Operation.objects
        ids = set(actions.filter(id_indicateur_id__in=inds).values_list('pk', flat=True))
        ids |= set(actions.filter(metriques__id_indicateur_id__in=inds).values_list('pk', flat=True))
        ids |= set(actions.filter(id_suivi__id_pg=plan).values_list('pk', flat=True))
        return ids

    # -------------------------------------------------------------------- copie
    def copier_indicateur(self, ancien, cartes, **parent):
        nouveau = _cloner(ancien, origine=ancien, **parent)
        cartes['indicateurs'][ancien.pk] = nouveau
        for cor in self.m('CorIndicateurGeologie').objects.filter(id_indicateur=ancien):
            _cloner(cor, id_indicateur=nouveau)
        for metrique in self.m('Metrique').objects.filter(id_indicateur=ancien):
            copie = _cloner(metrique, id_indicateur=nouveau, origine=metrique)
            cartes['metriques'][metrique.pk] = copie
            for bloc in self.m('MetriqueScoreBlock').objects.filter(id_metrique=metrique):
                _cloner(bloc, id_metrique=copie)

    def copier_oo(self, ancien, fcr, source, cartes):
        nouveau = _cloner(ancien, id_enjeu=fcr)
        for cor in self.m('CorOoEnjeu').objects.filter(id_oo=ancien, id_enjeu=source):
            self.m('CorOoEnjeu').objects.get_or_create(id_oo_id=nouveau.pk, id_enjeu_id=fcr.pk,
                                                      defaults={'ordre': cor.ordre})
        for ra in self.m('ResultatAttendu').objects.filter(id_oo=ancien):
            copie_ra = _cloner(ra, id_oo=nouveau)
            for ind in self.Indicateur.objects.filter(id_resultat_attendu=ra):
                self.copier_indicateur(ind, cartes, id_ne=None, id_resultat_attendu=copie_ra)

    def financeur(self, plan, nom, id_categorie_id, categorie_libre):
        Financeur = self.m('Financeur')
        nom = (nom or '').strip()
        libre = '' if id_categorie_id else (categorie_libre or '').strip()
        return (Financeur.objects.filter(id_pg_id=plan.pk, nom__iexact=nom, id_categorie_id=id_categorie_id,
                                         categorie_libre__iexact=libre).first()
                or Financeur.objects.create(id_pg_id=plan.pk, nom=nom, id_categorie_id=id_categorie_id,
                                            categorie_libre=libre))

    def copier_actions(self, plan, cartes):
        m = self.m
        inds, mets = cartes['indicateurs'], cartes['metriques']
        actions = self.Operation.objects
        a_copier = set(actions.filter(id_indicateur_id__in=inds.keys()).values_list('pk', flat=True))
        a_copier |= set(actions.filter(metriques__id_metrique__in=mets.keys()).values_list('pk', flat=True))
        deja = {op.origine_id: op for op in actions.filter(pk__in=self.actions_du_plan(plan), origine_id__in=a_copier)}
        suivis = {_cle(s.intitule): s for s in m('SuiviInventaire').objects.filter(id_pg=plan)}
        postes = {p.origine_id: p for p in m('Poste').objects.filter(id_pg=plan, origine__isnull=False)}
        copiees = 0
        for ancienne in actions.filter(pk__in=a_copier).order_by('ordre', 'pk'):
            liens = [mets[c.id_metrique_id] for c in m('CorOperationMetrique').objects.filter(id_operation=ancienne)
                     if c.id_metrique_id in mets]
            if ancienne.pk in deja:
                # Action déjà recopiée par un autre chemin : seules ses métriques
                # du sous-arbre perdu lui manquent.
                for metrique in liens:
                    m('CorOperationMetrique').objects.get_or_create(id_operation_id=deja[ancienne.pk].pk,
                                                                    id_metrique_id=metrique.pk)
                continue
            valeurs = {'origine': ancienne}
            if ancienne.id_indicateur_id:
                valeurs['id_indicateur'] = inds.get(ancienne.id_indicateur_id)
            if ancienne.id_suivi_id:
                valeurs['id_suivi'] = suivis.get(_cle(ancienne.id_suivi.intitule))
            nouvelle = _cloner(ancienne, **valeurs)
            copiees += 1
            for metrique in liens:
                m('CorOperationMetrique').objects.create(id_operation_id=nouvelle.pk, id_metrique_id=metrique.pk)
            for cor in m('CorOperationSite').objects.filter(id_operation=ancienne):
                m('CorOperationSite').objects.create(id_operation_id=nouvelle.pk, id_site_id=cor.id_site_id)
            for cor in m('CorOperationTypeAction').objects.filter(id_operation=ancienne):
                m('CorOperationTypeAction').objects.create(
                    id_operation_id=nouvelle.pk, id_type_action_id=cor.id_type_action_id, ordre=cor.ordre)
            # Gestionnaire de base des modèles historiques : la ligne globale
            # (sans année, #735) est comprise.
            for annee in m('OperationAnnee').objects.filter(id_operation=ancienne):
                copie_annee = _cloner(annee, id_operation=nouvelle)
                for org in m('OperationAnneeOrganisme').objects.filter(id_operation_annee=annee):
                    _cloner(org, id_operation_annee=copie_annee)
                for rh in m('OperationAnneeRH').objects.filter(id_operation_annee=annee):
                    _cloner(rh, id_operation_annee=copie_annee, id_poste=postes.get(rh.id_poste_id))
            for fin in m('FinanceOperation').objects.filter(id_operation=ancienne).select_related('id_financeur'):
                valeurs_fin = {'id_operation': nouvelle}
                if fin.id_financeur_id:
                    f = fin.id_financeur
                    valeurs_fin['id_financeur'] = self.financeur(plan, f.nom, f.id_categorie_id, f.categorie_libre)
                _cloner(fin, **valeurs_fin)
        return copiees

    # --------------------------------------------------------------- prévenir
    def prevenir(self, plan, titre, message):
        for referent in plan.referents.all():
            self.Notification.objects.create(
                recipient_id=referent.pk, notification_type='info', title=titre[:255], message=message,
                priority='medium', related_plan_id=plan.pk,
                action_url=URL_ARBORESCENCE.format(slug=plan.slug),
            )

    # ------------------------------------------------------------- réparation
    def rattachements_croises(self):
        """OO recopié par sa pression dont le rattachement direct pointe encore
        sur le FCR d'un autre plan : reposé sur le FCR de même libellé de son
        plan, sinon retiré."""
        reposes = 0
        for oo in self.OO.objects.filter(id_enjeu__isnull=False, pressions__isnull=False).distinct():
            plans = set(oo.pressions.values_list('id_facteur_influence__enjeux__id_pg', flat=True))
            plans.discard(None)
            if not plans or oo.id_enjeu.id_pg_id in plans:
                continue
            cible = self.Enjeu.objects.filter(id_pg_id__in=plans, libelle=oo.id_enjeu.libelle).first()
            oo.id_enjeu_id = getattr(cible, 'pk', None)
            oo.save(update_fields=['id_enjeu'])
            reposes += 1
        return reposes

    def appliquer(self):
        bilan = {'rattachements': self.rattachements_croises(), 'completees': {}, 'signalees': {}}
        Plan = self.m('PlanGestion')
        for plan in Plan.objects.filter(plan_parent__isnull=False, statut__in=('draft', 'valide', 'modifie')) \
                .select_related('plan_parent').order_by('pk'):
            manquants = self.manquants(plan)
            if not manquants:
                continue
            libelles = [f'« {oo.libelle} » ({fcr.libelle})' for fcr, _s, absents in manquants for oo in absents]
            if plan.statut != 'draft':
                bilan['signalees'][plan.pk] = len(libelles)
                self.prevenir(
                    plan, f'Objectifs opérationnels absents : {plan.nom}',
                    "Cette version a été créée avant un correctif : les objectifs opérationnels "
                    "rattachés directement à un FCR, sans pression, n'y ont pas été recopiés depuis la "
                    f"version précédente, qui les contient toujours : {', '.join(libelles)}. La version "
                    "validée n'a pas été modifiée. Pour les reprendre, créez une nouvelle version ou "
                    "ressaisissez-les.")
                continue
            cartes = {'indicateurs': {}, 'metriques': {}}
            for fcr, source, absents in manquants:
                for oo in absents:
                    self.copier_oo(oo, fcr, source, cartes)
            actions = self.copier_actions(plan, cartes)
            bilan['completees'][plan.pk] = (len(libelles), actions)
            self.prevenir(
                plan, f'Objectifs opérationnels repris : {plan.nom}',
                "Cette version avait été créée avant un correctif : les objectifs opérationnels "
                "rattachés directement à un FCR, sans pression, n'y avaient pas été recopiés. Ils "
                f"viennent d'être repris de la version précédente : {', '.join(libelles)}, avec "
                f"{actions} action(s). Relisez-les, et supprimez ceux que vous aviez ressaisis "
                "autrement.")
        return bilan


def completer(apps, schema_editor):
    Reparation(apps).appliquer()


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0165_referentiel_enchainement'),
        ('notifications', '0015_referentiel_reprise_annulation'),
    ]

    operations = [
        migrations.RunPython(completer, migrations.RunPython.noop),
    ]
