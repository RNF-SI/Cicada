import { ElementRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { of, Subject, throwError } from 'rxjs';
import { PlanBilanComponent } from './plan-bilan.component';
import { AdminService } from '../../../core/services/admin.service';
import {
  RealisationService, BilanResponse, BilanIndicateursResponse, BilanSeriesResponse,
} from '../../../core/services/realisation.service';
import * as chartImageExport from '../../../shared/utils/chart-image-export';

// La rasterisation (`<canvas>`) et le téléchargement n'existent pas en jsdom :
// seule la composition de la planche est vérifiée ici.
jest.mock('../../../shared/utils/chart-image-export', () => ({
  ...jest.requireActual('../../../shared/utils/chart-image-export'),
  svgToJpeg: jest.fn(() => Promise.resolve(new Blob())),
  downloadBlob: jest.fn(),
}));

/**
 * #639 — L'export des résultats du bilan doit sérialiser les agrégations
 * chargées avec les filtres en cours (portée, année, enjeu), et le filtre
 * « Enjeux/FCR » doit aussi scoper l'onglet Indicateurs.
 */
describe('PlanBilanComponent — export des résultats (#639)', () => {
  let component: PlanBilanComponent;
  let realisationService: {
    bilan: jest.Mock;
    bilanIndicateurs: jest.Mock;
    bilanSeries: jest.Mock;
  };

  // `termine` (niveau de nomenclature) et `planifiee_realisee` (croisé prévu ×
  // réalisé) décrivent les mêmes actions : les graphiques et l'export lisent le
  // second, les deux doivent donc rester cohérents dans le jeu d'essai.
  const counts = (termine: number, total: number) => ({
    non_demarre: 0, en_cours: 0, partiel: 0, termine,
    abandonne: 0, reporte: 0, inconnu: 0, total,
    planifiee_realisee: termine, planifiee_partielle: 0,
    planifiee_non_realisee: total - termine,
    non_planifiee_realisee: 0, non_planifiee_partielle: 0,
  });

  const bilan = {
    plan_id: 1, plan_nom: 'Plan test', annee_min: 2026, annee_max: 2027,
    taux_realisation: counts(3, 5),
    by_categorie_action: [{ ...counts(1, 2), code: 'CS', label: 'Connaissance et suivi' }],
    by_enjeu: [{ ...counts(2, 3), enjeu_id: 7, libelle: 'Prairies humides', categorie: 'ENJEU', code: 'Enjeu 1' }],
    enjeux: [
      { enjeu_id: 7, libelle: 'Prairies humides', categorie: 'ENJEU', code: 'Enjeu 1' },
      { enjeu_id: 8, libelle: 'Gouvernance', categorie: 'FCR', code: 'FCR 1' },
    ],
    organismes: [{ id_organisme: 3, nom: 'RNF' }],
    budget: {
      fonctionnement: { previsionnel: 1000, realise: 800 },
      investissement: { previsionnel: 500, realise: 0 },
      total: { previsionnel: 1500, realise: 800 },
    },
    rh: {
      previsionnel: 20, realise: 12,
      previsionnel_finance: 15, previsionnel_non_finance: 5,
      realise_finance: 10, realise_non_finance: 2,
    },
  } as BilanResponse;

  const indicateurs = {
    plan_id: 1, plan_nom: 'Plan test', periode_min: null, periode_max: null,
    total_indicateurs: 4, indicateurs_evalues: 3, taux_evaluation_pct: 75,
    score_distribution: [{ score: 4, label: 'Bon', count: 3 }],
    by_enjeu: [{ enjeu_id: 7, libelle: 'Prairies humides', categorie: 'ENJEU', code: 'Enjeu 1', moyenne: 4, count: 3 }],
  } as BilanIndicateursResponse;

  const series = {
    plan_id: 1, plan_nom: 'Plan test', years: [2026, 2027],
    indicateurs_evolution: { mean: [3, 4], min: [2, 3], max: [4, 5], std: [0.5, 0.5] },
    rh_par_annee: { previsionnel: [10, 10], realise: [6, 6] },
    actions_par_annee: {
      niveaux: {
        termine: [1, 2], partiel: [0, 0], en_cours: [0, 0],
        reporte: [0, 0], non_demarre: [0, 0], abandonne: [0, 0],
      },
      statuts: {
        planifiee_realisee: [1, 2], planifiee_partielle: [0, 0],
        planifiee_non_realisee: [0, 0],
        non_planifiee_realisee: [0, 0], non_planifiee_partielle: [0, 0],
      },
    },
  } as unknown as BilanSeriesResponse;

  let hostElement: HTMLElement;
  let snackBar: { open: jest.Mock };

  beforeEach(() => {
    jest.clearAllMocks();
    realisationService = {
      bilan: jest.fn().mockReturnValue(of(bilan)),
      bilanIndicateurs: jest.fn().mockReturnValue(of(indicateurs)),
      bilanSeries: jest.fn().mockReturnValue(of(series)),
    };
    hostElement = document.createElement('div');
    hostElement.innerHTML = '<section class="content-section"></section>';
    snackBar = { open: jest.fn() };
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { paramMap: of({ get: () => null }) } },
        { provide: AdminService, useValue: { getPlanBySlug: () => of(null) } },
        { provide: RealisationService, useValue: realisationService },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
        { provide: ElementRef, useValue: new ElementRef(hostElement) },
        { provide: MatSnackBar, useValue: snackBar },
      ],
    });
    component = TestBed.runInInjectionContext(() => new PlanBilanComponent());
    component.planId.set(1);
    component.planNom.set('Plan test');
    component.bilan.set(bilan);
    component.bilanIndicateurs.set(indicateurs);
    component.bilanSeries.set(series);
  });

  const rows = () => (component as any).buildExportRows() as any[][];
  const cell = (label: string) => rows().find(r => r[0] === label);

  it('rappelle la portée et le filtre enjeu en tête de fichier', () => {
    expect(cell('plans.suivis.bilan.export.portee')?.[1]).toBe('plans.suivis.bilan.scope.global');
    expect(cell('plans.suivis.bilan.filterEnjeu')?.[1]).toBe('plans.suivis.bilan.allEnjeux');
  });

  it('exporte l’année sélectionnée en portée annuelle', () => {
    component.selectedYear.set(2027);
    component.setScope('annuel');
    expect(cell('plans.suivis.bilan.export.annee')?.[1]).toBe(2027);
  });

  it('nomme les enjeux filtrés plutôt que « tous les enjeux »', () => {
    component.onEnjeuFilterChange([7, 8]);
    expect(cell('plans.suivis.bilan.filterEnjeu')?.[1])
      .toBe('Enjeu 1 — Prairies humides, FCR 1 — Gouvernance');
  });

  it('exporte les résultats des indicateurs et des actions dans le même fichier', () => {
    const flat = rows().map(r => r[0]);
    expect(flat).toContain('plans.suivis.bilan.tabs.indicateurs');
    expect(flat).toContain('plans.suivis.bilan.tabs.actions');
    expect(cell('plans.suivis.bilan.export.totalIndicateurs')?.[1]).toBe(4);
    expect(cell('plans.suivis.bilan.summary.fonctionnement')).toEqual([
      'plans.suivis.bilan.summary.fonctionnement', 1000, 800,
    ]);
  });

  it('omet les sections « par année » en portée annuelle, comme à l’écran', () => {
    expect(rows().map(r => r[0])).toContain('plans.suivis.bilan.actionsChart.evolutionTitle');
    component.setScope('annuel');
    expect(rows().map(r => r[0])).not.toContain('plans.suivis.bilan.actionsChart.evolutionTitle');
  });

  it('applique le filtre enjeu à l’onglet Indicateurs (#639)', () => {
    component.onEnjeuFilterChange([7]);
    expect(realisationService.bilanIndicateurs).toHaveBeenCalledWith(1, { enjeu_ids: [7] });
  });

  it('recharge les indicateurs sans filtre à la réinitialisation', () => {
    component.onEnjeuFilterChange([7]);
    realisationService.bilanIndicateurs.mockClear();
    component.filters.reset();
    expect(realisationService.bilanIndicateurs).toHaveBeenCalledWith(1, {});
  });

  describe('filtres et libellés (#753)', () => {
    it('filtre sur plusieurs enjeux / FCR', () => {
      component.onEnjeuFilterChange([7, 8]);
      expect(realisationService.bilan).toHaveBeenLastCalledWith(1, { enjeu_ids: [7, 8] });
      expect(realisationService.bilanIndicateurs).toHaveBeenLastCalledWith(1, { enjeu_ids: [7, 8] });
    });

    it('propose tous les enjeux du plan, numérotés, même une fois filtré', () => {
      component.onEnjeuFilterChange([7]);
      expect(component.enjeuFilterOptions().map(o => o.label)).toEqual([
        'Enjeu 1 — Prairies humides', 'FCR 1 — Gouvernance',
      ]);
    });

    it('branche le filtre organismes', () => {
      expect(component.organismeFilterOptions()).toEqual([{ value: 3, label: 'RNF' }]);
      component.onOrganismeFilterChange([3]);
      expect(realisationService.bilan).toHaveBeenLastCalledWith(1, { organisme_ids: [3] });
    });

    it('branche le filtre par type d’indicateur (état / pression)', () => {
      expect(component.typeIndicateurOptions().map(o => o.value)).toEqual(['ETAT', 'PRESSION']);
      component.onTypeIndicateurFilterChange(['PRESSION']);
      expect(realisationService.bilanIndicateurs).toHaveBeenLastCalledWith(1, { types: ['PRESSION'] });
    });

    it('nomme les enjeux « Enjeu n » dans les graphiques, le nom complet en infobulle', () => {
      expect(component.niveauByEnjeuBars()[0]).toEqual(
        expect.objectContaining({ label: 'Enjeu 1', title: 'Prairies humides' }));
      expect(component.radarAxes()[0]).toEqual(
        expect.objectContaining({ label: 'Enjeu 1', title: 'Prairies humides' }));
    });

    it('titre « Évaluation » la répartition des scores, « Taux de réalisation » le fait / pas fait', () => {
      const titres = rows().map(r => r[0]);
      const evaluation = titres.indexOf('plans.suivis.bilan.indic.evalTitle');
      expect(evaluation).toBeGreaterThan(-1);
      expect(rows()[evaluation + 1][0]).toBe('plans.suivis.bilan.indic.score');
    });
  });

  it('rappelle la période couverte en portée mi-parcours', () => {
    component.setScope('mi_parcours');
    // Plan 2026-2027 → première moitié = 2026 seulement.
    expect(cell('plans.suivis.bilan.export.periode')?.[1]).toBe('2026 – 2026');
  });

  // ===========================================================================
  // Retour recette : les chiffres s'exportaient, pas les graphiques
  // ===========================================================================

  describe('export JPG des graphiques', () => {
    const renderChart = () => {
      hostElement.querySelector('.content-section')!.innerHTML = `
        <article class="chart-card">
          <header class="chart-card__head"><h3 class="chart-card__title">Taux de réalisation</h3></header>
          <div class="chart-card__body"><svg viewBox="0 0 400 200"></svg></div>
        </article>`;
    };

    const exportedSvg = () =>
      (chartImageExport.svgToJpeg as jest.Mock).mock.calls[0][0] as SVGSVGElement;

    const exportedTexts = () =>
      Array.from(exportedSvg().querySelectorAll('text')).map(t => t.textContent);

    it('télécharge une planche JPG nommée d’après l’onglet et la portée', async () => {
      renderChart();
      component.planSlug.set('plan-test');
      await component.exportCharts();

      expect(chartImageExport.downloadBlob).toHaveBeenCalledWith(
        expect.stringMatching(/^bilan_graphiques_indicateurs_global_plan-test_\d{4}-\d{2}-\d{2}\.jpg$/),
        expect.any(Blob),
      );
    });

    it('rappelle les filtres en cours sur l’image', async () => {
      renderChart();
      component.selectedYear.set(2027);
      component.setScope('annuel');
      component.onEnjeuFilterChange([7]);
      await component.exportCharts();

      expect(exportedTexts()).toEqual(expect.arrayContaining([
        'plans.suivis.bilan.export.portee : plans.suivis.bilan.scope.annuel',
        'plans.suivis.bilan.export.annee : 2027',
        // #753 — l'enjeu est désigné par son code d'affichage et son nom, plus par son identifiant.
        'plans.suivis.bilan.filterEnjeu : Enjeu 1 — Prairies humides',
        'plans.suivis.bilan.export.onglet : plans.suivis.bilan.tabs.indicateurs',
      ]));
      expect(exportedTexts()).toContain('Taux de réalisation');
    });

    it('prévient au lieu de télécharger un fichier vide quand rien n’est affiché', async () => {
      await component.exportCharts();

      expect(chartImageExport.downloadBlob).not.toHaveBeenCalled();
      expect(snackBar.open).toHaveBeenCalledWith(
        'plans.suivis.bilan.export.noCharts', expect.anything(), expect.anything(),
      );
    });
  });

  it('#861 — un rechargement en échec n\'affiche pas les anciens totaux sous les nouveaux filtres', () => {
    realisationService.bilan.mockReturnValue(throwError(() => ({ status: 500 })));
    realisationService.bilanIndicateurs.mockReturnValue(throwError(() => ({ status: 500 })));
    component.onEnjeuFilterChange([7]);
    expect(component.bilan()).toBeNull();
    expect(component.bilanIndicateurs()).toBeNull();
    expect(component.errorMessage()).toBe('plans.suivis.bilan.errors.loadFailed');
  });

  it('#861 — réponses dans le désordre : les totaux affichés sont ceux du dernier filtre', () => {
    const lente = new Subject<any>();
    const rapide = new Subject<any>();
    realisationService.bilan.mockReturnValueOnce(lente.asObservable()).mockReturnValueOnce(rapide.asObservable());
    component.onEnjeuFilterChange([7]);
    component.onEnjeuFilterChange([8]);
    rapide.next({ ...bilan, marque: 'filtre 8' });
    lente.next({ ...bilan, marque: 'filtre 7 (en retard)' });
    expect((component.bilan() as any).marque).toBe('filtre 8');
  });
});

