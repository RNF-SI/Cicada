"""Seeder « Pressions par enjeu » (#953) — des pressions propres à certains
enjeux sous un facteur d'influence lié.

Deux plans, construits avec les règles de l'écran (``apps/plans/facteur_variantes``),
sans action ni suivi : seule l'arborescence enjeu → facteur → pression →
objectif opérationnel compte ici.

- **« Pressions par enjeu — estives et tourbières »** (brouillon) : le facteur
  « Activité pastorale » est lié à quatre enjeux. Une pression est commune aux
  quatre, une autre à deux d'entre eux, deux autres propres à un seul. Le
  facteur « Changement climatique », lié à trois enjeux, garde les mêmes
  pressions partout : c'est le cas d'avant #953, pour comparer. Tous les gestes
  restent à faire : « Enjeux concernés », ajout d'une pression, suppression
  d'une pression commune, modification du facteur, « Lier à un autre enjeu ».
- **« Pressions par enjeu — pelouses sèches et milieux aquatiques »** (validé,
  lecture seule) : « Pastoralisme » n'a pas les mêmes pressions sous les
  pelouses et sous les mares ; « Fréquentation » a été dupliqué pour un enjeu
  (« Fréquentation des berges »), sa pression reste la même sous les deux
  facteurs (« Élément lié »). Sert aux exports et à l'affichage sans droits
  d'écriture.

Idempotent : un plan qui a déjà ses enjeux n'est pas reconstruit, pour ne pas
défaire les essais du testeur ; ``--reset`` repart de zéro.
"""
from datetime import date
from typing import Dict, List

from apps.core.models import Nomenclature
from apps.plans import facteur_variantes
from apps.plans.models import CorRolePlan, CorSitePg, PlanGestion
from apps.plans.models_enjeux import (
    CorFacteurEnjeu, Enjeu, FacteurInfluence, ObjectifOperationnel, Pression,
)
from apps.users.models import Site

from .base import BaseSeeder

PREFIXE = 'Pressions par enjeu — '

#: Chaque pression : (intitulé, enjeux du facteur où elle apparaît — index dans
#: la liste des enjeux du plan, ``None`` = tous ceux du facteur —, objectif
#: opérationnel).
PLANS = (
    {
        'nom': f'{PREFIXE}estives et tourbières',
        'statut': 'draft',
        'site': 'Vercors',
        'debut': -1, 'fin': 9,
        'commentaire': (
            "Plan de démonstration (#953) : sous le facteur d'influence « Activité "
            "pastorale », lié à quatre enjeux, les pressions diffèrent d'un enjeu à "
            "l'autre. « Changement climatique », lié à trois enjeux, garde les mêmes "
            "pressions partout."
        ),
        'enjeux': (
            ('Complexe tourbeux', "Fonctionnalité du complexe tourbeux d'altitude"),
            ("Cours d'eau", "Habitats aquatiques des petits cours d'eau de montagne"),
            ('Prairies humides', 'Réseau de prairies humides et paratourbeuses'),
            ('Landes et pelouses', "Mosaïque de landes et de pelouses d'altitude"),
        ),
        'facteurs': (
            {
                'libelle': 'Activité pastorale',
                'description': "Estive bovine et ovine conduite par le groupement pastoral.",
                'enjeux': (0, 1, 2, 3),
                'pressions': (
                    ('Chargement instantané inadapté', None,
                     'Ajuster le plan de pâturage avec le groupement pastoral'),
                    ("Piétinement autour des points d'abreuvement", (0, 1),
                     "Engager une réflexion collective sur l'accès à l'eau du troupeau"),
                    ('Abandon du pâturage sur les parcelles les plus humides', (2,),
                     'Maintenir un pâturage extensif sur les prairies humides'),
                    ('Écobuage non maîtrisé', (3,),
                     'Encadrer les pratiques de brûlage pastoral'),
                ),
            },
            {
                'libelle': 'Changement climatique',
                'description': "Sécheresses estivales plus longues et plus fréquentes.",
                'enjeux': (0, 1, 2),
                'pressions': (
                    ("Baisse estivale des niveaux d'eau", None,
                     "Suivre les niveaux d'eau pour anticiper les assecs"),
                    ('Réchauffement des eaux de surface', None,
                     "Préserver l'ombrage des berges"),
                ),
            },
        ),
    },
    {
        'nom': f'{PREFIXE}pelouses sèches et milieux aquatiques',
        'statut': 'valide',
        'site': 'Saou',
        'debut': -2, 'fin': 8,
        'commentaire': (
            "Plan de démonstration validé (#953), en lecture seule : « Pastoralisme » "
            "n'a pas les mêmes pressions sous les pelouses et sous les mares ; "
            "« Fréquentation » a été dupliqué pour l'enjeu des mares."
        ),
        'enjeux': (
            ('Pelouses sèches', 'Pelouses sèches calcicoles et leur cortège floristique'),
            ('Mares et sources', 'Mares, sources et milieux aquatiques associés'),
        ),
        'facteurs': (
            {
                'libelle': 'Pastoralisme',
                'description': "Pâturage ovin itinérant, en recul sur les pentes.",
                'enjeux': (0, 1),
                'pressions': (
                    ('Traitements antiparasitaires du bétail', None,
                     'Sensibiliser les éleveurs aux alternatives de traitement'),
                    ('Sous-pâturage et embroussaillement', (0,),
                     'Restaurer un pâturage ovin itinérant sur les pelouses'),
                    ('Piétinement des berges et des mares', (1,),
                     'Mettre en défens les mares les plus sensibles'),
                ),
            },
            {
                'libelle': 'Fréquentation',
                'description': "Randonnée, escalade et baignade en période estivale.",
                'enjeux': (0, 1),
                'pressions': (
                    ('Dérangement et piétinement hors sentiers', None,
                     'Canaliser le public sur les itinéraires balisés'),
                ),
                # « Dupliquer pour cet enjeu » : un facteur à part sous l'enjeu 1.
                'duplique': (1, 'Fréquentation des berges'),
            },
        ),
    },
)


