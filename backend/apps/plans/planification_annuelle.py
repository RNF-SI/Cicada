"""
Planification annuelle ajustée (#794) — règles partagées.

Le plan de gestion fixe la programmation de référence de chaque action
(``OperationAnnee``). Chaque année, le gestionnaire revoit chaque action et en
ajuste la programmation de l'année (``AjustementAnnuel``) sans modifier le plan.

Règles :

- **Prévu effectif** d'une année : l'ajustement s'il existe, sinon la
  programmation du plan de gestion. Une année « non prévue » ou « reportée »
  n'a pas de moyens.
- **Report** d'une année N vers N+k : toute la suite de la programmation est
  décalée de k ans (moyens et mois), ajustée ou non. Une année où du réalisé
  est saisi n'est jamais déplacée ni écrasée ; ce qui tombe après la fin du
  plan (prolongation comprise) est abandonné. Un aperçu précède l'écriture.
- **Report partiel** : l'année N reste planifiée ; l'année cible reçoit, en
  plus de son propre prévu, le reste à faire de N (prévu N − réalisé N). La
  suite n'est pas décalée.
- **Réalisation en avance** : rien n'est décalé ; l'année est simplement
  planifiée.
- **Revue** : enregistrer l'ajustement d'une action pour une année, même sans
  rien changer, la marque revue.
- **Réglages de l'année** (retour 13/11) : déclinaison par type de coût, par
  type de poste et coût salarial calculé ou saisi, propres à l'année ajustée
  (``None`` : ceux de l'action). Les déclinaisons de la fiche action
  s'imposent. Changer un réglage réécrit la saisie, total conservé
  (``convertir``).

Un « contenu » est un ``dict`` de même forme que la programmation d'une année
(champs de ``OperationAnnee``, ``organismes``, ``rh_lignes``) plus le statut,
les mois et les financeurs : il passe tel quel d'une année à l'autre et vers
l'API.
"""
from copy import deepcopy
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models_operations import (
    FinanceOperation, OperationAnnee, Poste, RealisationOperationAnnee,
)
from .models_planification import (
    CHAMPS_COMMENTAIRES_COUTS, CHAMPS_COUTS_ANNEE, CHAMPS_COUTS_ORGANISME,
    REGLAGES_ANNUELS, AjustementAnnuel, AjustementAnnuelFinanceur,
    AjustementAnnuelOrganisme, AjustementAnnuelRH, StatutAnnuel,
)
from .services_export_finance import (
    ORG_VENTILATION_MODES, CostCell, _d, action_reglee, ajouter_couts_annee_prevu,
    ajouter_couts_organisme_prevu, ajouter_temps_prevu, has_type_budget, reglages_annee,
    regles_salaire_prevu,
)

PLANIFIEE, NON_PREVUE, REPORTEE = (
    StatutAnnuel.PLANIFIEE, StatutAnnuel.NON_PREVUE, StatutAnnuel.REPORTEE)
NIVEAU_REPORTE = 'REPORTE'
MOIS = tuple(str(m) for m in range(1, 13))

# Champ réalisé correspondant à chaque champ prévu (année et organisme).
_REALISE = {champ: f'{champ}_realise' for champ in CHAMPS_COUTS_ANNEE}