/**
 * Portée Global / Mi-parcours / Annuel : les trois agrégations doivent suivre
 * la même fenêtre d'années. Auparavant seule la requête « actions » recevait
 * l'année : sur l'onglet Indicateurs (celui par défaut), changer de portée ou
 * d'année ne changeait rien, et « Mi-parcours » n'envoyait aucun filtre.
 */
describe('PlanBilanComponent — portée du bilan', () => {
  let component: PlanBilanComponent;
  let realisationService: {
    bilan: jest.Mock;
    bilanIndicateurs: jest.Mock;
    bilanSeries: jest.Mock;
  };

  const bilan = (min: number, max: number) => ({
    plan_id: 1, plan_nom: 'Plan test', annee_min: min, annee_max: max,
    taux_realisation: {
      non_demarre: 0, en_cours: 0, partiel: 0, termine: 0,
      abandonne: 0, reporte: 0, inconnu: 0, total: 0,
      planifiee_realisee: 0, planifiee_partielle: 0, planifiee_non_realisee: 0,
      non_planifiee_realisee: 0, non_planifiee_partielle: 0,
    },
    by_categorie_action: [], by_enjeu: [], enjeux: [], organismes: [],
    budget: {
      fonctionnement: { previsionnel: 0, realise: 0 },
      investissement: { previsionnel: 0, realise: 0 },
      total: { previsionnel: 0, realise: 0 },
    },
    rh: {
      previsionnel: 0, realise: 0,
      previsionnel_finance: 0, previsionnel_non_finance: 0,
      realise_finance: 0, realise_non_finance: 0,
    },
  } as BilanResponse);

  const build = (min = 2020, max = 2029) => {
    realisationService = {
      bilan: jest.fn().mockReturnValue(of(bilan(min, max))),
      bilanIndicateurs: jest.fn().mockReturnValue(of({} as BilanIndicateursResponse)),
      bilanSeries: jest.fn().mockReturnValue(of({} as BilanSeriesResponse)),
    };
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { paramMap: of({ get: () => null }) } },
        { provide: AdminService, useValue: { getPlanBySlug: () => of(null) } },
        { provide: RealisationService, useValue: realisationService },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
        { provide: ElementRef, useValue: new ElementRef(document.createElement('div')) },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new PlanBilanComponent());
    component.planId.set(1);
    // Passe par le chargement réel : c'est lui qui recadre l'année sélectionnée.
    (component as any).loadBilan(1);
    jest.clearAllMocks();
    return component;
  };

  it('n’envoie aucune borne d’année en portée globale', () => {
    build();
    component.setScope('annuel');
    realisationService.bilan.mockClear();
    component.setScope('global');

    expect(realisationService.bilan).toHaveBeenCalledWith(1, {});
    expect(realisationService.bilanIndicateurs).toHaveBeenCalledWith(1, {});
    expect(realisationService.bilanSeries).toHaveBeenCalledWith(1, {});
  });

  it('scope les trois agrégations à la première moitié du plan en mi-parcours', () => {
    build(2020, 2029);
    component.setScope('mi_parcours');

    const periode = { annee_min: 2020, annee_max: 2024 };
    expect(realisationService.bilan).toHaveBeenCalledWith(1, periode);
    expect(realisationService.bilanIndicateurs).toHaveBeenCalledWith(1, periode);
    expect(realisationService.bilanSeries).toHaveBeenCalledWith(1, periode);
  });

  it('arrondit la moitié au supérieur pour une durée impaire', () => {
    build(2020, 2030);
    expect(component.miParcoursRange()).toEqual({ min: 2020, max: 2025 });
  });

  it('scope aussi l’onglet Indicateurs à l’année en portée annuelle', () => {
    build(2020, 2029);
    component.setScope('annuel');
    component.selectYear(2023);

    expect(realisationService.bilan).toHaveBeenLastCalledWith(1, { annee: 2023 });
    expect(realisationService.bilanIndicateurs).toHaveBeenLastCalledWith(1, { annee: 2023 });
  });

  it('ne recharge pas les séries par année en portée annuelle (elles sont masquées)', () => {
    build();
    component.setScope('annuel');
    expect(realisationService.bilanSeries).not.toHaveBeenCalled();
  });

  it('ramène l’année sélectionnée dans la durée du plan', () => {
    // Plan terminé : l'année en cours est hors plan — sans recadrage, la vue
    // annuelle s'ouvrait sur une année vide.
    build(2015, 2024);
    expect(component.selectedYear()).toBe(2024);
  });

  it('conserve les filtres métier en changeant de portée', () => {
    build(2020, 2029);
    component.onEnjeuFilterChange([7]);
    component.setScope('mi_parcours');

    expect(realisationService.bilan).toHaveBeenLastCalledWith(
      1, { annee_min: 2020, annee_max: 2024, enjeu_ids: [7] },
    );
  });

});

describe('PlanBilanComponent — #735 budget sans type de budget', () => {
  it('ne montre fonctionnement / investissement que si une action ventile par type de budget', () => {
    const { readFileSync } = require('fs');
    const { join } = require('path');
    const html: string = readFileSync(join(__dirname, 'plan-bilan.component.html'), 'utf8');
    expect(html).toMatch(/@if \(b\.budget\.par_type !== false\) \{\s*<tr>\s*<td>\{\{ 'plans\.suivis\.bilan\.summary\.fonctionnement'/);
  });

});