class PressionsParEnjeuSeeder(BaseSeeder):
    """Plans de démonstration des pressions propres à certains enjeux (#953)."""

    name = 'pressions_par_enjeu'
    dependencies = ['plans']

    def seed(self) -> List[PlanGestion]:
        self.log_header('Plans « Pressions par enjeu » (#953)')
        users = self.context.require('users')
        admin = users[0] if users else None
        categorie = Nomenclature.objects.filter(
            id_type__mnemonique='CATEGORIE_ENJEU', mnemonique='ENJEU').first()
        type_doc = Nomenclature.objects.filter(mnemonique='PLAN_INITIAL').first()
        if categorie is None:
            self.log('Nomenclature CATEGORIE_ENJEU / ENJEU absente — seeder ignoré.', 'WARNING')
            return []

        annee = date.today().year
        plans = []
        for donnees in PLANS:
            site = Site.objects.filter(nom_site__icontains=donnees['site']).first()
            if site is None:
                self.log(f"Site « {donnees['site']} » introuvable — plan ignoré.", 'WARNING')
                continue
            plan = self._plan(donnees, site, admin, users, type_doc, annee)
            plans.append(plan)
            if Enjeu.objects.filter(id_pg=plan).exists():
                self.log_item('déjà', plan.nom)
                continue
            self._arborescence(plan, donnees, admin, categorie)
            self.log_item('créé', f'{plan.nom} ({plan.statut})')
        self.log_summary(len(plans), 'plans « Pressions par enjeu »')
        self.context.set('pressions_par_enjeu', plans)
        return plans

    # ------------------------------------------------------------------ plan

    def _plan(self, donnees, site, admin, users, type_doc, annee) -> PlanGestion:
        plan, _ = PlanGestion.objects.update_or_create(
            nom=donnees['nom'],
            defaults={
                'annee_debut': annee + donnees['debut'],
                'annee_fin': annee + donnees['fin'],
                'rang': 1,
                'version': '1',
                'statut': donnees['statut'],
                'id_type_document': type_doc,
                'redacteur_nom': 'Jeu de démonstration CICADA',
                'commentaire': donnees['commentaire'],
                'id_utilisateur_ajout': admin,
                'id_utilisateur_maj': admin,
            },
        )
        CorSitePg.objects.get_or_create(site=site, plan_de_gestion=plan, defaults={'rang': 1})
        # Référents : super admin + admin d'organisme ; un membre en lecture seule.
        referents = []
        for i, user in enumerate(users[:3]):
            CorRolePlan.objects.update_or_create(
                id_role=user, plan_de_gestion=plan, defaults={'referent': i < 2})
            if i < 2:
                referents.append(user)
        plan.referents.set(referents)
        return plan

    # ---------------------------------------------------------- arborescence

    def _arborescence(self, plan, donnees, admin, categorie) -> None:
        enjeux = [
            Enjeu.objects.create(
                id_pg=plan, libelle=libelle, intitule_court=court, rang=rang,
                id_categorie=categorie, categorie_ecologique=True, habitat=True,
                id_utilisateur_ajout=admin)
            for rang, (court, libelle) in enumerate(donnees['enjeux'], start=1)
        ]
        for ordre, facteur in enumerate(donnees['facteurs']):
            self._facteur(facteur, enjeux, ordre, admin)

    def _facteur(self, donnees: Dict, enjeux, ordre, admin) -> None:
        """Le facteur sous tous ses enjeux avec toutes ses pressions, puis chaque
        pression répartie comme à l'écran (« Enjeux concernés »)."""
        siens = [enjeux[i] for i in donnees['enjeux']]
        facteur = FacteurInfluence.objects.create(
            libelle=donnees['libelle'], description=donnees['description'],
            id_utilisateur_ajout=admin)
        groupe = facteur.groupe
        for enjeu in siens:
            CorFacteurEnjeu.objects.create(
                id_facteur_influence=facteur, id_enjeu=enjeu, ordre=ordre)

        a_repartir = []
        for rang, (libelle, ou, objectif) in enumerate(donnees['pressions']):
            pression = Pression.objects.create(
                id_facteur_influence=facteur, libelle=libelle, ordre=rang,
                id_utilisateur_ajout=admin)
            oo = ObjectifOperationnel.objects.create(libelle=objectif, id_utilisateur_ajout=admin)
            oo.pressions.add(pression)
            if ou is not None:
                a_repartir.append((pression, [enjeux[i].pk for i in ou]))
        for pression, enjeu_ids in a_repartir:
            # Les lignes du facteur changent à chaque répartition : on repart
            # de l'une d'elles, n'importe laquelle.
            ligne = FacteurInfluence.objects.filter(groupe=groupe).order_by('pk').first()
            pression.refresh_from_db()
            facteur_variantes.repartir(pression, ligne, enjeu_ids, admin)

        if donnees.get('duplique'):
            index, libelle = donnees['duplique']
            ligne = FacteurInfluence.objects.filter(groupe=groupe).order_by('pk').first()
            facteur_variantes.detacher(ligne, enjeux[index].pk, admin, libelle=libelle)

    # ------------------------------------------------------------ reset, etc.

    def reset(self) -> int:
        plans = PlanGestion.objects.filter(nom__startswith=PREFIXE)
        facteurs = FacteurInfluence.objects.filter(enjeux__id_pg__in=plans).distinct()
        pressions = Pression.objects.filter(id_facteur_influence__in=facteurs)
        count = ObjectifOperationnel.objects.filter(pressions__in=pressions).distinct().delete()[0]
        count += pressions.delete()[0]
        count += FacteurInfluence.objects.filter(
            pk__in=list(facteurs.values_list('pk', flat=True))).delete()[0]
        count += plans.delete()[0]
        return count

    def get_dry_run_summary(self) -> List[str]:
        lignes = ['\nPlans « Pressions par enjeu » (#953) :']
        for donnees in PLANS:
            lignes.append(
                f"  - {donnees['nom']} ({donnees['statut']}) : {len(donnees['enjeux'])} enjeux, "
                f"{len(donnees['facteurs'])} facteurs d'influence liés, "
                f"{sum(len(f['pressions']) for f in donnees['facteurs'])} pressions")
        return lignes