class ReportImpossible(Exception):
    """Report refusé : ``code`` est renvoyé à l'interface avec le message."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Lecture par les vues de suivi et les exports
# ---------------------------------------------------------------------------

def ajustements_par_annee(operation_ids):
    """{(id_operation, année): AjustementAnnuel} des actions données, avec
    organismes et lignes de temps (prêts pour ``build_action_finance`` et le
    Bilan)."""
    return {
        (aj.id_operation_id, aj.annee): aj for aj in
        AjustementAnnuel.objects.filter(id_operation__in=list(operation_ids))
        .prefetch_related('organismes__id_organisme', 'rh_lignes__id_poste__id_organisme',
                          'rh_lignes__id_organisme')
    }


def est_planifiee(oa, ajustements):
    """Année ``oa`` (du plan) planifiée selon la planification ajustée."""
    ajustement = ajustements.get((oa.id_operation_id, oa.annee))
    if ajustement is not None:
        return ajustement.statut == PLANIFIEE
    return bool(oa.periodicite)


def prevu_de(oa, ajustements):
    """Ce qui porte le prévu de l'année : l'ajustement planifié, l'année du
    plan sans ajustement, ``None`` pour une année ajustée non prévue ou
    reportée. L'ajustement a les mêmes champs qu'une année du plan."""
    ajustement = ajustements.get((oa.id_operation_id, oa.annee))
    if ajustement is None:
        return oa
    return ajustement if ajustement.statut == PLANIFIEE else None


# ---------------------------------------------------------------------------
# Contenus
# ---------------------------------------------------------------------------

def contenu_vide(statut=NON_PREVUE):
    contenu = {
        'statut': statut, 'annee_report': None, 'report_de': None,
        'periodicite_mensuelle': {}, 'commentaire': '',
        'organismes': [], 'rh_lignes': [], 'financeurs': [],
    }
    contenu.update({champ: None for champ in CHAMPS_COUTS_ANNEE})
    contenu.update({champ: '' for champ in CHAMPS_COMMENTAIRES_COUTS})
    contenu.update({nom: None for nom in REGLAGES_ANNUELS})
    return contenu


def _mois(valeur):
    valeur = valeur or {}
    return {m: bool(valeur.get(m)) for m in MOIS if valeur.get(m)}


def _organisme(ligne):
    donnees = {'id_organisme': ligne.id_organisme_id}
    for champ in CHAMPS_COUTS_ORGANISME + CHAMPS_COMMENTAIRES_COUTS:
        donnees[champ] = getattr(ligne, champ)
    return donnees


def _rh(ligne):
    return {
        'id_poste': ligne.id_poste_id, 'id_organisme': ligne.id_organisme_id,
        'jours': ligne.jours, 'finance': ligne.finance,
        'categorie_depense': ligne.categorie_depense,
    }


def _remplir(contenu, source):
    for champ in CHAMPS_COUTS_ANNEE + CHAMPS_COMMENTAIRES_COUTS:
        contenu[champ] = getattr(source, champ)
    contenu['organismes'] = [_organisme(x) for x in source.organismes.all()]
    contenu['rh_lignes'] = [_rh(x) for x in source.rh_lignes.all()]
    return contenu


def contenu_pg(oa):
    """Programmation du plan de gestion pour une année (``OperationAnnee`` ou None)."""
    if oa is None:
        return contenu_vide()
    contenu = contenu_vide(PLANIFIEE if oa.periodicite else NON_PREVUE)
    contenu['periodicite_mensuelle'] = _mois(oa.periodicite_mensuelle)
    return _remplir(contenu, oa)


def contenu_ajuste(ajustement):
    contenu = contenu_vide(ajustement.statut)
    contenu.update(
        annee_report=ajustement.annee_report, report_de=ajustement.report_de,
        periodicite_mensuelle=_mois(ajustement.periodicite_mensuelle),
        commentaire=ajustement.commentaire or '')
    contenu.update({nom: getattr(ajustement, nom) for nom in REGLAGES_ANNUELS})
    _remplir(contenu, ajustement)
    contenu['financeurs'] = [
        {'id_financeur': f.id_financeur_id, 'montant': f.montant}
        for f in ajustement.financeurs.all()]
    return contenu


def sans_moyens(contenu):
    """Une année non prévue ou reportée ne porte ni moyens ni mois."""
    vide = contenu_vide(contenu['statut'])
    vide.update(annee_report=contenu.get('annee_report'), report_de=contenu.get('report_de'),
                commentaire=contenu.get('commentaire') or '')
    return vide


def _somme(a, b):
    if a is None and b is None:
        return None
    return _d(a) + _d(b)


def _reste(prevu, realise):
    if prevu is None:
        return None
    return max(_d(prevu) - _d(realise), Decimal('0'))


def _cle_rh(ligne):
    return (ligne['id_poste'], ligne['id_organisme'], ligne.get('categorie_depense') or '')


def _ordre_rh(cle):
    """Clé de tri d'une ligne de temps : une ligne sans poste (ou sans
    organisme) se range à côté d'une ligne qui en a un."""
    return (cle[0] or 0, cle[1] or 0, cle[2])


def additionner(base, ajout, op=None, postes=None):
    """Prévu ``base`` augmenté de ``ajout`` (report partiel reçu).

    Le total garde les réglages de ``base`` : saisi autrement (``op`` fourni),
    ``ajout`` y est d'abord converti."""
    if op is not None and reglages_annee(op, ajout) != reglages_annee(op, base):
        ajout = convertir(op, ajout, reglages_annee(op, base), postes or {}, a_repartir=True)
    total = deepcopy(base)
    for champ in CHAMPS_COUTS_ANNEE:
        total[champ] = _somme(base[champ], ajout[champ])
    organismes = {o['id_organisme']: o for o in total['organismes']}
    for org in ajout['organismes']:
        cible = organismes.get(org['id_organisme'])
        if cible is None:
            total['organismes'].append(deepcopy(org))
            continue
        for champ in CHAMPS_COUTS_ORGANISME:
            cible[champ] = _somme(cible[champ], org[champ])
    lignes = {_cle_rh(x): x for x in total['rh_lignes']}
    for ligne in ajout['rh_lignes']:
        cible = lignes.get(_cle_rh(ligne))
        if cible is None:
            total['rh_lignes'].append(deepcopy(ligne))
        else:
            cible['jours'] = _somme(cible['jours'], ligne['jours'])
    financeurs = {f['id_financeur']: f for f in total['financeurs']}
    for fin in ajout['financeurs']:
        cible = financeurs.get(fin['id_financeur'])
        if cible is None:
            total['financeurs'].append(deepcopy(fin))
        else:
            cible['montant'] = _somme(cible['montant'], fin['montant'])
    if not total['periodicite_mensuelle']:
        total['periodicite_mensuelle'] = dict(ajout['periodicite_mensuelle'])
    return total


