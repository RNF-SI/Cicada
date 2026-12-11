/**
 * Tests unitaires pour OperationFormComponent — ventilation budgétaire 4 modes.
 *
 * On teste la logique métier (helpers, save payload, inférence mode au chargement)
 * sans monter le composant complet (trop de dépendances).
 */
import { readFileSync } from 'fs';
import { join } from 'path';
import { TestBed } from '@angular/core/testing';
import { signal, computed } from '@angular/core';
import { Subject, of, throwError } from 'rxjs';
import { HttpErrorResponse, HttpHeaders } from '@angular/common/http';
import { FormBuilder, FormControl, FormGroup, Validators } from '@angular/forms';
import { rhModeFor, salaryIsComputed, salaryOptionAvailable } from '../../../../shared/utils/operation-budget';
import {
  OperationFormComponent,
  buildResponseTypeOptions,
  buildGridTypeMetriqueOptions,
} from './operation-form.component';

// ---------------------------------------------------------------------------
// Helpers réutilisables
// ---------------------------------------------------------------------------

/** Crée un composant minimal en accédant directement aux propriétés publiques. */
function createComponentInstance(): OperationFormComponent {
  // On instancie "à la main" pour tester la logique sans le template
  const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
  // #792 — types d'action complémentaires (aucun par défaut).
  (comp as any).typesComplementaires = signal<any[]>([]);
  (comp as any).typeDeSuivi = signal(null);

  // Reproduire les propriétés de state utilisées par les helpers
  comp.operationAnnees = [];
  comp.orgBudgets = {};
  comp.directTotals = {};
  comp.typeBudgets = {};
  // #624 — détail des coûts par année (mode « type de budget + type de poste »).
  comp.typeCosts = {};
  comp.orgByOrgData = {};
  comp.programmationMensuelleDefaut = {};
  // #560 — lignes RH (dérivées des postes ou des organismes selon le mode)
  comp.rhLines = [];

  // Signals (reproduits manuellement car pas d'injection Angular)
  (comp as any).ventilationMode = signal<string>('none');
  (comp as any).declinaisonParPoste = signal(false);
  (comp as any).postes = signal<any[]>([]);
  // #600 (retour 08/2026) — réglages du tableau budgétaire, cochés par défaut.
  (comp as any).declinaisonParTypeCout = signal(true);
  (comp as any).coutSalarialAuto = signal(true);
  (comp as any).hasTypeVentilation = computed(() => {
    const m = (comp as any).ventilationMode();
    return m === 'by_type' || m === 'by_org_type'
      || m === 'by_type_poste' || m === 'by_org_type_poste';
  });
  // #735 — la déclinaison par type de coût vaut pour tous les modes.
  (comp as any).showCostDetail = computed(() => (comp as any).declinaisonParTypeCout());
  (comp as any).showInvest = computed(() => (comp as any).hasTypeVentilation());
  // #735 — saisie globale sur la période (annuelle par défaut).
  (comp as any).programmationGlobale = signal(false);
  (comp as any).globalColumn = [];
  // #733 — buildPayload envoie la case « emprise = sites ».
  (comp as any).useSiteEmprise = signal(false);
  // #600 (retour 08/2026) — la case « coût salarial automatique » et l'état
  // effectif « calculé / saisi » viennent de `shared/utils/operation-budget`.
  (comp as any).showCoutSalarialOption = computed(() => salaryOptionAvailable(
    (comp as any).declinaisonParTypeCout(), (comp as any).rhMode() === 'postes',
  ));
  (comp as any).coutSalarialCalcule = computed(() => salaryIsComputed(
    (comp as any).declinaisonParTypeCout(), (comp as any).rhMode() === 'postes',
    (comp as any).coutSalarialAuto(),
  ));
  // #600 — computeds dérivés du mode.
  // #624 — chaque mode a son propre layout budget ; #600 (retour 08/2026) : ce
  // layout suit aussi la case « déclinaison par type de coût ».
  (comp as any).budgetMode = computed(() => {
    const mode = (comp as any).ventilationMode();
    const parOrganisme = mode === 'by_org' || mode === 'by_org_type' || mode === 'by_org_type_poste';
    if ((comp as any).declinaisonParTypeCout()) {
      return parOrganisme ? 'by_org_type_poste' : 'by_type_poste';
    }
    if (!(comp as any).hasTypeVentilation()) return mode;
    return parOrganisme ? 'by_org_type' : 'by_type';
  });
  (comp as any).isPosteVentilation = computed(() => {
    const m = (comp as any).ventilationMode();
    return m === 'by_type_poste' || m === 'by_org_type_poste';
  });
  (comp as any).rhMode = computed(() => rhModeFor(
    (comp as any).ventilationMode(), (comp as any).declinaisonParPoste(),
  ));
  (comp as any).directTotalMode = computed(() => (comp as any).ventilationMode() === 'none');
  (comp as any).showRhCategorie = computed(() => (comp as any).hasTypeVentilation());
  // #759 — temps global sans catégorie (aucune ventilation) : une seule ligne.
  (comp as any).rhTotalUnique = computed(
    () => (comp as any).rhMode() === 'global' && !(comp as any).showRhCategorie());
  (comp as any).selectedSiteIdsVersion = signal(0);
  (comp as any).planSites = signal([
    {
      id_site: 1, nom_site: 'Site A',
      organismes: [
        { id_organisme: 100, nom_organisme: 'Org A', principal: true },
        { id_organisme: 101, nom_organisme: 'Org B', principal: false },
      ]
    }
  ]);
  comp.selectedSiteIds = { 1: true };
  (comp as any).availableOrganismes = computed(() => {
    (comp as any).selectedSiteIdsVersion();
    const sites = (comp as any).planSites();
    const selectedIds = comp.selectedSiteIds;
    const orgMap = new Map<number, { id_organisme: number; nom_organisme: string }>();
    for (const site of sites) {
      if (!selectedIds[site.id_site]) continue;
      for (const org of (site as any).organismes || []) {
        if (!orgMap.has(org.id_organisme)) {
          orgMap.set(org.id_organisme, { id_organisme: org.id_organisme, nom_organisme: org.nom_organisme });
        }
      }
    }
    return Array.from(orgMap.values());
  });

  // Initialiser 2 années
  comp.operationAnnees = [
    { annee: 2024, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} },
    { annee: 2025, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} },
  ];

  return comp;
}

// ===========================================================================
// Tests
// ===========================================================================