def mois_actifs(contenu):
    return [int(m) for m in MOIS if contenu['periodicite_mensuelle'].get(m)]


# ---------------------------------------------------------------------------
# Coûts — mêmes règles que les exports (services_export_finance)
# ---------------------------------------------------------------------------

def couts(op, contenu, postes, avec_organismes):
    """``CostCell`` du prévu d'un contenu.

    ``postes`` : {id_poste: Poste} du plan (coût jour) ; ``avec_organismes`` :
    l'action porte ses montants par organisme (règle des exports : des lignes
    par organisme dans la programmation)."""
    auto_salary, manual_salary = regles_salaire_prevu(action_reglee(op, contenu))
    cellule = CostCell()
    for ligne in contenu['rh_lignes']:
        poste = postes.get(ligne['id_poste'])
        cout_jour = _d(getattr(poste, 'cout_jour', None)) if poste else Decimal('0')
        ajouter_temps_prevu(cellule, _Objet(ligne), cout_jour, auto_salary)
    if avec_organismes or contenu['organismes']:
        for org in contenu['organismes']:
            ajouter_couts_organisme_prevu(cellule, _Objet(org), manual_salary)
    else:
        ajouter_couts_annee_prevu(cellule, op, _Objet(contenu), manual_salary)
    return cellule


class _Objet:
    """Accès par attribut à un dict (champ absent → None)."""

    def __init__(self, donnees):
        self._donnees = donnees

    def __getattr__(self, nom):
        return self._donnees.get(nom)


# ---------------------------------------------------------------------------
# Changement des réglages de l'année : la saisie suit, total conservé
# ---------------------------------------------------------------------------

_COMPOSANTS = ('cout_salarial', 'cout_salarial_invest', 'cout_stage', 'cout_prestataire',
               'autre_cout', 'cout_prestataire_invest', 'autre_cout_invest')
_ENVELOPPES = ('budget', 'budget_fonctionnement', 'budget_investissement')
_ZERO = Decimal('0')


def _montant(valeur):
    """Montant à écrire : rien plutôt que zéro."""
    return valeur if valeur else None


def _seaux(contenu, par_organisme):
    """Où se lisent les montants : les organismes, sinon l'année."""
    return contenu['organismes'] if par_organisme else [contenu]


def _seau(contenu, par_organisme, id_organisme):
    """Le seau d'un organisme (créé s'il manque), l'année à défaut."""
    if not par_organisme:
        return contenu
    if id_organisme is None:
        return contenu['organismes'][0] if contenu['organismes'] else contenu
    for org in contenu['organismes']:
        if org['id_organisme'] == id_organisme:
            return org
    org = {'id_organisme': id_organisme}
    org.update({champ: None for champ in CHAMPS_COUTS_ORGANISME})
    org.update({champ: '' for champ in CHAMPS_COMMENTAIRES_COUTS})
    contenu['organismes'].append(org)
    return org


def _salaires_calcules(contenu, postes, par_organisme):
    """Coût salarial calculé (jours × coût jour), par organisme du poste (ou
    ``None``) : ``{organisme: [fonctionnement, investissement]}``."""
    salaires = {}
    for ligne in contenu['rh_lignes']:
        poste = postes.get(ligne.get('id_poste'))
        categorie = ligne.get('categorie_depense') or 'fonctionnement'
        if poste is None or categorie == 'benevolat_partenariat':
            continue
        cle = poste.id_organisme_id if par_organisme else None
        montant = _d(ligne.get('jours')) * _d(poste.cout_jour)
        salaires.setdefault(cle, [_ZERO, _ZERO])[categorie == 'investissement'] += montant
    return salaires


def _regrouper_temps(contenu, postes, par_organisme):
    """Temps décliné par poste → par organisme (ou un total), par catégorie."""
    lignes, ordre = {}, []
    for ligne in contenu['rh_lignes']:
        poste = postes.get(ligne.get('id_poste'))
        organisme = None
        if par_organisme:
            organisme = poste.id_organisme_id if poste is not None else ligne.get('id_organisme')
        categorie = ligne.get('categorie_depense') or 'fonctionnement'
        cle = (organisme, categorie)
        if cle not in lignes:
            ordre.append(cle)
            lignes[cle] = {'id_poste': None, 'id_organisme': organisme, 'jours': _ZERO,
                           'finance': categorie != 'benevolat_partenariat',
                           'categorie_depense': categorie}
        lignes[cle]['jours'] += _d(ligne.get('jours'))
    contenu['rh_lignes'] = [lignes[cle] for cle in ordre]


def convertir(op, contenu, vers, postes, a_repartir=False):
    """``contenu`` réécrit selon d'autres réglages de l'année (``vers``, même
    partiels), en conservant son total autant que possible :

    - coûts détaillés → enveloppe : l'enveloppe fonctionnement (ou le budget)
      et l'enveloppe investissement reçoivent la somme de leurs composants,
      coût salarial compris ;
    - enveloppe → coûts détaillés : l'enveloppe passe en « autres coûts »,
      moins le coût salarial s'il devient calculé (elle le contenait) ;
    - coût salarial calculé → saisi : le montant calculé devient la saisie ;
      saisi → calculé : la saisie s'efface ;
    - temps par poste → sans poste : les jours se regroupent par organisme
      (ventilation par organisme) ou en un total, par catégorie de dépense ;
      sans poste → par poste : le temps saisi sans poste est retiré, l'année
      se saisit poste par poste (retour 17/11). ``a_repartir`` le garde, à
      répartir : un report reçu ne perd pas son reste à faire.

    Un réglage égal à celui de l'action est rangé à ``None``."""
    de = reglages_annee(op, contenu)
    resultat = deepcopy(contenu)
    for nom in REGLAGES_ANNUELS:
        if nom in vers and vers[nom] is not None:
            resultat[nom] = bool(vers[nom])
    vers = reglages_annee(op, resultat)
    action = reglages_annee(op)
    for nom in REGLAGES_ANNUELS:
        resultat[nom] = vers[nom] if vers[nom] != action[nom] else None
    if resultat['statut'] != PLANIFIEE:
        return resultat

    par_organisme = op.ventilation_mode in ORG_VENTILATION_MODES
    type_budget = has_type_budget(op)
    total_direct = op.ventilation_mode == 'none'

    def automatique(reglages):
        return (reglages['declinaison_par_type_cout'] and reglages['declinaison_par_poste']
                and reglages['cout_salarial_auto'])

    # Coût salarial tel que compté avant le changement.
    if automatique(de):
        salaires_de = _salaires_calcules(resultat, postes, par_organisme)
    else:
        salaires_de = {}
        if de['declinaison_par_type_cout']:
            for seau in _seaux(resultat, par_organisme):
                salaires_de[seau.get('id_organisme')] = [
                    _d(seau.get('cout_salarial')), _d(seau.get('cout_salarial_invest'))]

    if de['declinaison_par_poste'] and not vers['declinaison_par_poste']:
        _regrouper_temps(resultat, postes, par_organisme)
    elif vers['declinaison_par_poste'] and not de['declinaison_par_poste'] and not a_repartir:
        resultat['rh_lignes'] = [
            ligne for ligne in resultat['rh_lignes'] if ligne.get('id_poste') is not None]

    if de['declinaison_par_type_cout'] and not vers['declinaison_par_type_cout']:
        # Composants (salaire compris) repliés dans l'enveloppe.
        for cle, (sal_f, sal_i) in salaires_de.items():
            _seau(resultat, par_organisme, cle)
        for seau in _seaux(resultat, par_organisme):
            sal_f, sal_i = salaires_de.get(seau.get('id_organisme') if par_organisme else None,
                                           (_ZERO, _ZERO))
            composants = any(_d(seau.get(c)) for c in _COMPOSANTS)
            fonct = (sal_f + _d(seau.get('cout_stage')) + _d(seau.get('cout_prestataire'))
                     + _d(seau.get('autre_cout')) + _d(seau.get('budget_fonctionnement')))
            if seau is resultat and total_direct and not composants:
                fonct += _d(seau.get('budget'))
            invest = (sal_i + _d(seau.get('cout_prestataire_invest'))
                      + _d(seau.get('autre_cout_invest')) + _d(seau.get('budget_investissement')))
            for champ in _COMPOSANTS + _ENVELOPPES:
                seau[champ] = None
            for champ in CHAMPS_COMMENTAIRES_COUTS:
                seau[champ] = ''
            if type_budget:
                seau['budget_fonctionnement'] = _montant(fonct)
                seau['budget_investissement'] = _montant(invest)
            elif seau is resultat and total_direct:
                seau['budget'] = _montant(fonct + invest)
            else:
                seau['budget_fonctionnement'] = _montant(fonct + invest)
    elif vers['declinaison_par_type_cout'] and not de['declinaison_par_type_cout']:
        # Enveloppe → « autres coûts », moins le salaire s'il se calcule désormais.
        calcules = (_salaires_calcules(resultat, postes, par_organisme)
                    if automatique(vers) else {})
        for seau in _seaux(resultat, par_organisme):
            sal_f, sal_i = calcules.get(seau.get('id_organisme') if par_organisme else None,
                                        (_ZERO, _ZERO))
            fonct = _d(seau.get('budget_fonctionnement'))
            if seau is resultat and total_direct:
                fonct += _d(seau.get('budget'))
            invest = _d(seau.get('budget_investissement'))
            for champ in _ENVELOPPES:
                seau[champ] = None
            seau['autre_cout'] = _montant(_d(seau.get('autre_cout')) + max(fonct - sal_f, _ZERO))
            seau['autre_cout_invest'] = _montant(
                _d(seau.get('autre_cout_invest')) + max(invest - sal_i, _ZERO))
    elif vers['declinaison_par_type_cout']:
        if automatique(de) and not automatique(vers):
            for cle, (sal_f, sal_i) in salaires_de.items():
                seau = _seau(resultat, par_organisme, cle)
                seau['cout_salarial'] = _montant(_d(seau.get('cout_salarial')) + sal_f)
                seau['cout_salarial_invest'] = _montant(
                    _d(seau.get('cout_salarial_invest')) + sal_i)
        elif automatique(vers) and not automatique(de):
            for seau in _seaux(resultat, par_organisme):
                seau['cout_salarial'] = None
                seau['cout_salarial_invest'] = None
    return resultat