describe('OperationFormComponent — ventilation budgétaire', () => {
  let comp: OperationFormComponent;

  beforeEach(() => {
    comp = createComponentInstance();
  });

  // -------------------------------------------------------------------------
  // Helpers mode 'none' (totaux directs)
  // -------------------------------------------------------------------------

  describe('mode none — helpers', () => {
    it('getDirectTotal should initialise empty entry', () => {
      const entry = comp.getDirectTotal(0);
      expect(entry).toEqual({ budget: null, etp: null });
    });

    it('updateDirectBudget should set budget', () => {
      comp.updateDirectBudget(0, '5000');
      expect(comp.getDirectTotal(0).budget).toBe(5000);
    });

    it('updateDirectEtp should set etp', () => {
      comp.updateDirectEtp(0, '10.5');
      expect(comp.getDirectTotal(0).etp).toBe(10.5);
    });

    it('should handle empty string as null', () => {
      comp.updateDirectBudget(0, '');
      expect(comp.getDirectTotal(0).budget).toBeNull();
    });
  });

  // -------------------------------------------------------------------------
  // Helpers mode 'by_type' (fonct/invest global)
  // -------------------------------------------------------------------------

  describe('mode by_type — helpers', () => {
    it('getTypeBudget should initialise empty entry', () => {
      const entry = comp.getTypeBudget(0);
      expect(entry).toEqual({ fonct: null, invest: null, etp: null });
    });

    it('updateTypeFonct should set fonctionnement', () => {
      comp.updateTypeFonct(0, '3000');
      expect(comp.getTypeBudget(0).fonct).toBe(3000);
    });

    it('updateTypeInvest should set investissement', () => {
      comp.updateTypeInvest(0, '2000');
      expect(comp.getTypeBudget(0).invest).toBe(2000);
    });

    it('updateTypeEtp should set etp', () => {
      comp.updateTypeEtp(0, '8');
      expect(comp.getTypeBudget(0).etp).toBe(8);
    });
  });

  // -------------------------------------------------------------------------
  // Helpers mode 'by_org' (totaux par organisme)
  // -------------------------------------------------------------------------

  describe('mode by_org — helpers', () => {
    it('getOrgByOrgData should initialise empty entry', () => {
      const entry = comp.getOrgByOrgData(0, 100);
      expect(entry).toEqual({ budget: null, etp: null });
    });

    it('updateOrgByOrgBudget should set budget', () => {
      comp.updateOrgByOrgBudget(0, 100, '4000');
      expect(comp.getOrgByOrgData(0, 100).budget).toBe(4000);
    });

    it('updateOrgByOrgEtp should set etp', () => {
      comp.updateOrgByOrgEtp(0, 100, '6');
      expect(comp.getOrgByOrgData(0, 100).etp).toBe(6);
    });

    it('getByOrgYearTotalBudget should sum across organismes', () => {
      comp.updateOrgByOrgBudget(0, 100, '3000');
      comp.updateOrgByOrgBudget(0, 101, '2000');
      expect(comp.getByOrgYearTotalBudget(0)).toBe(5000);
    });

    it('getByOrgYearTotalEtp should sum across organismes', () => {
      comp.updateOrgByOrgEtp(0, 100, '6');
      comp.updateOrgByOrgEtp(0, 101, '4');
      expect(comp.getByOrgYearTotalEtp(0)).toBe(10);
    });
  });

  // -------------------------------------------------------------------------
  // Helpers mode 'by_org_type' (fonct/invest par organisme)
  // -------------------------------------------------------------------------

  describe('mode by_org_type — helpers', () => {
    it('getOrgBudget should initialise empty entry', () => {
      const entry = comp.getOrgBudget(0, 100);
      expect(entry).toEqual({
        fonct: null, invest: null, etp: null,
        coutSalarial: null, coutSalarialInvest: null,
        coutStage: null, coutPresta: null, autreCout: null, autreComment: '',
        coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '',
      });
    });

    it('should compute org total from fonct+invest (#602c)', () => {
      comp.orgBudgets['0-100'] = { fonct: 3000, invest: 2000, etp: 5, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '' };
      expect(comp.getOrgTotal(0, 100)).toBe(5000);
    });

    it('mode type de poste : totaux fonct/invest calculés depuis leurs composants (#602)', () => {
      // #735 — le calcul du coût salarial est propre aux modes « + type de poste ».
      (comp as any).ventilationMode.set('by_org_type_poste');
      comp.postes.set([{ id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any]);
      comp.rhLines = [{
        id_poste: 5, id_organisme: null, finance: true,
        categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: false,
      }];
      comp.orgBudgets['0-100'] = { fonct: null, invest: null, etp: null, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: 1200, autreCout: 500, autreComment: '', coutPrestaInvest: 700, autreCoutInvest: 300, autreCommentInvest: '' };
      // fonctionnement = salarial (10 × 300 = 3000) + prestataire (1200) + autres (500)
      expect(comp.getOrgFonctTotal(0, 100)).toBe(4700);
      // investissement = salarial (aucune ligne invest) + prestataire (700) + autres (300)
      expect(comp.getOrgInvestTotal(0, 100)).toBe(1000);
      expect(comp.getOrgPosteTotal(0, 100)).toBe(5700);
    });

    it('getYearTotalBudget should sum fonct+invest across all orgs', () => {
      comp.orgBudgets['0-100'] = { fonct: 2000, invest: 1000, etp: 4, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '' };
      comp.orgBudgets['0-101'] = { fonct: 1500, invest: 500, etp: 3, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '' };
      expect(comp.getYearTotalBudget(0)).toBe(5000);
    });

    it('getYearTotalEtp should sum etp across all orgs', () => {
      comp.orgBudgets['0-100'] = { fonct: 0, invest: 0, etp: 4, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '' };
      comp.orgBudgets['0-101'] = { fonct: 0, invest: 0, etp: 3, coutSalarial: null, coutSalarialInvest: null, coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null, autreCoutInvest: null, autreCommentInvest: '' };
      expect(comp.getYearTotalEtp(0)).toBe(7);
    });
  });

  describe('#600 modes « + type de poste » et coût salarial', () => {
    it('budgetMode mappe les modes « + type de poste » et isPosteVentilation', () => {
      comp.onModeToggle('by_type_poste');
      // #624 — layout dédié : détail des coûts sans organisme.
      expect(comp.budgetMode()).toBe('by_type_poste');
      expect(comp.isPosteVentilation()).toBe(true);

      comp.onModeToggle('by_org_type_poste');
      expect(comp.budgetMode()).toBe('by_org_type_poste');
      expect(comp.isPosteVentilation()).toBe(true);

      comp.onModeToggle('by_org_type');
      expect(comp.isPosteVentilation()).toBe(false);
    });

    // #624 — le mode « par type de budget + type de poste » détaille les coûts
    // exactement comme la ventilation maximale, mais sans organisme.
    it('#624 totalise le détail des coûts sans déclinaison par organisme', () => {
      comp.onModeToggle('by_type_poste');
      // Deux postes de deux organismes différents : tout se cumule au global.
      comp.postes.set([
        { id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any,
        { id_poste: 6, id_pg: 1, id_organisme: 101, cout_jour: 200, nombre: 1 } as any,
      ]);
      comp.rhLines = [
        { id_poste: 5, id_organisme: null, finance: true, categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: true },
        { id_poste: 6, id_organisme: null, finance: true, categorie_depense: 'investissement', jours: { 0: 5 }, derived: true },
      ];
      expect(comp.getTypeCoutSalarial(0, 'fonctionnement')).toBe(3000);
      expect(comp.getTypeCoutSalarial(0, 'investissement')).toBe(1000);

      comp.updateTypeCoutStage(0, '500');
      comp.updateTypeCoutPresta(0, '250');
      comp.updateTypeAutreCout(0, '100');
      comp.updateTypeCoutPrestaInvest(0, '400');
      comp.updateTypeAutreCoutInvest(0, '50');

      expect(comp.getTypeFonctTotal(0)).toBe(3850);   // 3000 + 500 + 250 + 100
      expect(comp.getTypeInvestTotal(0)).toBe(1450);  // 1000 + 400 + 50
      expect(comp.getTypePosteTotal(0)).toBe(5300);
    });

    it('#624 duplique le détail des coûts sur les années suivantes', () => {
      comp.onModeToggle('by_type_poste');
      comp.updateTypeCoutStage(0, '500');
      comp.updateTypeAutreComment(0, 'Location de matériel');
      comp.updateTypeAutreCoutInvest(0, '200');

      comp.duplicateFirstColumn();

      expect(comp.getTypeCost(1).coutStage).toBe(500);
      expect(comp.getTypeCost(1).autreComment).toBe('Location de matériel');
      expect(comp.getTypeCost(1).autreCoutInvest).toBe(200);
      // Le budget de l'année reste DÉRIVÉ des composants saisis.
      expect(comp.getTypePosteTotal(1)).toBe(700);
    });

    it('getOrgCoutSalarial = Σ jours × coût jour des postes de l’organisme', () => {
      (comp as any).ventilationMode.set('by_org_type_poste');
      comp.postes.set([{ id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any]);
      comp.rhLines = [{
        id_poste: 5, id_organisme: null, finance: true,
        categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: true,
      }];
      expect(comp.getOrgCoutSalarial(0, 100)).toBe(3000);
      expect(comp.getOrgCoutSalarial(0, 999)).toBe(0);
    });
  });

  // -------------------------------------------------------------------------
  // #600 (retour 08/2026) — déclinaison par type de coût + coût salarial manuel
  // -------------------------------------------------------------------------

  describe('#600 réglages du tableau budgétaire', () => {
    it('les deux réglages sont cochés par défaut', () => {
      expect((comp as any).declinaisonParTypeCout()).toBe(true);
      expect((comp as any).coutSalarialAuto()).toBe(true);
    });

    it('#735 — la déclinaison par type de coût vaut aussi sans type de budget', () => {
      for (const mode of ['none', 'by_org']) {
        comp.onModeToggle(mode);
        expect((comp as any).hasTypeVentilation()).toBe(false);
        expect((comp as any).showCostDetail()).toBe(true);
        // Même tableau détaillé, sans bloc investissement.
        expect((comp as any).showInvest()).toBe(false);
      }
      comp.onModeToggle('none');
      expect(comp.budgetMode()).toBe('by_type_poste');
      comp.onModeToggle('by_org');
      expect(comp.budgetMode()).toBe('by_org_type_poste');
      (comp as any).declinaisonParTypeCout.set(false);
      expect(comp.budgetMode()).toBe('by_org');
      (comp as any).declinaisonParTypeCout.set(true);
      for (const mode of ['by_type', 'by_org_type', 'by_type_poste', 'by_org_type_poste']) {
        comp.onModeToggle(mode);
        expect((comp as any).hasTypeVentilation()).toBe(true);
        expect((comp as any).showCostDetail()).toBe(true);
        expect((comp as any).showInvest()).toBe(true);
      }
    });

    it('#735 — sans type de budget, l\'investissement ne compte pas dans le total', () => {
      comp.onModeToggle('none');
      (comp as any).coutSalarialAuto.set(false);
      comp.typeCosts[0] = {
        coutSalarial: 1000, coutSalarialInvest: 400, coutStage: 200, coutPresta: 300,
        autreCout: 100, autreComment: '', coutPrestaInvest: 50, autreCoutInvest: 25, autreCommentInvest: '',
      };
      expect(comp.getTypePosteTotal(0)).toBe(1600);
    });

    it('« par type de budget » affiche le détail des coûts par défaut, les enveloppes si décochée', () => {
      comp.onModeToggle('by_type');
      expect(comp.budgetMode()).toBe('by_type_poste');
      (comp as any).declinaisonParTypeCout.set(false);
      expect(comp.budgetMode()).toBe('by_type');
      expect((comp as any).showCostDetail()).toBe(false);
    });

    it('« par organisme + type de budget » suit la même règle', () => {
      comp.onModeToggle('by_org_type');
      expect(comp.budgetMode()).toBe('by_org_type_poste');
      (comp as any).declinaisonParTypeCout.set(false);
      expect(comp.budgetMode()).toBe('by_org_type');
    });

    it('décocher la déclinaison ramène les modes « + type de poste » aux enveloppes', () => {
      comp.onModeToggle('by_org_type_poste');
      (comp as any).declinaisonParTypeCout.set(false);
      expect(comp.budgetMode()).toBe('by_org_type');
      // Le temps de travail reste décliné par poste (piloté par le mode).
      expect((comp as any).isPosteVentilation()).toBe(true);
    });

    it('coût salarial manuel : la valeur saisie remplace le calcul (par organisme)', () => {
      comp.onModeToggle('by_org_type_poste');
      comp.postes.set([{ id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any]);
      comp.rhLines = [{
        id_poste: 5, id_organisme: null, finance: true,
        categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: true,
      }];
      expect(comp.getOrgCoutSalarial(0, 100, 'fonctionnement')).toBe(3000);

      (comp as any).coutSalarialAuto.set(false);
      comp.updateOrgCoutSalarial(0, 100, '1 800');
      comp.updateOrgCoutSalarialInvest(0, 100, '450');
      expect(comp.getOrgCoutSalarial(0, 100, 'fonctionnement')).toBe(1800);
      expect(comp.getOrgCoutSalarial(0, 100, 'investissement')).toBe(450);
      // …et il pèse dans les totaux fonctionnement / investissement.
      comp.updateOrgCoutPresta(0, 100, '200');
      expect(comp.getOrgFonctTotal(0, 100)).toBe(2000);
      expect(comp.getOrgInvestTotal(0, 100)).toBe(450);
    });

    it('#773 — l\'option « coût salarial automatique » suit la déclinaison par type de poste', () => {
      // Coûts détaillés sans poste : pas de coût jour, pas d'option.
      for (const mode of ['none', 'by_org', 'by_type', 'by_org_type']) {
        comp.onModeToggle(mode);
        comp.toggleDeclinaisonParPoste(false);
        expect((comp as any).showCoutSalarialOption()).toBe(false);
        comp.toggleDeclinaisonParPoste(true);
        expect((comp as any).showCoutSalarialOption()).toBe(true);
        expect((comp as any).rhMode()).toBe('postes');
      }

      comp.onModeToggle('by_type_poste');
      expect((comp as any).showCoutSalarialOption()).toBe(true);
      comp.onModeToggle('by_org_type_poste');
      expect((comp as any).showCoutSalarialOption()).toBe(true);

      // Sans détail des coûts, il n'y a pas de ligne « coût salarial » du tout.
      (comp as any).declinaisonParTypeCout.set(false);
      expect((comp as any).showCoutSalarialOption()).toBe(false);
    });

    it('sans ventilation, coûts détaillés et case par poste : coût salarial calculé', () => {
      comp.onModeToggle('none');
      comp.toggleDeclinaisonParPoste(true);
      comp.postes.set([{ id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any]);
      comp.rhLines = [{
        id_poste: 5, id_organisme: null, finance: true,
        categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: true,
      }];
      expect((comp as any).coutSalarialCalcule()).toBe(true);
      expect(comp.getTypeCoutSalarial(0, 'fonctionnement')).toBe(3000);

      // Décochée : saisi à la main.
      (comp as any).coutSalarialAuto.set(false);
      comp.updateTypeCoutSalarial(0, '1 200');
      expect(comp.getTypeCoutSalarial(0, 'fonctionnement')).toBe(1200);
    });

    it('#773 — « aucune ventilation » + déclinaison par type de coût : pas de postes', () => {
      (comp as any).declinaisonParTypeCout.set(false);
      comp.onModeToggle('none');
      comp.onDeclinaisonTypeCoutToggle(true);
      expect((comp as any).rhMode()).toBe('global');
      // Sans poste, pas de coût jour : le coût salarial se saisit.
      expect((comp as any).showCoutSalarialOption()).toBe(false);
      expect((comp as any).coutSalarialCalcule()).toBe(false);
    });

    it('#773 — la case « Déclinaison par type de poste » réaligne le tableau de temps', () => {
      (comp as any).declinaisonParTypeCout.set(false);
      comp.onModeToggle('by_org');
      expect((comp as any).rhMode()).toBe('organismes');
      comp.setRhJours(0, 0, '6');
      comp.toggleDeclinaisonParPoste(true);
      expect((comp as any).rhMode()).toBe('postes');
      // Les temps saisis par organisme ne sont pas perdus (lignes héritées).
      expect(comp.rhLines.some(l => l.id_organisme === 100)).toBe(true);
      // Entre deux modes sans « type de poste », le choix est gardé…
      comp.onModeToggle('none');
      expect((comp as any).rhMode()).toBe('postes');
      // … forcé dans un mode « + type de poste », relâché en en sortant.
      comp.onModeToggle('by_type_poste');
      comp.toggleDeclinaisonParPoste(false);
      comp.onModeToggle('by_type_poste');
      expect((comp as any).rhMode()).toBe('postes');
      comp.onModeToggle('none');
      expect((comp as any).rhMode()).toBe('global');
    });

    it('coût salarial manuel : idem sans déclinaison par organisme', () => {
      comp.onModeToggle('by_type_poste');
      comp.postes.set([{ id_poste: 5, id_pg: 1, id_organisme: 100, cout_jour: 300, nombre: 1 } as any]);
      comp.rhLines = [{
        id_poste: 5, id_organisme: null, finance: true,
        categorie_depense: 'fonctionnement', jours: { 0: 10 }, derived: true,
      }];
      expect(comp.getTypeCoutSalarial(0, 'fonctionnement')).toBe(3000);

      (comp as any).coutSalarialAuto.set(false);
      comp.updateTypeCoutSalarial(0, '900');
      comp.updateTypeCoutSalarialInvest(0, '100');
      expect(comp.getTypeCoutSalarial(0, 'fonctionnement')).toBe(900);
      expect(comp.getTypeFonctTotal(0)).toBe(900);
      expect(comp.getTypeInvestTotal(0)).toBe(100);
    });
  });

  // -------------------------------------------------------------------------
  // Mode toggle
  // -------------------------------------------------------------------------

  describe('onModeToggle', () => {
    it('should set ventilationMode to none', () => {
      comp.onModeToggle('none');
      expect((comp as any).ventilationMode()).toBe('none');
    });

    it('should set ventilationMode to by_org', () => {
      comp.onModeToggle('by_org');
      expect((comp as any).ventilationMode()).toBe('by_org');
    });

    it('should set ventilationMode to by_type', () => {
      comp.onModeToggle('by_type');
      expect((comp as any).ventilationMode()).toBe('by_type');
    });

    it('should set ventilationMode to by_org_type', () => {
      comp.onModeToggle('by_org_type');
      expect((comp as any).ventilationMode()).toBe('by_org_type');
    });

    // #627 — après un premier enregistrement en « + type de poste », le
    // `declinaison_par_poste` rechargé du serveur bloquait le tableau RH sur
    // les postes quel que soit le nouveau mode choisi.
    it('libère la déclinaison par poste quand on quitte un mode « + type de poste »', () => {
      // #735 — sans déclinaison par type de coût (cochée, elle déclinerait le
      // temps par poste dans tous les modes).
      (comp as any).declinaisonParTypeCout.set(false);
      comp.onModeToggle('by_type_poste');
      expect((comp as any).declinaisonParPoste()).toBe(true);
      expect(comp.rhMode()).toBe('postes');

      comp.onModeToggle('by_org_type');
      expect((comp as any).declinaisonParPoste()).toBe(false);
      expect(comp.rhMode()).toBe('organismes');

      comp.onModeToggle('by_type');
      expect(comp.rhMode()).toBe('global');
    });

    it('réaligne une déclinaison héritée du serveur sur le mode choisi', () => {
      // État rechargé : declinaison_par_poste=true mais mode sans poste.
      (comp as any).declinaisonParTypeCout.set(false);
      (comp as any).declinaisonParPoste.set(true);
      (comp as any).ventilationMode.set('by_type_poste');
      expect(comp.rhMode()).toBe('postes');

      comp.onModeToggle('none');
      expect(comp.rhMode()).toBe('global');
    });
  });

  describe('#597 catégorie de dépense — setRhCategorie', () => {
    it('synchronise finance : investissement/fonctionnement = financé', () => {
      comp.addRhLine();
      comp.setRhCategorie(0, 'investissement');
      expect(comp.rhLines[0].categorie_depense).toBe('investissement');
      expect(comp.rhLines[0].finance).toBe(true);
    });

    it('bénévolat partenariat = non financé', () => {
      comp.addRhLine();
      comp.setRhCategorie(0, 'benevolat_partenariat');
      expect(comp.rhLines[0].finance).toBe(false);
    });
  });

  // -------------------------------------------------------------------------
  // formatNum (limiter à 2 décimales — via getScoreRange upstream, mais
  // vérifions aussi les helpers numériques)
  // -------------------------------------------------------------------------

  describe('numeric precision', () => {
    it('should store floats from string input', () => {
      comp.updateDirectBudget(0, '1234.567');
      expect(comp.getDirectTotal(0).budget).toBeCloseTo(1234.567);
    });

    it('should handle integer input', () => {
      comp.updateTypeFonct(0, '10000');
      expect(comp.getTypeBudget(0).fonct).toBe(10000);
    });
  });

  // -------------------------------------------------------------------------
  // #228 — code calculé (préfixe 2 lettres : catégorie réserve OU type action)
  // -------------------------------------------------------------------------

  describe('previewCode (code d\'action calculé)', () => {
    // Le composant principal n'est pas instancié via Angular ; on reproduit ici
    // les 3 signaux + le computed previewCode pour valider la logique pure.
    function makeMini() {
      const categorieActionReserveOptions = signal<any[]>([]);
      const selectedTypeAction = signal<any>(null);
      const categorieActionReserveCtrl = { value: null as number | null };
      const previewCode = computed<string | null>(() => {
        const catId = categorieActionReserveCtrl.value;
        if (catId != null) {
          const cat = categorieActionReserveOptions().find((c: any) => c.id_nomenclature === catId);
          if (cat?.cd_nomenclature) {
            return cat.cd_nomenclature.substring(0, 2).toUpperCase();
          }
        }
        const ta = selectedTypeAction();
        if (ta) {
          const code = ta.cd_nomenclature || ta.mnemonique || '';
          let letters = '';
          for (const ch of code) {
            if (/[A-Za-z]/.test(ch)) letters += ch; else break;
          }
          if (letters) return letters.substring(0, 2).toUpperCase();
        }
        return null;
      });
      return { categorieActionReserveOptions, selectedTypeAction, categorieActionReserveCtrl, previewCode };
    }

    it('utilise le code de la catégorie réserve quand renseigné', () => {
      const m = makeMini();
      m.categorieActionReserveOptions.set([
        { id_nomenclature: 1, cd_nomenclature: 'CS', label: 'Connaissance et suivi' },
      ]);
      m.categorieActionReserveCtrl.value = 1;
      expect(m.previewCode()).toBe('CS');
    });

    it('priorise la catégorie réserve même si un type action est défini', () => {
      const m = makeMini();
      m.categorieActionReserveOptions.set([
        { id_nomenclature: 1, cd_nomenclature: 'IP', label: 'Interventions' },
      ]);
      m.categorieActionReserveCtrl.value = 1;
      m.selectedTypeAction.set({ id_nomenclature: 2, cd_nomenclature: 'CS1', label: 'Surveillance' });
      expect(m.previewCode()).toBe('IP');
    });

    it('fallback sur les lettres du type action quand pas de catégorie réserve', () => {
      const m = makeMini();
      m.categorieActionReserveCtrl.value = null;
      m.selectedTypeAction.set({ id_nomenclature: 1, cd_nomenclature: 'CS1.2', label: 'Suivi' });
      expect(m.previewCode()).toBe('CS');
    });

    it('extrait IP de IP1.5.3 (lettres de tête uniquement)', () => {
      const m = makeMini();
      m.categorieActionReserveCtrl.value = null;
      m.selectedTypeAction.set({ id_nomenclature: 1, cd_nomenclature: 'IP1.5.3', label: 'Pâturage' });
      expect(m.previewCode()).toBe('IP');
    });

    it('retourne null quand ni catégorie réserve ni type action', () => {
      const m = makeMini();
      m.categorieActionReserveCtrl.value = null;
      m.selectedTypeAction.set(null);
      expect(m.previewCode()).toBeNull();
    });
  });

  // -------------------------------------------------------------------------
  // #486 — code complet affiché AVANT enregistrement : le backend fournit le
  // rang ; tant qu'il n'a pas répondu on montre le préfixe suivi de « … », pour
  // ne jamais vider le bloc pendant la frappe.
  // -------------------------------------------------------------------------
  describe('#486 displayCode (aperçu avant enregistrement)', () => {
    function makeDisplay() {
      const resolvedCode = signal<string | null>(null);
      const previewCode = signal<string | null>(null);
      const displayCode = computed<string | null>(() => {
        const full = resolvedCode();
        if (full) return full;
        const prefix = previewCode();
        return prefix ? `${prefix}…` : null;
      });
      return { resolvedCode, previewCode, displayCode };
    }

    it('affiche le code complet dès que le backend a répondu', () => {
      const d = makeDisplay();
      d.previewCode.set('CS');
      d.resolvedCode.set('CS3');
      expect(d.displayCode()).toBe('CS3');
    });

    it('affiche le préfixe suivi de « … » tant que le rang est inconnu', () => {
      const d = makeDisplay();
      d.previewCode.set('IP');
      expect(d.displayCode()).toBe('IP…');
    });

    it('repasse en préfixe seul si le backend ne sait pas situer l\'action', () => {
      const d = makeDisplay();
      d.previewCode.set('CS');
      d.resolvedCode.set('CS2');
      d.resolvedCode.set(null); // ex. plan non résolu / erreur réseau
      expect(d.displayCode()).toBe('CS…');
    });

    it('n\'affiche rien tant qu\'aucun type ni catégorie n\'est choisi', () => {
      const d = makeDisplay();
      expect(d.displayCode()).toBeNull();
    });
  });

  // -------------------------------------------------------------------------
  // #485 — numéro fixé manuellement dans le code : normalisation du payload.
  // Reproduit l'expression de buildPayload : vide/0/négatif → null (retour à la
  // numérotation automatique), positif → entier.
  // -------------------------------------------------------------------------
  describe('#485 normalisation du numéro fixé (numero_manuel)', () => {
    const normalize = (raw: number | null): number | null =>
      raw != null && raw > 0 ? Math.floor(raw) : null;

    it('null (champ vide) → null (numérotation automatique)', () => {
      expect(normalize(null)).toBeNull();
    });

    it('0 → null (retour à la numérotation automatique)', () => {
      expect(normalize(0)).toBeNull();
    });

    it('valeur négative → null', () => {
      expect(normalize(-3)).toBeNull();
    });

    it('entier positif → conservé', () => {
      expect(normalize(4)).toBe(4);
    });

    it('décimal positif → tronqué à l\'entier', () => {
      expect(normalize(2.9)).toBe(2);
    });
  });

  // -------------------------------------------------------------------------
  // #374 — anneeIndexHasData : détecte une année réellement saisie (sert de
  // départ par défaut dans la modale « Appliquer aux années »).
  // -------------------------------------------------------------------------
  describe('#374 anneeIndexHasData', () => {
    function setup() {
      const c = createComponentInstance();
      c.operationAnnees = [];
      c.directTotals = {};
      for (let y = 2025; y <= 2031; y++) {
        c.operationAnnees.push({ annee: y, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} });
      }
      return c;
    }
    it('détecte un budget direct saisi', () => {
      const c = setup();
      c.directTotals[1] = { budget: 1000, etp: null };
      expect((c as any).anneeIndexHasData(0)).toBe(false);
      expect((c as any).anneeIndexHasData(1)).toBe(true);
    });
    it('détecte un ETP/jours direct saisi', () => {
      const c = setup();
      c.directTotals[6] = { budget: null, etp: 4 };
      expect((c as any).anneeIndexHasData(6)).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // Verrouillage des colonnes non programmées (saisie budget/ETP grisée)
  // -------------------------------------------------------------------------
  describe('isYearLocked', () => {
    it('verrouille les années dont la périodicité n\'est pas cochée', () => {
      const c = createComponentInstance();
      c.operationAnnees = [
        { annee: 2025, periodicite: true, budget: null, etp: null, periodicite_mensuelle: {} },
        { annee: 2026, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} },
      ];
      expect(c.isYearLocked(0)).toBe(false);
      expect(c.isYearLocked(1)).toBe(true);
    });

    it('verrouille un index hors plage (sécurité)', () => {
      const c = createComponentInstance();
      c.operationAnnees = [];
      expect(c.isYearLocked(0)).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // #452 — Types de métrique d'un indicateur de réponse selon le format
  //   SIMPLE (case décochée)  → « Pas de réponse » (vide) + Chiffrée + Textuelle
  //   GRILLE (case cochée)    → tous les types (Intervalle numérique inclus)
  // -------------------------------------------------------------------------
  describe('#452 buildResponseTypeOptions / buildGridTypeMetriqueOptions', () => {
    const NOMENCLATURES = [
      { id_nomenclature: 1, mnemonique: 'NUMERIQUE', label: 'Intervalle numérique' },
      { id_nomenclature: 2, mnemonique: 'CHIFFRE', label: 'Chiffre' },
      { id_nomenclature: 3, mnemonique: 'TEXTE', label: 'Texte' },
      { id_nomenclature: 4, mnemonique: 'INDETERMINE', label: 'Indéterminé' },
    ];

    it('saisie SIMPLE : n\'expose que Chiffrée et Textuelle (pas NUMERIQUE ni INDETERMINE)', () => {
      const ids = buildResponseTypeOptions(NOMENCLATURES, (k) => k).map(o => o.id);
      expect(ids).toEqual([2, 3]); // CHIFFRE, TEXTE
      expect(ids).not.toContain(1); // pas d'Intervalle numérique en saisie simple
    });

    it('mode GRILLE : expose tous les types sauf INDETERMINE (Intervalle numérique inclus)', () => {
      const mnemos = buildGridTypeMetriqueOptions(NOMENCLATURES).map(o => o.mnemonique);
      expect(mnemos).toEqual(['NUMERIQUE', 'CHIFFRE', 'TEXTE']);
      expect(mnemos).not.toContain('INDETERMINE');
    });
  });

  // -------------------------------------------------------------------------
  // #452 — setResponseFormat : mise à jour OPTIMISTE (l'éditeur de grille
  // s'affiche immédiatement, sans attendre l'aller-retour serveur), avec revert
  // si la sauvegarde réseau échoue.
  // -------------------------------------------------------------------------
  describe('#452 setResponseFormat — mise à jour optimiste', () => {
    function setup() {
      const c = createComponentInstance();
      (c as any).formatMetriqueOptions = signal([
        { id_nomenclature: 10, mnemonique: 'SIMPLE', label: 'Simple' },
        { id_nomenclature: 11, mnemonique: 'GRILLE', label: 'Grille' },
      ]);
      (c as any).existingOperation = signal({
        id_operation: 1,
        metriques: [{
          id_metrique: 5, indicateur_type: 'REPONSE',
          format_metrique_id: 10, format_metrique_mnemonique: 'SIMPLE',
        }],
      });
      const subj = new Subject<unknown>();
      const calls: { id: number; payload: unknown }[] = [];
      (c as any).enjeuService = {
        updateMetrique: (id: number, payload: unknown) => { calls.push({ id, payload }); return subj; },
      };
      const ref = (c as any).existingOperation().metriques[0];
      return { c, subj, calls, ref };
    }

    it('passe la métrique en GRILLE immédiatement, avant toute réponse serveur', () => {
      const { c, calls, ref } = setup();
      c.setResponseFormat(ref, true);
      const m = (c as any).existingOperation().metriques[0];
      expect(m.format_metrique_mnemonique).toBe('GRILLE'); // affichage instantané
      expect(m.format_metrique_id).toBe(11);
      expect(calls).toEqual([{ id: 5, payload: { format_metrique: 11 } }]); // save déclenché
    });

    it('restaure l\'état précédent si la sauvegarde échoue', () => {
      const { c, subj, ref } = setup();
      c.setResponseFormat(ref, true);
      expect((c as any).existingOperation().metriques[0].format_metrique_mnemonique).toBe('GRILLE');
      subj.error(new Error('network'));
      const m = (c as any).existingOperation().metriques[0];
      expect(m.format_metrique_mnemonique).toBe('SIMPLE'); // revert
      expect(m.format_metrique_id).toBe(10);
    });
  });

  // -------------------------------------------------------------------------
  // #452/#248 — applyPlanReadOnly : verrou lecture seule selon le statut du plan
  // (empêche le « cochée puis décochée » de la case grille sur un plan validé,
  //  où le PATCH renvoie 403).
  // -------------------------------------------------------------------------
  describe('#452 applyPlanReadOnly', () => {
    function comp(initial = false): OperationFormComponent {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).isReadOnly = signal(initial);
      return c;
    }

    it('verrouille le formulaire si le plan n\'est pas en brouillon', () => {
      for (const statut of ['valide', 'modifie', 'mi_parcours', 'archive', 'avis_csrpn']) {
        const c = comp(false);
        (c as any).applyPlanReadOnly(statut);
        expect(c.isReadOnly()).toBe(true);
      }
    });

    it('laisse le formulaire éditable si le plan est en brouillon', () => {
      const c = comp(false);
      (c as any).applyPlanReadOnly('draft');
      expect(c.isReadOnly()).toBe(false);
    });

    it('n\'abaisse jamais un verrou déjà posé (route lecture seule)', () => {
      const c = comp(true);
      (c as any).applyPlanReadOnly('draft');
      expect(c.isReadOnly()).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // #452 — handlePlanLocked : une mutation refusée (403, plan non modifiable)
  // verrouille le formulaire et l'explique (corbeille / case grille incluses).
  // -------------------------------------------------------------------------
  describe('#452 handlePlanLocked', () => {
    function comp() {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).isReadOnly = signal(false);
      const opened: unknown[] = [];
      (c as any).snackBar = { open: (...a: unknown[]) => opened.push(a) };
      (c as any).translate = { instant: (k: string) => k };
      return { c, opened };
    }

    it('sur 403 : verrouille le formulaire, affiche un message, et renvoie true', () => {
      const { c, opened } = comp();
      const handled = (c as any).handlePlanLocked({ status: 403 });
      expect(handled).toBe(true);
      expect(c.isReadOnly()).toBe(true);
      expect(opened.length).toBe(1);
    });

    it('sur une autre erreur : ne verrouille pas et renvoie false', () => {
      const { c, opened } = comp();
      const handled = (c as any).handlePlanLocked({ status: 500 });
      expect(handled).toBe(false);
      expect(c.isReadOnly()).toBe(false);
      expect(opened.length).toBe(0);
    });
  });

  // -------------------------------------------------------------------------
  // #452 — flushResponseGrids : enregistre le dernier état de grille en attente
  // au moment du submit (sinon l'auto-save débouncé est perdu si on valide
  // aussitôt → type/valeurs/libellés non sauvegardés, grille « vide » au reload).
  // -------------------------------------------------------------------------
  describe('#452 flushResponseGrids', () => {
    function comp(fail = false) {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).typeMetriqueOptions = signal([
        { id_nomenclature: 1351, mnemonique: 'CHIFFRE', label: 'Chiffre' },
      ]);
      (c as any).formatMetriqueOptions = signal([
        { id_nomenclature: 1371, mnemonique: 'GRILLE', label: 'Grille' },
      ]);
      const calls: { id: number; p: any }[] = [];
      (c as any).enjeuService = {
        updateMetrique: (id: number, p: any) => {
          calls.push({ id, p });
          return fail ? throwError(() => ({ status: 400 })) : of(p);
        },
      };
      (c as any).latestGridData = new Map();
      return { c, calls };
    }

    it('PATCHe le dernier état CHIFFRE de chaque grille en attente', () => {
      const { c, calls } = comp();
      (c as any).latestGridData.set(5, {
        nom_metrique: 'Taux', type_metrique: 1351,
        scores: { 1: { val: 0 }, 2: { val: 25 }, 3: { val: 50 }, 4: { val: 75 }, 5: { val: 100 } },
        _inactiveLevels: [],
      });
      let done = false;
      (c as any).flushResponseGrids().subscribe(() => { done = true; });
      expect(done).toBe(true);
      expect(calls.length).toBe(1);
      expect(calls[0].id).toBe(5);
      expect(calls[0].p.type_metrique).toBe(1351);
      expect(calls[0].p.format_metrique).toBe(1371); // GRILLE
      expect(calls[0].p.score_1_val).toBe(0);
      expect(calls[0].p.score_5_val).toBe(100);
    });

    it('sans grille en attente : ne déclenche aucun PATCH', () => {
      const { c, calls } = comp();
      let done = false;
      (c as any).flushResponseGrids().subscribe(() => { done = true; });
      expect(done).toBe(true);
      expect(calls.length).toBe(0);
    });

    it('mode strict : propage l\'erreur si une grille est rejetée (400)', () => {
      const { c } = comp(true);
      (c as any).latestGridData.set(5, { nom_metrique: '', type_metrique: 1351, scores: {}, _inactiveLevels: [] });
      let errored = false, completed = false;
      (c as any).flushResponseGrids(true).subscribe({ next: () => { completed = true; }, error: () => { errored = true; } });
      expect(errored).toBe(true);   // bloque la validation
      expect(completed).toBe(false);
    });

    it('mode tolérant (brouillon) : absorbe l\'erreur (ne bloque pas)', () => {
      const { c } = comp(true);
      (c as any).latestGridData.set(5, { nom_metrique: '', type_metrique: 1351, scores: {}, _inactiveLevels: [] });
      let errored = false, completed = false;
      (c as any).flushResponseGrids(false).subscribe({ next: () => { completed = true; }, error: () => { errored = true; } });
      expect(errored).toBe(false);
      expect(completed).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // #452 — Suppression d'un indicateur de réponse (saved + pending).
  // -------------------------------------------------------------------------
  describe('#452 suppression d\'indicateur de réponse', () => {
    it('removeResponseIndicator : supprime l\'indicateur et le retire de l\'action', () => {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).operationId = signal(2653);
      (c as any).existingOperation = signal({
        id_operation: 2653,
        metriques: [
          { id_metrique: 5, indicateur_id: 50, indicateur_type: 'REPONSE' },
          { id_metrique: 6, indicateur_id: 60, indicateur_type: 'REPONSE' },
        ],
      });
      (c as any).latestGridData = new Map();
      const deleted: number[] = [];
      (c as any).enjeuService = {
        deleteIndicateur: (id: number) => { deleted.push(id); return of(null); },
      };
      c.removeResponseIndicator(5);
      expect(deleted).toEqual([50]); // supprime l'indicateur (cascade métrique)
      const remaining = (c as any).existingOperation().metriques.map((m: any) => m.id_metrique);
      expect(remaining).toEqual([6]); // retiré localement
    });

    it('removePendingResponseIndicator : retire l\'élément à l\'index donné', () => {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).pendingResponseIndicators = [
        { nom_indicateur: 'A' }, { nom_indicateur: 'B' }, { nom_indicateur: 'C' },
      ];
      c.removePendingResponseIndicator(1);
      expect((c as any).pendingResponseIndicators.map((p: any) => p.nom_indicateur)).toEqual(['A', 'C']);
    });
  });

  // -------------------------------------------------------------------------
  // #452 — Intitulé d'indicateur de réponse obligatoire pour valider l'action.
  // -------------------------------------------------------------------------
  describe('#452 hasMissingResponseTitle', () => {
    const DEFAULT_NAME = 'Nouvel indicateur de réponse';
    function comp(saved: any[], pending: any[]): OperationFormComponent {
      const c = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (c as any).typesComplementaires = signal<any[]>([]);
      (c as any).typeDeSuivi = signal(null);
      (c as any).responseIndicators = () => saved;
      (c as any).pendingResponseIndicators = pending;
      (c as any).translate = {
        instant: (k: string) => k === 'enjeux.operations.newIndicatorDefault' ? DEFAULT_NAME : k,
      };
      return c;
    }

    it('vrai si un indicateur enregistré n\'a pas d\'intitulé (vide ou espaces)', () => {
      expect(comp([{ indicateur_nom: '' }], []).hasMissingResponseTitle()).toBe(true);
      expect(comp([{ indicateur_nom: '   ' }], []).hasMissingResponseTitle()).toBe(true);
    });

    it('vrai si l\'intitulé est resté le nom par défaut (non renommé)', () => {
      expect(comp([{ indicateur_nom: DEFAULT_NAME }], []).hasMissingResponseTitle()).toBe(true);
      expect(comp([], [{ nom_indicateur: DEFAULT_NAME }]).hasMissingResponseTitle()).toBe(true);
    });

    it('vrai si un indicateur en attente n\'a pas d\'intitulé', () => {
      expect(comp([], [{ nom_indicateur: '' }]).hasMissingResponseTitle()).toBe(true);
    });

    it('faux si tous les indicateurs ont un intitulé renseigné', () => {
      expect(comp([{ indicateur_nom: 'État du lac' }], [{ nom_indicateur: 'Suivi' }]).hasMissingResponseTitle()).toBe(false);
    });

    it('faux s\'il n\'y a aucun indicateur de réponse', () => {
      expect(comp([], []).hasMissingResponseTitle()).toBe(false);
    });
  });

  // -------------------------------------------------------------------------
  // #483 — changer le type d'action ne doit effacer aucune saisie
  // -------------------------------------------------------------------------
  describe('#483 — onTypeActionSelected conserve les saisies', () => {
    function makeComp(): OperationFormComponent {
      const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (comp as any).typesComplementaires = signal<any[]>([]);
      (comp as any).typeDeSuivi = signal(null);
      const selected = signal<any>(null);
      (comp as any).selectedTypeAction = selected;
      // #792 — un type CS parmi le principal et les complémentaires.
      const compl = signal<any[]>([]);
      (comp as any).typesComplementaires = compl;
      (comp as any).typeComplementaireSearchCtrl = new FormControl('');
      (comp as any).typeComplementaireSearchText = signal('');
      (comp as any).typeDeSuivi = computed(() =>
        [selected(), ...compl()].find(t => !!t && String(t.cd_nomenclature || '').startsWith('CS')) ?? null);
      (comp as any).isCSAction = computed(() => (comp as any).typeDeSuivi() !== null);
      (comp as any).estSuiviExistant = signal(false);
      (comp as any).availableInventaires = signal<any[]>([]);
      (comp as any).libelleDisplay = signal('');
      (comp as any).loadInventairesByTypeAction = jest.fn();
      (comp as any).syncConditionalValidators = jest.fn();
      (comp as any).setSuiviFieldsEnabled = jest.fn();
      (comp as any).categorieActionReserveCtrl = new FormControl<number | null>(null);
      (comp as any).categorieReserveAuto = null;
      (comp as any).categorieActionReserveOptions = signal([
        { id_nomenclature: 1401, cd_nomenclature: 'CS' },
        { id_nomenclature: 1403, cd_nomenclature: 'IP' },
        { id_nomenclature: 1405, cd_nomenclature: 'MS' },
      ]);
      (comp as any).form = new FormGroup({
        id_type_action: new FormControl(null),
        libelle: new FormControl(''),
        intitule_suivi: new FormControl(''),
        id_suivi: new FormControl(null),
        objectif_principal: new FormControl(''),
      });
      return comp;
    }

    describe('#788 — catégorie d\'action réserve pré-remplie depuis le type', () => {
      const CS11 = { id_nomenclature: 10, cd_nomenclature: 'CS.1.1' } as any;
      const IP2 = { id_nomenclature: 11, cd_nomenclature: 'IP.2' } as any;
      const GE1 = { id_nomenclature: 12, cd_nomenclature: 'GE.1' } as any;
      const cat = (c: OperationFormComponent) => (c as any).categorieActionReserveCtrl.value;

      it('type Gestref CS.1.1 → catégorie CS, puis suit le type', () => {
        const c = makeComp();
        c.onTypeActionSelected(CS11);
        expect(cat(c)).toBe(1401);
        c.onTypeActionSelected(IP2);
        expect(cat(c)).toBe(1403);
      });

      it('sans équivalent (GE) : rien n\'est posé', () => {
        const c = makeComp();
        c.onTypeActionSelected(GE1);
        expect(cat(c)).toBeNull();
      });

      it('une catégorie choisie à la main n\'est pas écrasée (MS)', () => {
        const c = makeComp();
        (c as any).categorieActionReserveCtrl.setValue(1405);
        c.onTypeActionSelected(CS11);
        expect(cat(c)).toBe(1405);
      });
    });

    const GA = { id_nomenclature: 1, cd_nomenclature: 'GA1' } as any;
    const CS1 = { id_nomenclature: 2, cd_nomenclature: 'CS1' } as any;
    const CS2 = { id_nomenclature: 3, cd_nomenclature: 'CS2' } as any;

    describe('#792 — types d\'action complémentaires', () => {
      const PA = { id_nomenclature: 4, cd_nomenclature: 'PA.1', label: 'Animation' } as any;

      it('un complémentaire CS fait passer l\'action en mode suivi, le retirer l\'en sort', () => {
        const c = makeComp();
        const form = (c as any).form as FormGroup;
        c.onTypeActionSelected(GA);
        form.get('libelle')?.setValue('Fauche et suivi');
        c.ajouterTypeComplementaire(CS2);
        expect(c.isCSAction()).toBe(true);
        expect((c as any).loadInventairesByTypeAction).toHaveBeenLastCalledWith('CS2');
        expect(form.get('libelle')?.disabled).toBe(true);
        expect(form.get('intitule_suivi')?.value).toBe('Fauche et suivi');

        c.retirerTypeComplementaire(CS2.id_nomenclature);
        expect(c.isCSAction()).toBe(false);
        expect(form.get('libelle')?.enabled).toBe(true);
      });

      it('ni doublon, ni le type principal parmi les complémentaires', () => {
        const c = makeComp();
        c.onTypeActionSelected(GA);
        c.ajouterTypeComplementaire(PA);
        c.ajouterTypeComplementaire(PA);
        c.ajouterTypeComplementaire(GA);
        expect(c.typesComplementaires().map(t => t.id_nomenclature)).toEqual([4]);
        // Le complémentaire devenu principal quitte la liste.
        c.onTypeActionSelected(PA);
        expect(c.typesComplementaires()).toEqual([]);
      });

      it('Q2 → c : plusieurs types sans libellé = libellé manquant', () => {
        const c = makeComp();
        c.onTypeActionSelected(GA);
        expect(c.libelleManquant()).toBe(false);
        c.ajouterTypeComplementaire(PA);
        expect(c.libelleManquant()).toBe(true);
        (c as any).form.get('libelle')?.setValue('Fauche et animation');
        expect(c.libelleManquant()).toBe(false);
      });
    });

    it('non-CS → CS : le libellé saisi devient l\'intitulé du suivi', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      c.onTypeActionSelected(GA);
      form.get('libelle')?.setValue('Comptage des oiseaux nicheurs');

      c.onTypeActionSelected(CS1);

      expect(form.get('intitule_suivi')?.value).toBe('Comptage des oiseaux nicheurs');
      expect(form.getRawValue().libelle).toBe('Comptage des oiseaux nicheurs');
      expect((c as any).libelleDisplay()).toBe('Comptage des oiseaux nicheurs');
    });

    it('CS → CS : ne réécrit pas l\'intitulé déjà saisi', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      c.onTypeActionSelected(CS1);
      form.get('intitule_suivi')?.setValue('Suivi avifaune');
      form.get('libelle')?.setValue('Suivi avifaune');
      form.get('objectif_principal')?.setValue('Évaluer la population');

      c.onTypeActionSelected(CS2);

      expect(form.get('intitule_suivi')?.value).toBe('Suivi avifaune');
      expect(form.get('objectif_principal')?.value).toBe('Évaluer la population');
    });

    it('CS → non-CS : l\'intitulé du suivi est conservé comme libellé', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      c.onTypeActionSelected(CS1);
      form.get('intitule_suivi')?.setValue('Suivi avifaune');

      c.onTypeActionSelected(GA);

      expect(form.get('libelle')?.value).toBe('Suivi avifaune');
      expect(form.get('intitule_suivi')?.value).toBe('Suivi avifaune');
    });

    it('aller-retour non-CS → CS → non-CS : aucune perte', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      c.onTypeActionSelected(GA);
      form.get('libelle')?.setValue('Comptage des oiseaux nicheurs');

      c.onTypeActionSelected(CS1);
      c.onTypeActionSelected(GA);

      expect(form.get('libelle')?.value).toBe('Comptage des oiseaux nicheurs');
    });

    it('abandonne un suivi existant absent du nouveau type, sans vider les champs', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      (c as any).estSuiviExistant.set(true);
      form.get('id_suivi')?.setValue(42);
      form.get('objectif_principal')?.setValue('Évaluer la population');

      (c as any).dropStaleSuiviSelection([{ id_suivi_inventaire: 99 }]);

      expect(form.get('id_suivi')?.value).toBeNull();
      expect((c as any).estSuiviExistant()).toBe(false);
      expect(form.get('objectif_principal')?.value).toBe('Évaluer la population');
    });

    it('conserve la sélection si le suivi existe toujours pour le nouveau type', () => {
      const c = makeComp();
      const form = (c as any).form as FormGroup;
      (c as any).estSuiviExistant.set(true);
      form.get('id_suivi')?.setValue(42);

      (c as any).dropStaleSuiviSelection([{ id_suivi_inventaire: 42 }]);

      expect(form.get('id_suivi')?.value).toBe(42);
      expect((c as any).estSuiviExistant()).toBe(true);
    });
  });

  describe('#561 — « Respectez-vous strictement le protocole ? » facultatif', () => {
    function makeComp(campanule: boolean): OperationFormComponent {
      const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (comp as any).typesComplementaires = signal<any[]>([]);
      (comp as any).typeDeSuivi = signal(null);
      (comp as any).isCSAction = () => true;
      (comp as any).estSuiviExistant = () => false;
      (comp as any).fb = new FormBuilder();
      (comp as any).suiviProtocoles = signal<any[]>([]);
      (comp as any).initForm();
      (comp as any).setProtocoles([{ protocole_dans_campanule: campanule }]);
      return comp;
    }

    it('ne rend jamais respect_protocole obligatoire, même en mode CAMPanule', () => {
      const c = makeComp(true);
      (c as any).syncConditionalValidators();
      const ctrl = (c as any).protocolesArray.at(0).get('respect_protocole');
      expect(ctrl.hasValidator(Validators.required)).toBe(false);
      expect(ctrl.valid).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // #588 — Le type d'action est obligatoire (et doit être marqué par une *)
  // -------------------------------------------------------------------------

  describe("#588 — type d'action obligatoire", () => {
    function makeForm(): FormGroup {
      const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (comp as any).typesComplementaires = signal<any[]>([]);
      (comp as any).typeDeSuivi = signal(null);
      (comp as any).fb = new FormBuilder();
      (comp as any).initForm();
      return (comp as any).form as FormGroup;
    }

    it('applique Validators.required sur id_type_action', () => {
      const ctrl = makeForm().get('id_type_action')!;
      expect(ctrl.hasValidator(Validators.required)).toBe(true);
    });

    it('rend le formulaire invalide tant que le type d\'action est vide', () => {
      const form = makeForm();
      expect(form.get('id_type_action')!.valid).toBe(false);
      form.get('id_type_action')!.setValue(42);
      expect(form.get('id_type_action')!.valid).toBe(true);
    });
  });

  describe('#663 — action de restauration obligatoire, non précochée', () => {
    function makeForm(): FormGroup {
      const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
      // #792 — types d'action complémentaires (aucun par défaut).
      (comp as any).typesComplementaires = signal<any[]>([]);
      (comp as any).typeDeSuivi = signal(null);
      (comp as any).fb = new FormBuilder();
      (comp as any).initForm();
      return (comp as any).form as FormGroup;
    }

    it('démarre sans réponse (ni oui ni non)', () => {
      expect(makeForm().get('action_restauration')!.value).toBeNull();
    });

    it('est requise : invalide tant que non renseignée', () => {
      const ctrl = makeForm().get('action_restauration')!;
      expect(ctrl.hasValidator(Validators.required)).toBe(true);
      expect(ctrl.valid).toBe(false);
    });

    it('« Non » (false) est une réponse valide', () => {
      const ctrl = makeForm().get('action_restauration')!;
      ctrl.setValue(false);
      expect(ctrl.valid).toBe(true);
      ctrl.setValue(true);
      expect(ctrl.valid).toBe(true);
    });
  });

  // -------------------------------------------------------------------------
  // #560 — Tableau RH dérivé (déclinaison par poste / ventilation par organisme)
  // -------------------------------------------------------------------------

  describe('lignes RH dérivées (#560)', () => {
    beforeEach(() => {
      comp.rhLines = [];
      (comp as any).declinaisonParPoste.set(false);
      // #735 — coûts non détaillés : le temps n'est décliné par poste que par
      // la case dédiée (sinon global ou par organisme).
      (comp as any).declinaisonParTypeCout.set(false);
      (comp as any).ventilationMode.set('none');
      (comp as any).postes.set([
        { id_poste: 1, libelle: 'Conservateur', organisme_nom: 'RNF', finance_par_defaut: true },
        { id_poste: 2, libelle: 'Bénévole', organisme_nom: 'RNF', finance_par_defaut: false },
      ]);
    });

    it('affiche une saisie globale sans déclinaison ni ventilation par organisme (#580)', () => {
      expect((comp as any).rhMode()).toBe('global');
    });

    it('propose une ligne de temps total sans cible en mode global (#580)', () => {
      (comp as any).syncRhLines();
      expect(comp.rhLines.length).toBe(1);
      const [line] = comp.rhLines;
      expect(line.id_poste).toBeNull();
      expect(line.id_organisme).toBeNull();
      expect(line.derived).toBe(true);
    });

    it('préserve le temps total saisi lors d\'une resynchronisation en mode global (#580)', () => {
      (comp as any).syncRhLines();
      comp.setRhJours(0, 0, '12');
      // Une resynchronisation (ex. cibles rechargées) est idempotente : la ligne
      // globale et ses jours doivent subsister.
      (comp as any).syncRhLines();
      const global = comp.rhLines.find(l => l.id_poste == null && l.id_organisme == null);
      expect(global).toBeDefined();
      expect(global!.jours[0]).toBe(12);
      expect(comp.rhLines.length).toBe(1);
    });

    it('#759 — aucune ventilation : les lignes de temps total fusionnent en une seule', () => {
      comp.rhLines = [
        { id_poste: null, id_organisme: null, finance: true, categorie_depense: 'fonctionnement', jours: { 0: 25, 1: 20 }, derived: true },
        { id_poste: null, id_organisme: null, finance: false, categorie_depense: 'benevolat_partenariat', jours: { 0: 6, 2: 3 }, derived: false },
      ];
      (comp as any).syncRhLines();
      expect((comp as any).rhTotalUnique()).toBe(true);
      expect(comp.rhLines.length).toBe(1);
      const [line] = comp.rhLines;
      expect(line.jours).toEqual({ 0: 31, 1: 20, 2: 3 });
      expect(line.finance).toBe(true);
      expect(line.categorie_depense).toBe('fonctionnement');
      expect(line.derived).toBe(true);
      expect(comp.hasRhNonFinance()).toBe(false);
    });

    it('#759 — par type de budget : les lignes globales par catégorie restent distinctes', () => {
      (comp as any).ventilationMode.set('by_type');
      comp.rhLines = [
        { id_poste: null, id_organisme: null, finance: true, categorie_depense: 'fonctionnement', jours: { 0: 25 }, derived: true },
        { id_poste: null, id_organisme: null, finance: false, categorie_depense: 'benevolat_partenariat', jours: { 0: 6 }, derived: false },
      ];
      (comp as any).syncRhLines();
      expect((comp as any).rhTotalUnique()).toBe(false);
      expect(comp.rhLines.length).toBe(2);
    });

    it('#759 — gabarit : ni ajout de ligne ni sous-totaux agent / partenaire pour le temps total unique', () => {
      const html = readFileSync(join(__dirname, 'operation-form.component.html'), 'utf8');
      expect(html).toMatch(/@if \(hasRhNonFinance\(\) && !rhTotalUnique\(\)\)/);
      expect(html).toMatch(/@if \(!isReadOnly\(\) && !rhTotalUnique\(\)\) \{\s*<div class="rh-controls">/);
    });

    it('démarre vide en mode postes : saisie manuelle (#606)', () => {
      comp.toggleDeclinaisonParPoste(true);
      expect((comp as any).rhMode()).toBe('postes');
      // Plus d'auto-remplissage d'une ligne par poste (#606).
      expect(comp.rhLines.length).toBe(0);
    });

    it('ajoute manuellement une ligne pour un poste (#606)', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1);
      expect(comp.rhLines[0].id_poste).toBe(1);
      // Une ligne ajoutée reste éditable / supprimable.
      expect(comp.rhLines[0].derived).toBe(false);
    });

    it('hérite du financement de la fonction du poste ciblé', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1);
      expect(comp.rhLines[0].finance).toBe(true);
      comp.addRhLine();
      comp.setRhTarget(1, 2);
      expect(comp.rhLines[1].finance).toBe(false);
    });

    it('décline une ligne par organisme quand le budget est ventilé par organisme', () => {
      comp.onModeToggle('by_org');
      expect((comp as any).rhMode()).toBe('organismes');
      expect(comp.rhLines.map(l => l.id_organisme)).toEqual([100, 101]);
      expect(comp.rhLines.every(l => l.id_poste === null)).toBe(true);
    });

    it('préserve les jours saisis lors d\'une resynchronisation en mode postes', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1);
      comp.setRhJours(0, 0, '8');
      // Une nouvelle synchronisation (ex. postes rechargés) ne doit rien perdre.
      (comp as any).syncRhLines();
      expect(comp.getRhJours(0, 0)).toBe(8);
      expect(comp.rhLines.length).toBe(1);
    });

    it('écarte les lignes qui ne correspondent plus au mode', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1);
      comp.setRhJours(0, 0, '8');
      // Passage en ventilation par organisme : les lignes par poste n'ont plus
      // de sens, seules les lignes par organisme subsistent.
      comp.toggleDeclinaisonParPoste(false);
      comp.onModeToggle('by_org');
      expect(comp.rhLines.every(l => l.id_poste === null)).toBe(true);
      expect(comp.rhLines.map(l => l.id_organisme)).toEqual([100, 101]);
    });

    it('totalise les jours par année, financé et non financé séparément', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1); // Conservateur, financé
      comp.addRhLine();
      comp.setRhTarget(1, 2); // Bénévole, non financé
      comp.setRhJours(0, 0, '8');
      comp.setRhJours(1, 0, '5');
      expect(comp.getRhYearTotal(0)).toBe(13);
      expect(comp.getRhYearTotalByFinance(0, true)).toBe(8);
      expect(comp.getRhYearTotalByFinance(0, false)).toBe(5);
      expect(comp.hasRhNonFinance()).toBe(true);
    });

    // #611 — deux postes homonymes sont indiscernables dans le menu déroulant.
    it('numérote les postes homonymes dans la liste de choix', () => {
      comp.postes.set([
        { id_poste: 1, id_pg: 1, libelle: 'Conservateur', nombre: 1 } as any,
        { id_poste: 2, id_pg: 1, libelle: 'Animateur nature', nombre: 1 } as any,
        { id_poste: 3, id_pg: 1, libelle: 'Animateur nature', nombre: 1 } as any,
      ]);
      expect(comp.posteLabel(comp.postes()[0])).toBe('Conservateur');
      expect(comp.posteLabel(comp.postes()[1])).toBe('Animateur nature 1');
      expect(comp.posteLabel(comp.postes()[2])).toBe('Animateur nature 2');
      // Le libellé d'une ligne RH dérivée suit la même numérotation.
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 3);
      expect(comp.rhLineLabel(comp.rhLines[0])).toBe('Animateur nature 2');
    });

    it('affiche l\'organisme sous le libellé du poste', () => {
      comp.toggleDeclinaisonParPoste(true);
      comp.addRhLine();
      comp.setRhTarget(0, 1);
      expect(comp.rhLineLabel(comp.rhLines[0])).toBe('Conservateur');
      expect(comp.rhLineSubLabel(comp.rhLines[0])).toBe('RNF');
    });
  });
});

// ===========================================================================
// #531 — Lien « Voir le suivi de l'action » depuis la page de modification
// ===========================================================================

describe('OperationFormComponent — lien vers le suivi de l\'action (#531)', () => {
  function makeInstance(router: { navigate: jest.Mock }): OperationFormComponent {
    const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
    // #792 — types d'action complémentaires (aucun par défaut).
    (comp as any).typesComplementaires = signal<any[]>([]);
    (comp as any).typeDeSuivi = signal(null);
    (comp as any).router = router;
    (comp as any).planSlug = signal<string | null>(null);
    (comp as any).operationId = signal<number | null>(null);
    return comp;
  }

  it('navigue vers la page globale de suivi de l\'action en édition', () => {
    const router = { navigate: jest.fn() };
    const c = makeInstance(router);
    (c as any).planSlug.set('plan-x');
    (c as any).operationId.set(42);

    c.goToSuivi();

    expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-x', 'suivi-actions', 'action', 42]);
  });

  it('ne navigue pas en création (aucune action enregistrée)', () => {
    const router = { navigate: jest.fn() };
    const c = makeInstance(router);
    (c as any).planSlug.set('plan-x');
    (c as any).operationId.set(null);

    c.goToSuivi();

    expect(router.navigate).not.toHaveBeenCalled();
  });

  it('navigue vers la fiche synthétique de l\'action en édition', () => {
    const router = { navigate: jest.fn() };
    const c = makeInstance(router);
    (c as any).planSlug.set('plan-x');
    (c as any).operationId.set(42);

    c.goToFiche();

    expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-x', 'enjeux', 'operations', 42, 'fiche']);
  });

  it('ne navigue pas vers la fiche en création', () => {
    const router = { navigate: jest.fn() };
    const c = makeInstance(router);
    (c as any).planSlug.set('plan-x');
    (c as any).operationId.set(null);

    c.goToFiche();

    expect(router.navigate).not.toHaveBeenCalled();
  });

});

// ===========================================================================
// #641 — Paramétrage de ventilation mémorisé d'une action à l'autre
// ===========================================================================

describe('OperationFormComponent — paramétrage de ventilation par défaut (#641)', () => {
  function makeInstance(defaults: any, planId: number | null = 7): {
    comp: OperationFormComponent;
    getVentilationDefaults: jest.Mock;
    syncRhLines: jest.Mock;
  } {
    const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
    // #792 — types d'action complémentaires (aucun par défaut).
    (comp as any).typesComplementaires = signal<any[]>([]);
    (comp as any).typeDeSuivi = signal(null);
    const getVentilationDefaults = jest.fn().mockReturnValue(of(defaults));
    const syncRhLines = jest.fn();
    (comp as any).planId = signal<number | null>(planId);
    (comp as any).isEditMode = signal(false);
    (comp as any).isReadOnly = signal(false);
    (comp as any).ventilationMode = signal<string>('none');
    (comp as any).declinaisonParPoste = signal(false);
    (comp as any).declinaisonParTypeCout = signal(true);
    (comp as any).coutSalarialAuto = signal(true);
    (comp as any).isPosteVentilation = computed(() => {
      const m = (comp as any).ventilationMode();
      return m === 'by_type_poste' || m === 'by_org_type_poste';
    });
    (comp as any).parametrageRepris = signal(null);
    // #930 — « Par année » / « Globale sur la période ».
    (comp as any).programmationGlobale = signal(false);
    (comp as any).operationAnnees = [];
    (comp as any).mergeBudgetIntoFirstColumn = jest.fn();
    (comp as any).clearYearBudget = jest.fn();
    (comp as any).rhLines = [];
    (comp as any).enjeuService = { getVentilationDefaults };
    (comp as any).syncRhLines = syncRhLines;
    return { comp, getVentilationDefaults, syncRhLines };
  }

  it('reprend le mode et les deux cases de la dernière action saisie', () => {
    const { comp, getVentilationDefaults } = makeInstance({
      plan_id: 7,
      source_operation_id: 12,
      ventilation_mode: 'by_org_type_poste',
      declinaison_par_type_cout: false,
      cout_salarial_auto: false,
    });

    (comp as any).applyVentilationDefaults();

    expect(getVentilationDefaults).toHaveBeenCalledWith(7);
    expect((comp as any).ventilationMode()).toBe('by_org_type_poste');
    expect((comp as any).declinaisonParTypeCout()).toBe(false);
    expect((comp as any).coutSalarialAuto()).toBe(false);
    // Le mode « + type de poste » réaligne la déclinaison par poste et le tableau RH.
    expect((comp as any).declinaisonParPoste()).toBe(true);
  });

  it('garde les valeurs par défaut quand le plan n\'a encore aucune action', () => {
    const { comp } = makeInstance({
      plan_id: 7,
      source_operation_id: null,
      ventilation_mode: 'none',
      declinaison_par_type_cout: true,
      cout_salarial_auto: true,
    });
    (comp as any).declinaisonParTypeCout.set(true);

    (comp as any).applyVentilationDefaults();

    expect((comp as any).ventilationMode()).toBe('none');
    expect((comp as any).declinaisonParTypeCout()).toBe(true);
    expect((comp as any).coutSalarialAuto()).toBe(true);
  });

  it('dit de quelle action le paramétrage est repris (#930)', () => {
    const { comp } = makeInstance({
      plan_id: 7, source_operation_id: 12, source_operation_libelle: 'Fauche tardive',
      source_plan_parent: false, ventilation_mode: 'by_type',
      declinaison_par_type_cout: true, cout_salarial_auto: true,
    });
    (comp as any).applyVentilationDefaults();
    expect((comp as any).parametrageRepris()).toEqual({ libelle: 'Fauche tardive', planParent: false });
  });

  it('signale un paramétrage repris de la version précédente (#930)', () => {
    const { comp } = makeInstance({
      plan_id: 7, source_operation_id: 40, source_operation_libelle: 'Pâturage',
      source_plan_parent: true, ventilation_mode: 'by_org',
      declinaison_par_type_cout: true, cout_salarial_auto: true,
    });
    (comp as any).applyVentilationDefaults();
    expect((comp as any).parametrageRepris()).toEqual({ libelle: 'Pâturage', planParent: true });
    expect((comp as any).ventilationMode()).toBe('by_org');
  });

  it('reprend « Globale sur la période » de la dernière action (#930, retour du 04/12)', () => {
    const { comp } = makeInstance({
      plan_id: 7, source_operation_id: 12, source_operation_libelle: 'Fauche tardive',
      ventilation_mode: 'by_type', programmation_globale: true,
      declinaison_par_type_cout: true, cout_salarial_auto: true,
    });
    (comp as any).applyVentilationDefaults();
    expect((comp as any).programmationGlobale()).toBe(true);
  });

  it('reprend « Par année » de la dernière action (#930)', () => {
    const { comp } = makeInstance({
      plan_id: 7, source_operation_id: 12, ventilation_mode: 'by_type',
      programmation_globale: false,
    });
    (comp as any).programmationGlobale.set(true);
    (comp as any).applyVentilationDefaults();
    expect((comp as any).programmationGlobale()).toBe(false);
  });

  it('ne bascule pas « Par année » / « Globale » si un montant est déjà saisi (#930)', () => {
    const { comp } = makeInstance({
      plan_id: 7, source_operation_id: 12, ventilation_mode: 'by_type',
      programmation_globale: true,
    });
    (comp as any).operationAnnees = [{ annee: 2026 }];
    (comp as any).budgetIndexHasData = jest.fn().mockReturnValue(true);
    (comp as any).applyVentilationDefaults();
    expect((comp as any).programmationGlobale()).toBe(false);
  });

  it('ne dit rien quand rien n\'est repris (#930)', () => {
    const { comp } = makeInstance({ plan_id: 7, source_operation_id: null, ventilation_mode: 'none' });
    (comp as any).applyVentilationDefaults();
    expect((comp as any).parametrageRepris()).toBeNull();
  });

  it('ne réclame rien au serveur sans plan résolu, en édition ou en lecture seule', () => {
    const noPlan = makeInstance({ source_operation_id: 12 }, null);
    (noPlan.comp as any).applyVentilationDefaults();
    expect(noPlan.getVentilationDefaults).not.toHaveBeenCalled();

    const edit = makeInstance({ source_operation_id: 12 });
    (edit.comp as any).isEditMode.set(true);
    (edit.comp as any).applyVentilationDefaults();
    expect(edit.getVentilationDefaults).not.toHaveBeenCalled();

    const readOnly = makeInstance({ source_operation_id: 12 });
    (readOnly.comp as any).isReadOnly.set(true);
    (readOnly.comp as any).applyVentilationDefaults();
    expect(readOnly.getVentilationDefaults).not.toHaveBeenCalled();
  });
});

// ---------------------------------------------------------------------------
// #715 — la fiche action et le module Inventaires saisissent le même suivi
// ---------------------------------------------------------------------------

describe('OperationFormComponent — suivi partagé avec le module Inventaires (#715)', () => {
  const CS8 = { id_nomenclature: 8, cd_nomenclature: 'CS8', label: 'Inventaire de la faune' } as any;

  function makeComp(protocolesExistants: any[] = []): OperationFormComponent {
    const comp = createComponentInstance();
    (comp as any).fb = new FormBuilder();
    (comp as any).initForm();
    (comp as any).translate = { instant: (k: string) => k };
    const selected = signal<any>(CS8);
    (comp as any).selectedTypeAction = selected;
    (comp as any).isCSAction = computed(() => String(selected()?.cd_nomenclature || '').startsWith('CS'));
    (comp as any).estSuiviExistant = signal(false);
    (comp as any).suiviProtocoles = signal<any[]>([]);
    (comp as any).categorieActionReserveCtrl = new FormControl(null);
    (comp as any).currentIndicateurId = () => null;
    comp.taxonItems = [];
    comp.habitatItems = [];
    (comp as any).finances = [];
    (comp as any).pendingEmprise = signal(undefined);
    (comp as any).existingOperation = signal(null);  // #751 — lu par buildPayload
    (comp as any).form.patchValue({ id_type_action: CS8.id_nomenclature, intitule_suivi: 'Suivi des chiroptères' });
    (comp as any).setProtocoles(protocolesExistants);
    return comp;
  }

  const proto = (c: OperationFormComponent, i: number) => (c as any).protocolesArray.at(i) as FormGroup;

  const payloadSuivi = (c: OperationFormComponent) => ((c as any).buildPayload().suivi_inventaire ?? {}) as any;

  it('garde les protocoles 2..n et les champs propres à l\'inventaire du premier', () => {
    const c = makeComp([
      { id_protocole: 1, protocole_dans_campanule: false, nom_protocole: 'Transect',
        periode_suivi: 'AVRIL,MAI', documentation_disponible: true, url_documentation: 'https://doc' },
      { id_protocole: 2, protocole_dans_campanule: true, cd_protocole_campanule: 42,
        protocole_campanule_nom: 'STOC' },
    ]);
    proto(c, 0).patchValue({ protocole_dans_campanule: false, nom_protocole: 'Transect modifié' });

    const protocoles = payloadSuivi(c).protocoles;

    expect(protocoles).toHaveLength(2);
    expect(protocoles[0]).toMatchObject({
      nom_protocole: 'Transect modifié', periode_suivi: 'AVRIL,MAI',
      documentation_disponible: true, url_documentation: 'https://doc',
    });
    expect(protocoles[0].id_protocole).toBeUndefined();
    expect(protocoles[1]).toMatchObject({ cd_protocole_campanule: 42, protocole_campanule_nom: 'STOC' });
  });

  it('nouveau suivi : un seul protocole, celui saisi', () => {
    const c = makeComp();
    proto(c, 0).patchValue({ protocole_dans_campanule: true, cd_protocole_campanule: 42, protocole_campanule_nom: 'STOC' });
    const protocoles = payloadSuivi(c).protocoles;
    expect(protocoles).toHaveLength(1);
    expect(protocoles[0]).toMatchObject({ cd_protocole_campanule: 42 });
  });

  // #732 — plusieurs protocoles saisis depuis la fiche action.
  it('#732 — un formulaire vierge démarre avec un bloc protocole', () => {
    expect((makeComp() as any).protocolesArray.length).toBe(1);
  });

  it('#732 — nouveau suivi : chaque protocole ajouté est envoyé', () => {
    const c = makeComp();
    proto(c, 0).patchValue({ protocole_dans_campanule: true, cd_protocole_campanule: 42, protocole_campanule_nom: 'STOC' });
    (c as any).addProtocole();
    proto(c, 1).patchValue({ protocole_dans_campanule: false, nom_protocole: 'Points d\'écoute' });

    const protocoles = payloadSuivi(c).protocoles;

    expect(protocoles).toHaveLength(2);
    expect(protocoles[0]).toMatchObject({ cd_protocole_campanule: 42 });
    expect(protocoles[1]).toMatchObject({ nom_protocole: 'Points d\'écoute' });
  });

  it('#732 — retirer le premier protocole ne transfère pas ses champs au second', () => {
    const c = makeComp([
      { id_protocole: 1, protocole_dans_campanule: false, nom_protocole: 'Transect', periode_suivi: 'AVRIL,MAI' },
      { id_protocole: 2, protocole_dans_campanule: false, nom_protocole: 'Points d\'écoute' },
    ]);
    expect((c as any).protocolesArray.length).toBe(2);

    (c as any).removeProtocole(0);
    const protocoles = payloadSuivi(c).protocoles;

    expect(protocoles).toHaveLength(1);
    expect(protocoles[0].nom_protocole).toBe('Points d\'écoute');
    expect(protocoles[0].periode_suivi).toBeUndefined();
  });

  it('#732 — le dernier bloc protocole ne se retire pas', () => {
    const c = makeComp();
    (c as any).removeProtocole(0);
    expect((c as any).protocolesArray.length).toBe(1);
  });

  it('#732 — mention d\'ergonomie au-delà de 3 protocoles', () => {
    const c = makeComp();
    for (let i = 0; i < 3; i++) (c as any).addProtocole();
    expect((c as any).protocolesArray.length).toBe(4);
    expect((c as any).showProtocolesSoftLimitHint).toBe(true);
  });

  it('#732 — « protocole standardisé ? » requis sur chaque bloc, protocole choisi si oui', () => {
    const c = makeComp();
    (c as any).addProtocole();
    proto(c, 1).patchValue({ protocole_dans_campanule: true });
    (c as any).syncConditionalValidators();
    (c as any).fieldLabelKeys = {
      protocole_dans_campanule: 'enjeux.operations.protocoleCampanule',
      cd_protocole_campanule: 'enjeux.operations.protocoleNom',
    };

    expect(proto(c, 0).get('protocole_dans_campanule')?.hasValidator(Validators.required)).toBe(true);
    expect(proto(c, 0).get('cd_protocole_campanule')?.hasValidator(Validators.required)).toBe(false);
    expect(proto(c, 1).get('cd_protocole_campanule')?.hasValidator(Validators.required)).toBe(true);
    expect((c as any).collectInvalidFieldLabels()).toEqual(
      expect.arrayContaining(['enjeux.operations.protocoleCampanule', 'enjeux.operations.protocoleNom']),
    );
  });

  it('un champ vidé est envoyé vide pour être effacé', () => {
    const c = makeComp();
    (c as any).form.patchValue({ objectif_secondaire: '', cible_secondaire: '' });
    const suivi = payloadSuivi(c);
    expect(suivi.objectif_secondaire).toBe('');
    expect(suivi.cible_secondaire).toBe('');
    expect(suivi.taxon_taxref).toBe('');
    expect(suivi.date_lancement_suivi).toBeNull();
  });

  it('retirer tous les habitats efface aussi leurs noms (habitat_ref)', () => {
    const c = makeComp();
    c.habitatItems = [];
    const suivi = payloadSuivi(c);
    expect(suivi.habitats).toEqual([]);
    expect(suivi.habitat_ref).toBe('');
  });

  it('transmet le type d\'action au suivi', () => {
    expect(payloadSuivi(makeComp()).id_type_action).toBe(CS8.id_nomenclature);
  });
});

describe('OperationFormComponent — programmation globale sur la période (#735)', () => {
  function makeComp(): OperationFormComponent {
    const comp = createComponentInstance();
    (comp as any).fb = new FormBuilder();
    (comp as any).initForm();
    (comp as any).translate = { instant: (k: string, p?: any) => (p ? `${k}:${JSON.stringify(p)}` : k) };
    (comp as any).selectedTypeAction = signal<any>(null);
    (comp as any).isCSAction = computed(() => false);
    (comp as any).estSuiviExistant = signal(false);
    (comp as any).suiviProtocoles = signal<any[]>([]);
    (comp as any).categorieActionReserveCtrl = new FormControl(null);
    (comp as any).currentIndicateurId = () => null;
    comp.taxonItems = [];
    comp.habitatItems = [];
    (comp as any).finances = [];
    (comp as any).pendingEmprise = signal(undefined);
    (comp as any).existingOperation = signal(null);  // #751 — lu par buildPayload
    (comp as any).form.patchValue({ libelle: 'Action globale' });
    (comp as any).ventilationMode.set('by_type');
    (comp as any).declinaisonParTypeCout.set(false);
    comp.operationAnnees = [
      { annee: 2028, periodicite: true, budget: null, etp: null, periodicite_mensuelle: {} },
      { annee: 2029, periodicite: true, budget: null, etp: null, periodicite_mensuelle: {} },
    ];
    return comp;
  }

  it('n\'affiche qu\'une colonne « période » en saisie globale', () => {
    const c = makeComp();
    expect(c.budgetAnnees()).toHaveLength(2);
    (c as any).programmationGlobale.set(true);
    expect(c.budgetAnnees()).toHaveLength(1);
    expect(c.periodeLabel()).toBe('2028–2029');
    // Une année non programmée sort de la période affichée.
    c.operationAnnees[1].periodicite = false;
    expect(c.periodeLabel()).toBe('2028');
  });

  it('annuel → global : cumule les montants et les jours des années', () => {
    const c = makeComp();
    c.updateTypeFonct(0, '12000');
    c.updateTypeFonct(1, '8000');
    c.rhLines = [{ id_poste: null, id_organisme: null, finance: true,
      categorie_depense: 'fonctionnement', jours: { 0: 100, 1: 50 }, derived: true }] as any;
    (c as any).applyProgrammationGlobale(true);
    expect(c.getTypeBudget(0).fonct).toBe(20000);
    expect(c.getTypeBudget(1).fonct).toBeNull();
    expect(c.rhLines[0].jours[0]).toBe(150);
    expect(c.rhLines[0].jours[1]).toBeNull();
  });

  it('global → annuel : vide la colonne période', () => {
    const c = makeComp();
    (c as any).programmationGlobale.set(true);
    c.updateTypeFonct(0, '20000');
    (c as any).applyProgrammationGlobale(false);
    expect(c.getTypeBudget(0).fonct).toBeNull();
    expect((c as any).programmationGlobale()).toBe(false);
  });

  it('décocher une année ne vide pas la colonne période', () => {
    const c = makeComp();
    (c as any).programmationGlobale.set(true);
    c.updateTypeFonct(0, '20000');
    c.togglePeriodicite(0);
    expect(c.getTypeBudget(0).fonct).toBe(20000);
    // La colonne reste ouverte tant qu'une année est programmée.
    expect(c.isYearLocked(0)).toBe(false);
  });

  it('enregistre le budget sur la ligne globale, pas sur les années', () => {
    const c = makeComp();
    (c as any).programmationGlobale.set(true);
    c.updateTypeFonct(0, '20000');
    c.rhLines = [{ id_poste: null, id_organisme: null, finance: true,
      categorie_depense: 'fonctionnement', jours: { 0: 150 }, derived: true }] as any;
    const payload = (c as any).buildPayload();
    expect(payload.programmation_globale).toBe(true);
    expect(payload.operation_annee_globale).toMatchObject({ budget_fonctionnement: 20000 });
    expect(payload.operation_annee_globale.rh_lignes).toEqual([
      expect.objectContaining({ jours: 150 }),
    ]);
    expect(payload.operation_annee_globale.annee).toBeUndefined();
    for (const a of payload.operation_annees) {
      expect(a.budget_fonctionnement).toBeNull();
      expect(a.rh_lignes).toEqual([]);
    }
  });

  it('garde les organismes sur chaque année, sans montant (réalisé par organisme)', () => {
    const c = makeComp();
    (c as any).ventilationMode.set('by_org_type');
    (c as any).availableOrganismes = signal([{ id_organisme: 7, nom_organisme: 'RNF' }]);
    (c as any).programmationGlobale.set(true);
    c.orgBudgets['0-7'] = { fonct: 5000, invest: null, etp: null, coutSalarial: null, coutSalarialInvest: null,
      coutStage: null, coutPresta: null, autreCout: null, autreComment: '', coutPrestaInvest: null,
      autreCoutInvest: null, autreCommentInvest: '' };
    const payload = (c as any).buildPayload();
    expect(payload.operation_annee_globale.organismes[0]).toMatchObject({ id_organisme: 7, budget_fonctionnement: 5000 });
    for (const a of payload.operation_annees) {
      expect(a.organismes).toEqual([expect.objectContaining({ id_organisme: 7, budget_fonctionnement: null })]);
    }
    expect(payload.operation_annees.map((a: any) => a.periodicite)).toEqual([true, true]);
  });

  it('#790 — financeurs : montant prévu, catégorie libre, liste vidée', () => {
    const c = makeComp();
    (c as any).AUTRE_CATEGORIE_FINANCE = -1;
    (c as any).finances = [
      { libelle: ' Agence RMC ', id_categorie: 3, categorie_libre: '', montant: '600' },
      { libelle: 'Commune', id_categorie: (c as any).AUTRE_CATEGORIE_FINANCE,
        categorie_libre: 'Mécénat local', montant: null },
    ];
    expect((c as any).buildPayload().finances).toEqual([
      { libelle: 'Agence RMC', id_categorie: 3, categorie_libre: '', montant: '600.00' },
      { libelle: 'Commune', id_categorie: null, categorie_libre: 'Mécénat local', montant: null },
    ]);
    expect(c.totalMontantsFinanceurs()).toBe(600);
    // Retirer le dernier financeur doit vider la liste côté serveur.
    (c as any).finances = [];
    expect((c as any).buildPayload().finances).toEqual([]);
  });

  it('#790 — un nom connu du plan reprend la catégorie du financeur', () => {
    const c = makeComp();
    (c as any).AUTRE_CATEGORIE_FINANCE = -1;
    (c as any).financeursPlan = signal([{ id_financeur: 1, id_pg: 1, nom: 'Région', id_categorie: null,
      categorie_libre: 'Fonds spécial', categorie_affichage: 'Fonds spécial' }]);
    const f: any = { libelle: 'région', id_categorie: null };
    c.onFinanceurNom(f);
    expect(f.id_categorie).toBe((c as any).AUTRE_CATEGORIE_FINANCE);
    expect(f.categorie_libre).toBe('Fonds spécial');
  });

  it('action annuelle : aucune ligne globale', () => {
    const c = makeComp();
    c.updateTypeFonct(0, '1000');
    const payload = (c as any).buildPayload();
    expect(payload.programmation_globale).toBe(false);
    expect(payload.operation_annee_globale).toBeNull();
    expect(payload.operation_annees[0].budget_fonctionnement).toBe(1000);
  });
});

describe('OperationFormComponent — emprise identique à celle des sites (#733)', () => {
  const DESSIN = { type: 'Polygon', coordinates: [[[6, 45], [6.1, 45], [6.1, 45.1], [6, 45]]] };
  const SITE = { type: 'Polygon', coordinates: [[[7, 46], [7.1, 46], [7.1, 46.1], [7, 46]]] };

  function makeComp(serverGeom: any = null, empriseSuitSites = false): OperationFormComponent {
    const comp = createComponentInstance();
    (comp as any).planSites = signal([{ id_site: 1, nom_site: 'Site A', slug: 'site-a', organismes: [] }]);
    (comp as any).adminService = { getSiteGeoJSON: () => of({ geometry: SITE }) };
    (comp as any).existingOperation = signal({ geom_geojson: serverGeom, emprise_suit_sites: empriseSuitSites });
    (comp as any).pendingEmprise = signal(undefined);
    (comp as any).empriseGeom = computed(() => {
      const pending = (comp as any).pendingEmprise();
      if (pending !== undefined) return pending;
      return (comp as any).existingOperation()?.geom_geojson ?? null;
    });
    (comp as any).useSiteEmprise = signal(empriseSuitSites);
    (comp as any).isComputingSiteEmprise = signal(false);
    return comp;
  }

  it('cocher reprend les sites, décocher rétablit l\'emprise dessinée avant', () => {
    const c = makeComp(DESSIN);
    c.toggleUseSiteEmprise(true);
    expect((c as any).empriseGeom()).toEqual({ type: 'MultiPolygon', coordinates: [SITE.coordinates] });
    c.toggleUseSiteEmprise(false);
    expect((c as any).empriseGeom()).toEqual(DESSIN);
  });

  it('décocher sans emprise antérieure retire les contours des sites', () => {
    const c = makeComp(null);
    c.toggleUseSiteEmprise(true);
    c.toggleUseSiteEmprise(false);
    expect((c as any).empriseGeom()).toBeNull();
  });

  it('action enregistrée « emprise = sites » : décocher vide la carte', () => {
    const c = makeComp({ type: 'MultiPolygon', coordinates: [SITE.coordinates] }, true);
    c.toggleUseSiteEmprise(false);
    expect((c as any).empriseGeom()).toBeNull();
    expect((c as any).pendingEmprise()).toBeNull();
  });
});

// -----------------------------------------------------------------------------
// #773 — aide de la case « Déclinaison par type de coût » : elle ne concerne
// que le budget, jamais le temps de travail.
// -----------------------------------------------------------------------------
describe('OperationFormComponent — #773 aide « Déclinaison par type de coût »', () => {
  const html = readFileSync(join(__dirname, 'operation-form.component.html'), 'utf8');
  const fr = JSON.parse(readFileSync(join(__dirname, '../../../../../assets/i18n/fr.json'), 'utf8'));

  it('affiche une info-bulle à côté de la case', () => {
    expect(html).toMatch(
      /data-testid="declinaison-type-cout-help"[\s\S]*?\[matTooltip\]="'enjeux\.operations\.budgetOptions\.declinaisonTypeCoutTooltip' \| translate"/);
  });

  it('explique que la case ne touche pas au temps de travail', () => {
    const texte: string = fr.enjeux.operations.budgetOptions.declinaisonTypeCoutTooltip;
    expect(texte).toContain('Déclinaison par type de poste');
    expect(texte).toMatch(/ne change pas la saisie du temps de travail/);
  });
});

describe('OperationFormComponent — intitulé repris du type d\'action (#784)', () => {
  function makeComp(): OperationFormComponent {
    const comp = createComponentInstance();
    (comp as any).fb = new FormBuilder();
    (comp as any).initForm();
    (comp as any).translate = { instant: (k: string) => k };
    (comp as any).selectedTypeAction = signal<any>(null);
    (comp as any).isCSAction = computed(() => false);
    (comp as any).estSuiviExistant = signal(false);
    (comp as any).suiviProtocoles = signal<any[]>([]);
    (comp as any).categorieActionReserveCtrl = new FormControl(null);
    (comp as any).currentIndicateurId = () => null;
    comp.taxonItems = [];
    comp.habitatItems = [];
    (comp as any).finances = [];
    (comp as any).pendingEmprise = signal(undefined);
    (comp as any).existingOperation = signal(null);
    comp.operationAnnees = [];
    return comp;
  }

  it('sans intitulé saisi : le libellé du type, sans son code', () => {
    const c = makeComp();
    (c as any).selectedTypeAction.set({ id_nomenclature: 1, cd_nomenclature: 'SP.1.5', label: 'Veille juridique' });
    expect((c as any).buildPayload().libelle).toBe('Veille juridique');
  });

  it('un intitulé saisi est conservé', () => {
    const c = makeComp();
    (c as any).selectedTypeAction.set({ id_nomenclature: 1, cd_nomenclature: 'SP.1.5', label: 'Veille juridique' });
    (c as any).form.patchValue({ libelle: 'Veille réglementaire du site' });
    expect((c as any).buildPayload().libelle).toBe('Veille réglementaire du site');
  });
});

// ===========================================================================
// #858 — Chargement de l'action en échec : rien d'enregistrable
// ===========================================================================

describe('OperationFormComponent — chargement en échec (#858)', () => {
  function makeInstance(opts: { edition: boolean; existante: any; reponse?: any }) {
    const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
    const enjeuService = {
      getOperation: jest.fn(() => opts.reponse ?? throwError(() => ({ status: 500 }))),
      updateOperation: jest.fn(() => of({})),
      createOperation: jest.fn(() => of({ id_operation: 1 })),
    };
    (comp as any).enjeuService = enjeuService;
    (comp as any).translate = { instant: (k: string) => k };
    (comp as any).snackBar = { open: jest.fn() };
    (comp as any).isEditMode = signal(opts.edition);
    (comp as any).operationId = signal(opts.edition ? 42 : null);
    (comp as any).existingOperation = signal(opts.existante);
    (comp as any).isLoading = signal(false);
    (comp as any).isLoadingData = signal(true);
    (comp as any).chargementEchoue = signal(false);
    (comp as any).errorMessage = signal<string | null>(null);
    (comp as any).flushResponseGrids = jest.fn(() => of(undefined));
    (comp as any).scrollToError = jest.fn();
    (comp as any).populateForm = jest.fn();
    (comp as any).isReadOnly = signal(false);
    return { comp, enjeuService };
  }

  it("une lecture en échec n'affiche pas le formulaire et le signale", () => {
    const { comp } = makeInstance({ edition: true, existante: null });

    (comp as any).chargerAction(42);

    expect((comp as any).chargementEchoue()).toBe(true);
    expect((comp as any).isLoadingData()).toBe(false);
  });

  it("« Enregistrer » sans action chargée n'envoie rien", () => {
    const { comp, enjeuService } = makeInstance({ edition: true, existante: null });

    (comp as any).submitToApi({ libelle: 'x' }, { stayOnForm: true, statut: 'draft' });

    expect(enjeuService.updateOperation).not.toHaveBeenCalled();
    expect((comp as any).isLoading()).toBe(false);
  });

  it('« Réessayer » relance la lecture et rouvre le formulaire', () => {
    const { comp, enjeuService } = makeInstance({ edition: true, existante: null });
    (comp as any).chargerAction(42);
    enjeuService.getOperation.mockReturnValue(of({ id_operation: 42 }));

    (comp as any).reessayerChargement();

    expect(enjeuService.getOperation).toHaveBeenCalledTimes(2);
    expect((comp as any).chargementEchoue()).toBe(false);
    expect((comp as any).existingOperation()).toEqual({ id_operation: 42 });
  });

  it('une action chargée se modifie normalement', () => {
    const { comp, enjeuService } = makeInstance({ edition: true, existante: { id_operation: 42 } });

    (comp as any).submitToApi({ libelle: 'x' }, { stayOnForm: true, statut: 'draft' });

    expect(enjeuService.updateOperation).toHaveBeenCalledWith(42, expect.objectContaining({ libelle: 'x' }));
  });

  it('le gabarit masque le formulaire quand le chargement a échoué', () => {
    const html = readFileSync(join(__dirname, 'operation-form.component.html'), 'utf8');
    expect(html).toContain('chargementEchoue()');
    expect(html).toMatch(/\(click\)="reessayerChargement\(\)"/);
  });
});

// ===========================================================================
// #855 — saisie non enregistrée
// ===========================================================================
describe('OperationFormComponent — saisie non enregistrée (#855)', () => {
  function avecSaisie(valeur: Record<string, unknown>) {
    const c = createComponentInstance() as any;
    c.saisieDeReference = new (require('../../../../shared/utils/saisie-non-enregistree').InstantaneSaisie)();
    c.isReadOnly = () => false;
    c.isLoadingData = signal(false);
    c.chargementEchoue = signal(false);
    c.buildPayload = () => ({ ...valeur });
    return c;
  }

  it('une fiche chargée et non touchée se quitte sans question', () => {
    const c = avecSaisie({ libelle: 'Fauche' });
    c.poserSaisieDeReference();
    expect(c.aDesModificationsNonEnregistrees()).toBe(false);
  });

  it('une fiche modifiée le signale, plus après son enregistrement', () => {
    let valeur: Record<string, unknown> = { libelle: 'Fauche' };
    const c = avecSaisie(valeur);
    c.buildPayload = () => ({ ...valeur });
    c.poserSaisieDeReference();
    valeur = { libelle: 'Fauche tardive' };
    expect(c.aDesModificationsNonEnregistrees()).toBe(true);
    c.poserSaisieDeReference();   // appelé après un enregistrement réussi
    expect(c.aDesModificationsNonEnregistrees()).toBe(false);
  });

  it('en consultation, ou si le chargement a échoué, rien à protéger', () => {
    let valeur: Record<string, unknown> = { libelle: 'A' };
    const c = avecSaisie(valeur);
    c.buildPayload = () => ({ ...valeur });
    c.poserSaisieDeReference();
    valeur = { libelle: 'B' };
    c.isReadOnly = () => true;
    expect(c.aDesModificationsNonEnregistrees()).toBe(false);
    c.isReadOnly = () => false;
    c.chargementEchoue.set(true);
    expect(c.aDesModificationsNonEnregistrees()).toBe(false);
  });
});

// ===========================================================================
// #867 — Aller-retour de la fiche action : populateForm(action) → buildPayload()
// ===========================================================================

describe('OperationFormComponent — populateForm puis buildPayload rend l\'action (#867)', () => {
  /** Composant prêt à recevoir une action : montage des helpers ci-dessus,
   *  plus ce que lit `populateForm`. Années 2028 et 2029, organisme 100. */
  function makeComp(): OperationFormComponent {
    const comp = createComponentInstance();
    (comp as any).fb = new FormBuilder();
    (comp as any).initForm();
    (comp as any).translate = { instant: (k: string) => k };
    (comp as any).selectedTypeAction = signal<any>(null);
    (comp as any).isCSAction = computed(() => false);
    (comp as any).estSuiviExistant = signal(false);
    (comp as any).suiviProtocoles = signal<any[]>([]);
    (comp as any).categorieActionReserveCtrl = new FormControl(null);
    (comp as any).currentIndicateurId = () => null;
    (comp as any).prelinkedIndicateurId = signal(null);
    (comp as any).financeursBilan = signal(null);
    (comp as any).libelleDisplay = signal('');
    (comp as any).AUTRE_CATEGORIE_FINANCE = -1;
    comp.taxonItems = [];
    comp.habitatItems = [];
    (comp as any).finances = [];
    (comp as any).pendingEmprise = signal(undefined);
    (comp as any).existingOperation = signal(null);
    (comp as any).postes = signal([{ id_poste: 5, nom_local: 'Garde', cout_jour: '200.00' }]);
    (comp as any).availableOrganismes = signal([{ id_organisme: 100, nom_organisme: 'Org A' }]);
    comp.years = [2028, 2029];
    comp.operationAnnees = [
      { annee: 2028, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} },
      { annee: 2029, periodicite: false, budget: null, etp: null, periodicite_mensuelle: {} },
    ];
    return comp;
  }

  const rh = (jours: string, poste: number | null = null, organisme: number | null = null) =>
    ({ id_poste: poste, id_organisme: organisme, jours, finance: true, categorie_depense: 'fonctionnement' });
  const org = (champs: Record<string, string | null>) => ({ id_organisme: 100, ...champs });
  const annee = (an: number, champs: Record<string, unknown>) => ({
    annee: an, periodicite: true, periodicite_mensuelle: { '4': true }, budget: null, etp: null,
    organismes: [], rh_lignes: [], ...champs,
  });

  /** Action relue de l'API (décimaux en chaînes, #581). */
  function action(mode: string, reglages: Record<string, unknown>, annees: any[]): any {
    return {
      id_operation: 1, libelle: 'Fauche tardive', code_operation: 'PR-01', description: 'Fauche après le 15 juillet',
      annee_min: 2028, annee_max: 2029, frequence_nombre: 1, frequence_unite: null,
      operateurs: 'Garde', partenaires: 'Éleveur', metrique_ids: [9], site_ids: [1],
      ventilation_mode: mode, programmation_globale: false, emprise_suit_sites: true,
      types_action_complementaires: [], operation_annees: annees,
      finances: [{ libelle: 'Agence de l’eau', id_categorie: 3, montant: '600.00', financeur_categorie_libre: '' }],
      ...reglages,
    };
  }

  const nombre = (v: unknown) => (v == null || v === '' ? null : Number(v));

  /** Les champs saisis de chaque année reviennent à l'identique dans la charge utile. */
  function attendreLesAnnees(payload: any, op: any, champsAnnee: string[], champsOrganisme: string[]) {
    for (const lue of op.operation_annees) {
      const envoyee = payload.operation_annees.find((a: any) => a.annee === lue.annee);
      expect(envoyee).toBeDefined();
      expect(envoyee.periodicite).toBe(true);
      for (const champ of champsAnnee) {
        expect([lue.annee, champ, nombre(envoyee[champ])]).toEqual([lue.annee, champ, nombre(lue[champ])]);
      }
      for (const o of lue.organismes) {
        const e = envoyee.organismes.find((x: any) => x.id_organisme === o.id_organisme);
        for (const champ of champsOrganisme) {
          expect([lue.annee, champ, nombre(e?.[champ])]).toEqual([lue.annee, champ, nombre(o[champ])]);
        }
      }
      const jours = (l: any[]) => l.filter(x => nombre(x.jours))
        .map(x => [x.id_poste ?? null, x.id_organisme ?? null, nombre(x.jours)]).sort();
      expect(jours(envoyee.rh_lignes)).toEqual(jours(lue.rh_lignes));
    }
  }

  function allerRetour(op: any) {
    const c = makeComp();
    (c as any).populateForm(op);
    const payload = (c as any).buildPayload();
    expect(payload).toMatchObject({
      libelle: op.libelle, code_operation: op.code_operation, description: op.description,
      annee_min: 2028, annee_max: 2029, operateurs: 'Garde', partenaires: 'Éleveur',
      metrique_ids: [9], ventilation_mode: op.ventilation_mode,
      declinaison_par_type_cout: op.declinaison_par_type_cout !== false,
      declinaison_par_poste: !!op.declinaison_par_poste,
      programmation_globale: false,
    });
    expect(payload.finances).toEqual([
      expect.objectContaining({ libelle: 'Agence de l’eau', id_categorie: 3, montant: '600.00' })]);
    return payload;
  }

  it('aucune ventilation, enveloppe annuelle : budget et temps total', () => {
    const op = action('none', { declinaison_par_type_cout: false, declinaison_par_poste: false }, [
      annee(2028, { budget: '1000.00', rh_lignes: [rh('5.00')] }),
      annee(2029, { budget: '2500.50', rh_lignes: [rh('8.00')] }),
    ]);
    attendreLesAnnees(allerRetour(op), op, ['budget'], []);
  });

  it('par type de budget : fonctionnement et investissement', () => {
    const op = action('by_type', { declinaison_par_type_cout: false, declinaison_par_poste: false }, [
      annee(2028, { budget_fonctionnement: '1200.00', budget_investissement: '300.00', rh_lignes: [rh('4.00')] }),
      annee(2029, { budget_fonctionnement: '800.00', budget_investissement: null, rh_lignes: [rh('2.00')] }),
    ]);
    attendreLesAnnees(allerRetour(op), op, ['budget_fonctionnement', 'budget_investissement'], []);
  });

  it('par organisme : enveloppe et temps de chaque organisme', () => {
    const op = action('by_org', { declinaison_par_type_cout: false, declinaison_par_poste: false }, [
      annee(2028, { organismes: [org({ budget_fonctionnement: '4000.00' })], rh_lignes: [rh('6.00', null, 100)] }),
      annee(2029, { organismes: [org({ budget_fonctionnement: '1500.00' })], rh_lignes: [rh('3.00', null, 100)] }),
    ]);
    attendreLesAnnees(allerRetour(op), op, [], ['budget_fonctionnement']);
  });

  it('par organisme et type de budget', () => {
    const op = action('by_org_type', { declinaison_par_type_cout: false, declinaison_par_poste: false }, [
      annee(2028, { organismes: [org({ budget_fonctionnement: '4000.00', budget_investissement: '1000.00' })],
                    rh_lignes: [rh('6.00', null, 100)] }),
      annee(2029, { organismes: [org({ budget_fonctionnement: '2000.00', budget_investissement: null })],
                    rh_lignes: [rh('3.00', null, 100)] }),
    ]);
    attendreLesAnnees(allerRetour(op), op, [], ['budget_fonctionnement', 'budget_investissement']);
  });

  it('par type de budget et type de poste, coûts détaillés, coût salarial saisi', () => {
    const op = action('by_type_poste', {
      declinaison_par_type_cout: true, declinaison_par_poste: true, cout_salarial_auto: false,
    }, [
      annee(2028, { cout_salarial: '2400.00', cout_stage: '500.00', cout_prestataire: '1000.00',
                    autre_cout: '150.00', cout_prestataire_invest: '3000.00', rh_lignes: [rh('12.00', 5)] }),
      annee(2029, { cout_salarial: '1200.00', cout_stage: null, cout_prestataire: null,
                    autre_cout: null, cout_prestataire_invest: null, rh_lignes: [rh('6.00', 5)] }),
    ]);
    const payload = allerRetour(op);
    expect(payload.cout_salarial_auto).toBe(false);
    attendreLesAnnees(payload, op,
      ['cout_salarial', 'cout_stage', 'cout_prestataire', 'autre_cout', 'cout_prestataire_invest'], []);
  });

  it('par organisme, type de budget et type de poste, coûts détaillés, salaire calculé', () => {
    const op = action('by_org_type_poste', {
      declinaison_par_type_cout: true, declinaison_par_poste: true, cout_salarial_auto: true,
    }, [
      annee(2028, { organismes: [org({ cout_stage: '4000.00', cout_prestataire: '700.00', autre_cout_invest: '250.00' })],
                    rh_lignes: [rh('12.00', 5)] }),
      annee(2029, { organismes: [org({ cout_stage: '2000.00', cout_prestataire: null, autre_cout_invest: null })],
                    rh_lignes: [rh('10.00', 5)] }),
    ]);
    const payload = allerRetour(op);
    expect(payload.cout_salarial_auto).toBe(true);
    attendreLesAnnees(payload, op, [], ['cout_stage', 'cout_prestataire', 'autre_cout_invest']);
  });
});

// ===========================================================================
// Enregistrement refusé : le motif nomme le champ, et reste visible en bas
// ===========================================================================

describe('OperationFormComponent — enregistrement refusé', () => {
  function soumettre(erreur: HttpErrorResponse): OperationFormComponent {
    const comp = Object.create(OperationFormComponent.prototype) as OperationFormComponent;
    (comp as any).enjeuService = { createOperation: jest.fn(() => throwError(() => erreur)) };
    const libelles: Record<string, string> = {
      'enjeux.operations.detailsSuiviTitle': "Détails de l'inventaire ou du suivi",
      'enjeux.operations.taxonTaxref': 'Taxon(s) référé(s)',
    };
    (comp as any).translate = {
      instant: (k: string, p?: { reference?: string }) => libelles[k] ?? (p?.reference ? `${k} ${p.reference}` : k),
    };
    (comp as any).isEditMode = signal(false);
    (comp as any).isLoading = signal(true);
    (comp as any).errorMessage = signal<string | null>(null);
    (comp as any).scrollToError = jest.fn();
    (comp as any).doSubmitToApi({ libelle: 'x' }, { stayOnForm: false, statut: 'valide' });
    return comp;
  }

  it("une erreur d'un champ du suivi nomme ce champ (taxons trop longs)", () => {
    const comp = soumettre(new HttpErrorResponse({ status: 400, error: {
      suivi_inventaire: { taxon_taxref: ['Assurez-vous que ce champ comporte au plus 255 caractères.'] },
      correlation_id: '9664536f-ae6a',
    } }));
    expect((comp as any).errorMessage()).toBe(
      "Détails de l'inventaire ou du suivi › Taxon(s) référé(s) : "
      + 'Assurez-vous que ce champ comporte au plus 255 caractères.');
    expect((comp as any).isLoading()).toBe(false);
  });

  it('sans motif, le message donne la référence de l\'erreur', () => {
    const comp = soumettre(new HttpErrorResponse({
      status: 500, error: '<html>Server Error</html>',
      headers: new HttpHeaders({ 'X-Correlation-ID': 'abcdef12-3456-7890' }),
    }));
    expect((comp as any).errorMessage()).toBe('enjeux.operations.enregistrementRefuseReference abcdef12');
  });

  it('le gabarit affiche le motif en haut et dans la barre du bas', () => {
    const html = readFileSync(join(__dirname, 'operation-form.component.html'), 'utf8');
    expect(html).toContain('data-testid="operation-erreur-haut"');
    expect(html).toContain('data-testid="operation-erreur-bas"');
  });
});