def resume(op, contenu, postes, avec_organismes):
    cellule = couts(op, contenu, postes, avec_organismes)
    return {
        'statut': contenu['statut'],
        'annee_report': contenu.get('annee_report'),
        'report_de': contenu.get('report_de'),
        'mois': mois_actifs(contenu),
        'budget': cellule.tot,
        'budget_fonctionnement': cellule.tot_fonct,
        'budget_investissement': cellule.tot_invest,
        'jours': cellule.jours + cellule.j_benevole,
        'jours_benevole': cellule.j_benevole,
        'financeurs': sum((_d(f['montant']) for f in contenu['financeurs']), Decimal('0')),
    }


def _comparable(contenu):
    """Ce qui compte pour dire si un ajustement « diverge » du plan."""
    def _num(v):
        return None if v in (None, '') else _d(v)
    return (
        contenu['statut'], tuple(mois_actifs(contenu)),
        tuple(_num(contenu[c]) for c in CHAMPS_COUTS_ANNEE),
        tuple(sorted(
            (o['id_organisme'],) + tuple(_num(o[c]) for c in CHAMPS_COUTS_ORGANISME)
            for o in contenu['organismes'])),
        tuple(sorted(((_cle_rh(x), _num(x['jours'])) for x in contenu['rh_lignes']
                      if _num(x['jours'])), key=lambda ligne: _ordre_rh(ligne[0]))),
    )


def identiques(a, b):
    """Deux contenus de même statut, mois, moyens, financeurs et reports."""
    def _fin(contenu):
        return tuple(sorted((f['id_financeur'], None if f['montant'] in (None, '') else _d(f['montant']))
                            for f in contenu['financeurs']))
    return (_comparable(a) == _comparable(b) and _fin(a) == _fin(b)
            and a.get('annee_report') == b.get('annee_report')
            and a.get('report_de') == b.get('report_de'))


# ---------------------------------------------------------------------------
# Lecture groupée
# ---------------------------------------------------------------------------

class Planification:
    """Programmation de référence, ajustements et réalisé des actions d'un plan."""

    def __init__(self, plan, operations):
        self.plan = plan
        self.operations = {op.id_operation: op for op in operations}
        ids = list(self.operations)
        self.postes = {
            p.id_poste: p for p in Poste.objects.filter(id_pg=plan)
            .select_related('id_organisme').prefetch_related('fonctions__id_fonction')}
        self._pg = {}
        for oa in (OperationAnnee.objects.filter(id_operation__in=ids)
                   .prefetch_related('organismes__realisation', 'rh_lignes')):
            self._pg[(oa.id_operation_id, oa.annee)] = oa
        self._globales = {
            oa.id_operation_id: oa for oa in
            OperationAnnee.tous.filter(id_operation__in=ids, annee__isnull=True)
            .prefetch_related('organismes', 'rh_lignes')}
        self._ajustements = {
            (aj.id_operation_id, aj.annee): aj for aj in
            AjustementAnnuel.objects.filter(id_operation__in=ids)
            .select_related('id_utilisateur_revue')
            .prefetch_related('organismes', 'rh_lignes', 'financeurs')}
        self._realises = {
            (r.id_operation_annee.id_operation_id, r.id_operation_annee.annee): r
            for r in RealisationOperationAnnee.objects
            .filter(id_operation_annee__id_operation__in=ids)
            .select_related('id_operation_annee', 'id_niveau_realisation')
            .prefetch_related('rh_lignes', 'financeurs')}
        self._avec_organismes = set(
            OperationAnnee.tous.filter(id_operation__in=ids, organismes__isnull=False)
            .values_list('id_operation', flat=True))

    @classmethod
    def pour_action(cls, operation):
        return cls(operation.get_plan_de_gestion(), [operation])

    # --- Bornes -----------------------------------------------------------
    @property
    def annees(self):
        return self.plan.annees_plan()

    @property
    def annee_fin(self):
        return self.plan.annee_fin_effective

    # --- Lectures par (action, année) --------------------------------------
    def operation_annee(self, op_id, annee):
        return self._pg.get((op_id, annee))

    def annee_globale(self, op_id):
        return self._globales.get(op_id)

    def ajustement(self, op_id, annee):
        return self._ajustements.get((op_id, annee))

    def realisation(self, op_id, annee):
        return self._realises.get((op_id, annee))

    def pg(self, op_id, annee):
        return contenu_pg(self.operation_annee(op_id, annee))

    def effectif(self, op_id, annee):
        ajustement = self.ajustement(op_id, annee)
        if ajustement is None:
            return self.pg(op_id, annee)
        contenu = contenu_ajuste(ajustement)
        return contenu if contenu['statut'] == PLANIFIEE else sans_moyens(contenu)

    def avec_organismes(self, op_id):
        return op_id in self._avec_organismes

    def resume(self, op_id, contenu):
        return resume(self.operations[op_id], contenu, self.postes, self.avec_organismes(op_id))

    def diverge(self, op_id, annee):
        """L'année ajustée s'écarte du plan de gestion (statut, mois ou moyens)."""
        if self.ajustement(op_id, annee) is None:
            return False
        return _comparable(self.effectif(op_id, annee)) != _comparable(self.pg(op_id, annee))

    def annee_fixee(self, op_id, annee):
        """Du réalisé est saisi cette année (hors niveau « Reporté »)."""
        realisation = self.realisation(op_id, annee)
        if realisation is None:
            return False
        niveau = realisation.id_niveau_realisation
        return not (niveau is not None and niveau.mnemonique == NIVEAU_REPORTE)

    def reports_entrants(self, op_id, annee):
        """Années dont l'action a été reportée (en tout ou partie) sur ``annee``."""
        entrants = []
        for (op, origine), ajustement in sorted(self._ajustements.items()):
            if op != op_id or origine >= annee or ajustement.annee_report != annee:
                continue
            entrants.append({
                'annee': origine, 'partiel': ajustement.statut != REPORTEE})
        return entrants

    def reste_a_faire(self, op_id, annee):
        """Prévu effectif de l'année moins son réalisé, champ par champ (≥ 0)."""
        prevu = self.effectif(op_id, annee)
        realisation = self.realisation(op_id, annee)
        reste = contenu_vide(PLANIFIEE)
        reste['periodicite_mensuelle'] = dict(prevu['periodicite_mensuelle'])
        reste.update({nom: prevu.get(nom) for nom in REGLAGES_ANNUELS})
        for champ in CHAMPS_COUTS_ANNEE:
            reste[champ] = _reste(prevu[champ], getattr(realisation, _REALISE[champ], None))
        oa = self.operation_annee(op_id, annee)
        realise_org = {}
        if oa is not None:
            for ligne in oa.organismes.all():
                realise_org[ligne.id_organisme_id] = getattr(ligne, 'realisation', None)
        for org in prevu['organismes']:
            fait = realise_org.get(org['id_organisme'])
            ligne = {'id_organisme': org['id_organisme']}
            for champ in CHAMPS_COUTS_ORGANISME:
                ligne[champ] = _reste(org[champ], getattr(fait, _REALISE[champ], None))
            for champ in CHAMPS_COMMENTAIRES_COUTS:
                ligne[champ] = org[champ]
            reste['organismes'].append(ligne)
        jours_faits = {}
        for ligne in (realisation.rh_lignes.all() if realisation else []):
            cle = (ligne.id_poste_id, ligne.id_organisme_id, ligne.categorie_depense or '')
            jours_faits[cle] = jours_faits.get(cle, Decimal('0')) + _d(ligne.jours)
        for ligne in prevu['rh_lignes']:
            jours = _reste(ligne['jours'], jours_faits.get(_cle_rh(ligne)))
            if jours:
                reste['rh_lignes'].append(dict(ligne, jours=jours))
        finance = {}
        for ligne in (realisation.financeurs.all() if realisation else []):
            finance[ligne.id_financeur_id] = _d(ligne.montant)
        for fin in prevu['financeurs']:
            montant = _reste(fin['montant'], finance.get(fin['id_financeur']))
            if montant:
                reste['financeurs'].append({'id_financeur': fin['id_financeur'], 'montant': montant})
        return reste

    # --- Report ----------------------------------------------------------
    def _controler_report(self, op_id, annee, annee_report):
        if annee not in self.annees:
            raise ReportImpossible("Cette année n'appartient pas au plan de gestion.",
                                   'annee_hors_plan')
        if annee_report is None or annee_report <= annee:
            raise ReportImpossible("Une action se reporte sur une année suivante.",
                                   'annee_report_invalide')
        if annee_report > self.annee_fin:
            raise ReportImpossible(
                f"Le plan de gestion s'arrête en {self.annee_fin} (prolongation comprise).",
                'annee_report_hors_plan')
        source = self.effectif(op_id, annee)
        if source['statut'] != PLANIFIEE:
            raise ReportImpossible("Seule une action planifiée cette année peut être reportée.",
                                   'action_non_planifiee')
        if source.get('annee_report') is not None:
            raise ReportImpossible(
                f"L'action est déjà reportée en {source['annee_report']} pour cette année.",
                'deja_reportee')
        if self.effectif(op_id, annee_report)['statut'] == REPORTEE:
            raise ReportImpossible(
                f"En {annee_report}, l'action est elle-même reportée : choisir une autre année.",
                'annee_cible_reportee')
        return source

    def apercu_report(self, op_id, annee, annee_report, partiel=False):
        """Avant / après d'un report, sans rien écrire.

        Rend ``{'annees': [...], 'deplacements': [...], 'abandonnees': [...],
        'contenus': {annee: contenu après}}`` — ``contenus`` ne sert qu'à
        l'écriture (``reporter``)."""
        source = self._controler_report(op_id, annee, annee_report)
        annees = [a for a in self.annees if a >= annee]
        avant = {a: self.effectif(op_id, a) for a in annees}
        apres = {a: deepcopy(c) for a, c in avant.items()}
        deplacements, abandonnees = [], []
        fixes = set()

        if partiel:
            apres[annee]['annee_report'] = annee_report
            recu = additionner(self.effectif(op_id, annee_report), self.reste_a_faire(op_id, annee),
                               self.operations[op_id], self.postes)
            recu.update(statut=PLANIFIEE, report_de=annee, annee_report=None)
            apres[annee_report] = recu
        else:
            # Années qui ne bougent pas et ne reçoivent rien : réalisé saisi, ou
            # déjà reportées ailleurs (une décision antérieure à ne pas écraser).
            fixes = {a for a in annees if a > annee and (
                self.annee_fixee(op_id, a) or avant[a]['statut'] == REPORTEE)}
            if annee_report in fixes:
                raise ReportImpossible(
                    f"Du réalisé est déjà saisi en {annee_report} : l'action ne peut pas "
                    "y être reportée en totalité.", 'annee_cible_suivie')
            sources = [annee] + [a for a in annees if a > annee and a not in fixes
                                 and avant[a]['statut'] == PLANIFIEE]
            for a in sources:
                apres[a] = contenu_vide()
            apres[annee] = contenu_vide(REPORTEE)
            apres[annee]['annee_report'] = annee_report
            apres[annee]['commentaire'] = source.get('commentaire') or ''
            decalage, derniere = annee_report - annee, None
            for a in sources:
                cible = a + decalage
                if derniere is not None and cible <= derniere:
                    cible = derniere + 1
                while cible in fixes:
                    cible += 1
                if cible > self.annee_fin:
                    abandonnees.append({'annee': a, 'resume': self.resume(op_id, avant[a])})
                    continue
                contenu = deepcopy(avant[a])
                contenu.update(statut=PLANIFIEE, annee_report=None,
                               report_de=annee if a == annee else avant[a].get('report_de'))
                if a == annee:
                    contenu['commentaire'] = ''
                apres[cible] = contenu
                deplacements.append({'de': a, 'vers': cible})
                derniere = cible

        lignes = []
        for a in annees:
            lignes.append({
                'annee': a,
                'avant': self.resume(op_id, avant[a]),
                'apres': self.resume(op_id, apres[a]),
                'fixe': a in fixes,
                'modifiee': not identiques(avant[a], apres[a]),
            })
        return {
            'annee': annee, 'annee_report': annee_report, 'partiel': partiel,
            'annees': lignes, 'deplacements': deplacements, 'abandonnees': abandonnees,
            'contenus': {x['annee']: apres[x['annee']] for x in lignes if x['modifiee']},
        }

    @transaction.atomic
    def reporter(self, op_id, annee, annee_report, user, partiel=False):
        """Applique le report (aperçu recalculé) ; l'année d'origine est marquée revue.

        #838 — La planification est relue sous verrou de l'action, dans la
        transaction : une saisie de l'année faite entre-temps n'est pas écrasée
        par un report calculé sur l'état d'avant (`ecrire()` prend le même verrou)."""
        from .models_operations import Operation
        frais = Planification(self.plan, [Operation.objects.select_for_update().get(pk=op_id)])
        apercu = frais.apercu_report(op_id, annee, annee_report, partiel=partiel)
        operation = frais.operations[op_id]
        for a, contenu in apercu['contenus'].items():
            ecrire(operation, a, contenu, user, revue=(a == annee),
                   ajustement=frais.ajustement(op_id, a))
        return apercu


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------

def _decimal(valeur):
    return None if valeur in (None, '') else Decimal(str(valeur))


@transaction.atomic
def ecrire(operation, annee, contenu, user, revue=True, ajustement=None):
    """Enregistre ``contenu`` comme ajustement de l'année (lignes filles
    remplacées). ``revue`` : l'action est marquée revue pour l'année ; sinon la
    revue existante tombe (le contenu a changé sans que l'année soit revue)."""
    # #838 — un seul écrivain à la fois par action (report, saisie de l'année).
    type(operation).objects.select_for_update().filter(pk=operation.pk).exists()
    if ajustement is None:
        ajustement = AjustementAnnuel.objects.filter(id_operation=operation, annee=annee).first()
    if ajustement is None:
        ajustement = AjustementAnnuel(id_operation=operation, annee=annee)
    if contenu['statut'] != PLANIFIEE:
        contenu = sans_moyens(contenu)
    ajustement.statut = contenu['statut']
    ajustement.annee_report = contenu.get('annee_report')
    ajustement.report_de = contenu.get('report_de')
    ajustement.periodicite_mensuelle = _mois(contenu.get('periodicite_mensuelle'))
    ajustement.commentaire = contenu.get('commentaire') or ''
    for nom in REGLAGES_ANNUELS:
        setattr(ajustement, nom, contenu.get(nom))
    for champ in CHAMPS_COUTS_ANNEE:
        setattr(ajustement, champ, _decimal(contenu.get(champ)))
    for champ in CHAMPS_COMMENTAIRES_COUTS:
        setattr(ajustement, champ, contenu.get(champ) or '')
    ajustement.id_utilisateur_maj = user
    if revue:
        ajustement.date_revue = timezone.now()
        ajustement.id_utilisateur_revue = user
    else:
        ajustement.date_revue = None
        ajustement.id_utilisateur_revue = None
    ajustement.save()

    ajustement.organismes.all().delete()
    for org in contenu.get('organismes') or []:
        donnees = {champ: _decimal(org.get(champ)) for champ in CHAMPS_COUTS_ORGANISME}
        donnees.update({champ: org.get(champ) or '' for champ in CHAMPS_COMMENTAIRES_COUTS})
        AjustementAnnuelOrganisme.objects.create(
            id_ajustement_annuel=ajustement, id_organisme_id=org['id_organisme'], **donnees)
    ajustement.rh_lignes.all().delete()
    for ligne in contenu.get('rh_lignes') or []:
        AjustementAnnuelRH.objects.create(
            id_ajustement_annuel=ajustement, id_poste_id=ligne.get('id_poste'),
            id_organisme_id=ligne.get('id_organisme'), jours=_decimal(ligne.get('jours')),
            finance=ligne.get('finance', True),
            categorie_depense=ligne.get('categorie_depense') or '')
    ajustement.financeurs.all().delete()
    for fin in contenu.get('financeurs') or []:
        AjustementAnnuelFinanceur.objects.create(
            id_ajustement_annuel=ajustement, id_financeur_id=fin['id_financeur'],
            montant=_decimal(fin.get('montant')))
    return ajustement


def financeurs_pg(operation):
    """Financeurs prévus par le plan de gestion, montant global sur l'action (#790)."""
    return [
        {'id_financeur': f.id_financeur_id, 'nom': f.id_financeur.nom if f.id_financeur_id else f.libelle,
         'montant': f.montant}
        for f in FinanceOperation.objects.filter(id_operation=operation)
        .select_related('id_financeur').order_by('libelle')
    ]
