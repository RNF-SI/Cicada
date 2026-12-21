import { chargerPlansDuSuivi } from './suivi-en-vigueur';
import { SuiviPoursuiviBannerComponent } from './suivi-poursuivi-banner/suivi-poursuivi-banner.component';
import { SuiviPoursuiviDans } from '../../../core/models/admin.model';
import { Component, OnInit, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterModule } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { HeaderComponent } from '../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../shared/plan-sidebar/plan-sidebar.component';
import { SearchBarComponent } from '../../../shared/components/search-bar/search-bar.component';
import {
  FilterBarComponent,
  FilterDropdownComponent,
  FilterOptionListComponent,
  FilterPanelDirective,
  FilterOption,
} from '../../../shared/components/filters';
import { createFilterSet } from '../../../shared/utils/filter-set';
import { AdminService } from '../../../core/services/admin.service';
import { EnjeuService } from '../../../core/services/enjeu.service';
import {
  Enjeu, ObjectifLongTerme, NiveauExigence, Indicateur, Metrique, Mesure
} from '../../../core/models/enjeu.model';
import { computeCombinedScore, computeMetriqueScore } from './metrique-seuils.util';
import { exportFilename } from '../../../shared/utils/csv-export';
import { downloadBlob } from '../../../shared/utils/chart-image-export';
import { GridCell, GridExportPayload, GridRow } from '../../../shared/utils/grid-export';
import { planEndYear } from '../../../shared/utils/plan-periode';
import { PlanGenerateMenuComponent } from '../exports/plan-generate-menu/plan-generate-menu.component';
import { anneeDe } from '../../../shared/utils/dates.utils';

type ScoreLevel = 'very-bad' | 'bad' | 'neutral' | 'good' | 'very-good' | 'no-data';


/**
 * #389 — Un groupe du tableau de bord. Pour les indicateurs d'État, le groupe
 * est un Objectif Long Terme (OLT → NE → indicateur). Pour les indicateurs de
 * Pression, c'est un Objectif Opérationnel (OO → RA → indicateur). Le `kind`
 * détermine l'en-tête affiché (« OLT N » vs « OO N ») et le libellé de la
 * première colonne (Niveau d'exigence vs Résultat attendu).
 */
interface DashboardGroup {
  kind: 'olt' | 'oo';
  id: number;
  index: number;
  label: string;
  enjeuId: number;
  enjeuLibelle: string;
  /** #356 — slug de l'enjeu, pour le deep-link de l'œil vers la page détail. */
  enjeuSlug: string;
  rows: IndicatorRow[];
}

interface IndicatorRow {
  /** Sous-entité de regroupement : NE (état) ou RA (pression). */
  subId: number;
  subLabel: string;
  indicateur: Indicateur;
  expanded: boolean;
  metriques: Metrique[];
}

@Component({
  selector: 'app-plan-tableau-de-bord',
  standalone: true,
  imports: [
    SuiviPoursuiviBannerComponent,
    PlanGenerateMenuComponent,
    CommonModule, RouterModule, MatButtonModule, MatMenuModule,
    MatProgressSpinnerModule, MatTooltipModule, TranslateModule,
    HeaderComponent, PlanSidebarComponent, SearchBarComponent,
    FilterBarComponent, FilterDropdownComponent, FilterOptionListComponent,
    FilterPanelDirective
  ],
  templateUrl: './plan-tableau-de-bord.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './plan-tableau-de-bord.component.scss'
})
export class PlanTableauDeBordComponent implements OnInit {
  /** #803 — version du même rang qui porte désormais le suivi (renvoi). */
  suiteSuivi = signal<SuiviPoursuiviDans | null>(null);
  /** Brouillon d'une nouvelle version : la version en vigueur qui porte le suivi jusqu'à la validation. */
  suiviEnVigueur = signal<SuiviPoursuiviDans | null>(null);

  private readonly route = inject(ActivatedRoute);
  private readonly adminService = inject(AdminService);
  private readonly enjeuService = inject(EnjeuService);
  private readonly translate = inject(TranslateService);
  private readonly snackBar = inject(MatSnackBar);

  planId = signal<number | null>(null);
  /** #638 — le classeur est rendu par le serveur : l'export n'est pas instantané. */
  isExporting = signal(false);
  planSlug = signal<string | null>(null);
  planNom = signal<string>('');
  planStatut = signal<string | null>(null);
  isLoading = signal(true);
  errorMessage = signal<string | null>(null);

  // #375 — la saisie du tableau de bord (états/scores) n'est possible qu'une fois le plan validé.
  private readonly VALIDATED_STATUSES = ['valide', 'modifie', 'mi_parcours', 'archive'];
  planNotValidated = computed(() => {
    const s = this.planStatut();
    return !!s && !this.VALIDATED_STATUSES.includes(s);
  });
  /** #740 — utilisateur lié au plan : consultation seule du suivi. */
  lectureSeule = signal(false);
  /** Exports réservés aux référents et gestionnaires (#740). */
  peutExporter = signal(false);

  // Data
  dashboardGroups = signal<DashboardGroup[]>([]);

  /**
   * #389/#356 — Groupes affichés selon l'onglet et les filtres :
   * - État    : groupes OLT (OLT → NE) + indicateurs d'État,
   * - Pression : groupes OO (OO → RA) + indicateurs de Pression,
   * - Ensemble : les deux, regroupés par enjeu (en-tête enjeu dans le template).
   * Filtres : nom d'objectif (OLT/OO), recherche libre (objectif/sous-entité/
   * indicateur) et enjeu (mode ensemble uniquement).
   */
  filteredGroups = computed<DashboardGroup[]>(() => {
    const tab = this.activeTab();
    const objectifs = this.filters.objectifs();
    const name = this.normalize(this.filters.name());
    const enjeuIds = this.filters.enjeuIds();

    return this.dashboardGroups()
      .filter(g => tab === 'ensemble' ? true : (tab === 'etat' ? g.kind === 'olt' : g.kind === 'oo'))
      .filter(g => !(tab === 'ensemble' && enjeuIds.length) || enjeuIds.includes(g.enjeuId))
      .filter(g => !objectifs.length || objectifs.includes(g.label))
      .map(g => {
        // #422 — ne pas filtrer par type d'indicateur : le chemin du groupe
        // (OLT = état, OO = pression/réponse) suffit à le qualifier. Le filtre
        // par libellé de type masquait les indicateurs de réponse (saisis dans
        // les fiches action) et les indicateurs sans type renseigné.
        let rows = g.rows;
        if (name) {
          const groupMatch = this.normalize(g.label).includes(name);
          if (!groupMatch) {
            rows = rows.filter(r =>
              this.normalize(r.subLabel).includes(name)
              || this.normalize(r.indicateur.nom_indicateur).includes(name));
          }
        }
        return { ...g, rows };
      })
      .filter(g => g.rows.length > 0);
  });

  /** Liste des noms d'objectif (OLT/OO) pour le filtre, selon l'onglet. */
  objectifNames = computed<string[]>(() => {
    const tab = this.activeTab();
    const names = new Set<string>();
    for (const g of this.dashboardGroups()) {
      if (tab === 'etat' && g.kind !== 'olt') continue;
      if (tab === 'pression' && g.kind !== 'oo') continue;
      names.add(g.label);
    }
    return [...names].sort((a, b) => a.localeCompare(b));
  });

  /** Enjeux présents (pour le filtre du mode ensemble). */
  enjeuOptions = computed<{ id: number; libelle: string }[]>(() => {
    const map = new Map<number, string>();
    for (const g of this.dashboardGroups()) {
      if (!map.has(g.enjeuId)) map.set(g.enjeuId, g.enjeuLibelle);
    }
    return [...map.entries()]
      .map(([id, libelle]) => ({ id, libelle }))
      .sort((a, b) => a.libelle.localeCompare(b.libelle));
  });

  /** #592 — options du filtre « nom d'objectif », au format attendu par le kit UI. */
  objectifFilterOptions = computed<FilterOption<string>[]>(() =>
    this.objectifNames().map((name) => ({ value: name, label: name })),
  );

  /** #592 — options du filtre « enjeu ». */
  enjeuFilterOptions = computed<FilterOption<number>[]>(() =>
    this.enjeuOptions().map((e) => ({ value: e.id, label: e.libelle })),
  );

  private normalize(s: string): string {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
  }
  planYearStart = signal<number>(new Date().getFullYear());
  planYearEnd = signal<number>(new Date().getFullYear() + 9);

  // Filters
  // #356 — 3e option « Ensemble » (état + pression simultanés).
  activeTab = signal<'etat' | 'pression' | 'ensemble'>('etat');
  // #356 — filtres : nom d'objectif (OLT/OO), recherche libre, enjeu (mode ensemble).
  // #426 — filtres multi-sélection (plusieurs objectifs / enjeux à la fois).
  // #592 — état porté par `createFilterSet` : `reset()` et `hasActive()` sont dérivés,
  // les anciennes méthodes toggle/isSelected/clearFilters/hasActiveFilters ont disparu
  // (la bascule est désormais assurée par `app-filter-option-list`).
  readonly filters = createFilterSet({
    objectifs: [] as string[],
    name: '',
    enjeuIds: [] as number[],
  });

  yearColumns = computed(() => {
    const start = this.planYearStart();
    const end = this.planYearEnd();
    const years: number[] = [];
    for (let y = start; y <= end; y++) {
      years.push(y);
    }
    return years;
  });

  hasData = computed(() => this.dashboardGroups().length > 0);

  private readonly scoreIconsBasePath = 'assets/images/icons/score-badges/';

  /** Mapping vers les SVG fournis depuis Figma (cercles colorés autoporteurs). */
  private readonly scoreIconMap: Record<ScoreLevel, string> = {
    'very-bad': 'score-very-bad.svg',
    'bad': 'score-bad.svg',
    'neutral': 'score-neutral.svg',
    'good': 'score-good.svg',
    'very-good': 'score-very-good.svg',
    'no-data': 'score-no-data.svg',
  };

  legendItems: { level: ScoreLevel; labelKey: string }[] = [
    { level: 'very-bad', labelKey: 'plans.suivis.tableauDeBord.tresMauvais' },
    { level: 'bad', labelKey: 'plans.suivis.tableauDeBord.mauvais' },
    { level: 'neutral', labelKey: 'plans.suivis.tableauDeBord.moyen' },
    { level: 'good', labelKey: 'plans.suivis.tableauDeBord.bon' },
    { level: 'very-good', labelKey: 'plans.suivis.tableauDeBord.tresBon' },
    { level: 'no-data', labelKey: 'plans.suivis.tableauDeBord.sansDonnee' }
  ];

  /** Retourne l'unique icône (SVG) pour un niveau de score donné. */
  getScoreIcon(level: ScoreLevel): string {
    return this.scoreIconsBasePath + this.scoreIconMap[level];
  }

  /** Libellé du score pour tooltip (revue design #317). */
  getScoreLabel(level: ScoreLevel): string {
    const item = this.legendItems.find(i => i.level === level);
    return item ? this.translate.instant(item.labelKey) : '';
  }

  ngOnInit(): void {
    const slug = this.route.snapshot.paramMap.get('slug');
    if (slug) {
      this.planSlug.set(slug);
      // Brouillon d'une nouvelle version : suivi de la version en vigueur, en lecture.
      chargerPlansDuSuivi(this.adminService, slug).subscribe({
        next: ({ page, plan, enVigueur }) => {
          this.suiteSuivi.set(plan.suivi_poursuivi_dans ?? null);  // #803
          this.suiviEnVigueur.set(enVigueur);
          this.planId.set(plan.id_pg);
          this.planNom.set(page.nom);
          this.planStatut.set(plan.statut ?? null);
          this.lectureSeule.set(plan.peut_saisir_suivis === false || !!enVigueur);  // #740
          this.peutExporter.set(plan.peut_exporter === true);
          const fin = planEndYear(plan);  // #672 — prolongation comprise
          if (plan.annee_debut && fin) {
            this.planYearStart.set(plan.annee_debut);
            this.planYearEnd.set(fin);
          }
          this.loadData(plan.id_pg);
        }
      });
    }
  }

  private loadData(planId: number): void {
    this.isLoading.set(true);

    // #518 — toujours recharger depuis le serveur : au retour d'une saisie de
    // suivi (page « Remplir le suivi d'un indicateur »), les scores viennent
    // d'être modifiés. Servir le cache afficherait des données périmées et
    // obligerait l'utilisateur à rafraîchir la page à la main.
    this.enjeuService.getPlanEnjeux(planId, true).subscribe({
      next: (response) => {
        const groups: DashboardGroup[] = [];
        const allEnjeux = [...response.enjeux, ...response.fcr];
        let oltCounter = 0;
        let ooCounter = 0;

        for (const enjeu of allEnjeux) {
          const enjeuLibelle = enjeu.intitule_court || enjeu.libelle;
          const enjeuId = enjeu.id_enjeu;
          const enjeuSlug = (enjeu as any).slug || '';

          // --- États : OLT → NE → indicateur ---
          for (const olt of enjeu.objectifs_long_terme || []) {
            oltCounter++;
            const rows: IndicatorRow[] = [];
            for (const ne of olt.niveaux_exigence || []) {
              for (const ind of ne.indicateurs || []) {
                rows.push({
                  subId: ne.id_ne,
                  subLabel: ne.libelle,
                  indicateur: ind,
                  // #462 — indicateurs repliés par défaut (métriques masquées) pour alléger le visuel à l'arrivée
                  expanded: false,
                  metriques: ind.metriques || []
                });
              }
            }
            if (rows.length > 0) {
              groups.push({ kind: 'olt', id: olt.id_olt, index: oltCounter, label: olt.libelle, enjeuId, enjeuLibelle, enjeuSlug, rows });
            }
          }

          // --- Pressions : OO → RA → indicateur (#389). Un OO peut être
          //     rattaché via plusieurs pressions ou directement à l'enjeu ;
          //     on déduplique par id_oo. ---
          const ooMap = new Map<number, any>();
          for (const fi of enjeu.facteurs_influence || []) {
            for (const pr of fi.pressions || []) {
              for (const oo of pr.objectifs_operationnels || []) {
                if (!ooMap.has(oo.id_oo)) ooMap.set(oo.id_oo, oo);
              }
            }
          }
          for (const oo of enjeu.objectifs_operationnels || []) {
            if (!ooMap.has(oo.id_oo)) ooMap.set(oo.id_oo, oo);
          }
          for (const oo of ooMap.values()) {
            ooCounter++;
            const rows: IndicatorRow[] = [];
            for (const ra of oo.resultats_attendus || []) {
              for (const ind of ra.indicateurs || []) {
                rows.push({
                  subId: ra.id_ra,
                  subLabel: ra.libelle,
                  indicateur: ind,
                  // #462 — indicateurs repliés par défaut (métriques masquées) pour alléger le visuel à l'arrivée
                  expanded: false,
                  metriques: ind.metriques || []
                });
              }
            }
            if (rows.length > 0) {
              groups.push({ kind: 'oo', id: oo.id_oo, index: ooCounter, label: oo.libelle, enjeuId, enjeuLibelle, enjeuSlug, rows });
            }
          }
        }

        this.dashboardGroups.set(groups);
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('Erreur lors du chargement des données');
        this.isLoading.set(false);
      }
    });
  }

  setTab(tab: 'etat' | 'pression' | 'ensemble'): void {
    this.activeTab.set(tab);
    // Le filtre objectif dépend de l'onglet ; le filtre enjeu n'existe qu'en
    // mode ensemble → on réinitialise pour éviter un filtrage fantôme.
    this.filters.objectifs.set([]);
    if (tab !== 'ensemble') this.filters.enjeuIds.set([]);
  }

  /** #356 — Début d'un bloc enjeu (en-tête enjeu) en mode ensemble. */
  isFirstGroupOfEnjeu(idx: number): boolean {
    if (this.activeTab() !== 'ensemble') return false;
    const groups = this.filteredGroups();
    if (idx === 0) return true;
    return groups[idx].enjeuId !== groups[idx - 1].enjeuId;
  }

  /**
   * #356 — Actions liées à un indicateur (via ses métriques), dédupliquées.
   * `code` = code compact (code réserve si forcé, sinon gestref + rang ;
   * ex. CS1, SP2), `libelle` complet pour le survol.
   */
  actionsForIndicator(row: IndicatorRow): { id: number; code: string; libelle: string; annee: number }[] {
    const seen = new Map<number, { id: number; code: string; libelle: string; annee: number }>();
    for (const m of row.metriques) {
      for (const op of ((m as any).operations || [])) {
        if (!seen.has(op.id_operation)) {
          seen.set(op.id_operation, {
            id: op.id_operation,
            code: op.code_affichage || op.code_prefix || op.libelle,
            libelle: op.libelle,
            annee: this.actionYear(op),
          });
        }
      }
    }
    return [...seen.values()];
  }

  /** Année cible pour le lien vers le suivi annuel d'une action. */
  private actionYear(op: any): number {
    const cy = new Date().getFullYear();
    const min = op.annee_min ?? cy;
    const max = op.annee_max ?? cy;
    return (cy >= min && cy <= max) ? cy : min;
  }

  toggleIndicator(group: DashboardGroup, row: IndicatorRow): void {
    // On identifie le groupe (kind + id) et la ligne (indicateur + sous-entité)
    // par leur identité plutôt que par index, car le template itère des groupes
    // filtrés dont l'index ne correspond pas à dashboardGroups.
    this.dashboardGroups.update(groups => groups.map(g => {
      if (g.kind !== group.kind || g.id !== group.id) return g;
      return {
        ...g,
        rows: g.rows.map(r =>
          (r.indicateur.id_indicateur === row.indicateur.id_indicateur && r.subId === row.subId)
            ? { ...r, expanded: !r.expanded }
            : r),
      };
    }));
  }

  /**
   * #518 — Score forcé manuellement pour un indicateur une année donnée, ou
   * null si la saisie reste automatique. Prime sur le calcul des métriques.
   */
  getOverrideForYear(indicateur: Indicateur, year: number): ScoreLevel | null {
    const score = indicateur.score_overrides?.[String(year)];
    if (score == null) return null;
    return this.levelToScoreLevel(score);
  }

  /**
   * Get score level for an indicateur in a given year.
   * #518 — Un score saisi manuellement (override au niveau indicateur) prime
   * sur le calcul automatique issu des métriques.
   * Uses mesures data from metriques when available.
   */
  getScoreForYear(row: IndicatorRow, year: number): ScoreLevel | null {
    const override = this.getOverrideForYear(row.indicateur, year);
    if (override) return override;
    // #551 — état/score de l'année = MOYENNE PONDÉRÉE des scores de TOUTES les
    // métriques renseignées de l'indicateur (miroir du backend
    // `_compute_indicator_auto_score` et du `liveAutoScore` de la saisie), et non
    // le score de la seule première métrique : une moyenne de 2.8 doit ressortir
    // « moyen » (niveau 3) et non « très mauvais » parce que la 1re métrique l'est.
    let weightedSum = 0;
    let weightTotal = 0;
    let hasMesure = false;
    for (const metrique of row.metriques) {
      const mesure = (metrique.mesures || []).find(
        m => anneeDe(m.date_mesure) === year,
      );
      if (!mesure) continue;
      hasMesure = true;
      const score = this.metriqueNumericScore(metrique, mesure);
      if (score == null) continue; // métrique indéterminée : exclue de la moyenne
      const w = Number(metrique.ponderation) || 1;
      weightedSum += score * w;
      weightTotal += w;
    }
    if (weightTotal === 0) return hasMesure ? 'no-data' : null;
    const avg = Math.max(1, Math.min(5, Math.round(weightedSum / weightTotal)));
    return this.levelToScoreLevel(avg);
  }

  /**
   * Get score level for a specific metrique in a given year.
   */
  getMetriqueScoreForYear(metrique: Metrique, year: number): ScoreLevel | null {
    const mesures = metrique.mesures || [];
    const mesure = mesures.find(m => {
      if (!m.date_mesure) return false;
      return anneeDe(m.date_mesure) === year;
    });
    if (!mesure) return null;
    return this.mesureToScoreLevel(metrique, mesure);
  }

  /**
   * #355 / #518 — Score « global » (état courant) d'un indicateur.
   * Priorité à l'évaluation globale forcée manuellement (#356,
   * `global_score_override`) : c'est l'icône choisie sur la page globale, qui
   * doit primer sur le calcul automatique. À défaut, on retombe sur le score de
   * la dernière année renseignée (la « globale partielle » découle naturellement :
   * seules les années déjà saisies comptent).
   */
  getGlobalScoreForRow(row: IndicatorRow): ScoreLevel | null {
    const forced = row.indicateur.global_score_override;
    if (forced != null) return this.levelToScoreLevel(forced);
    const years = [...this.yearColumns()].sort((a, b) => b - a);
    for (const y of years) {
      const s = this.getScoreForYear(row, y);
      if (s && s !== 'no-data') return s;
    }
    return null;
  }

  /**
   * #247 — Score d'une mesure pour une métrique : évalue la formule ET/OU des
   * blocs (multi-blocs) via `computeCombinedScore`, sinon le seul bloc principal.
   */
  /**
   * #247 / #549 — Score numérique (1-5) d'une mesure pour une métrique via le
   * helper partagé qui gère les 3 types de grille (NUMERIQUE par seuils, CHIFFRE
   * par valeur, TEXTE par libellé) et la formule ET/OU des blocs (multi-blocs).
   * Renvoie `null` si indéterminé. Base commune du rendu par métrique et de la
   * moyenne pondérée de l'indicateur (#551).
   */
  private metriqueNumericScore(metrique: Metrique, mesure: Mesure): number | null {
    return (metrique.score_blocks?.length ?? 0) > 0
      ? computeCombinedScore(metrique, mesure.valeur, mesure.valeurs_blocs)
      : computeMetriqueScore(metrique, mesure.valeur);
  }

  private mesureToScoreLevel(metrique: Metrique, mesure: Mesure): ScoreLevel {
    const score = this.metriqueNumericScore(metrique, mesure);
    return score ? this.levelToScoreLevel(score) : 'no-data';
  }

  private levelToScoreLevel(level: number): ScoreLevel {
    const map: Record<number, ScoreLevel> = {
      1: 'very-bad',
      2: 'bad',
      3: 'neutral',
      4: 'good',
      5: 'very-good'
    };
    return map[level] || 'no-data';
  }

  /**
   * Get the rowspan for the NE cell (how many indicators share this NE).
   */
  isFirstIndicatorOfNe(group: DashboardGroup, rowIdx: number): boolean {
    if (rowIdx === 0) return true;
    return group.rows[rowIdx].subId !== group.rows[rowIdx - 1].subId;
  }

  // ===========================================================================
  // #638 — Export du tableau de bord, dans l'état où il est affiché
  // ===========================================================================

  /**
   * Exporte le tableau en classeur Excel mis en forme.
   *
   * Les lignes viennent de `filteredGroups()`, la source du rendu : onglet
   * (État / Pression / Ensemble), filtres objectif et enjeu, et recherche
   * textuelle s'appliquent donc à l'identique.
   *
   * Le pliage/dépliage des indicateurs n'est PAS reporté : c'est une commodité
   * d'affichage, pas un filtre. Les métriques sont toujours exportées, en ligne
   * de détail sous leur indicateur.
   *
   * La mise en forme est faite par le serveur (retour de recette : « dans le
   * même esprit que l'interface ») : un CSV ne porte ni couleur d'en-tête ni
   * case colorée. Le client envoie le tableau qu'il affiche, y compris le
   * niveau de score de chaque case, et reçoit le classeur.
   */
  exportTable(): void {
    const planId = this.planId();
    if (!planId || this.isExporting()) return;

    this.isExporting.set(true);
    this.adminService.downloadTableauDeBordXlsx(planId, this.buildExportPayload())
      .subscribe({
        next: (blob) => {
          this.isExporting.set(false);
          downloadBlob(
            exportFilename(['tableau-de-bord', this.activeTab(), this.planSlug()], 'xlsx'),
            blob,
          );
        },
        error: () => {
          this.isExporting.set(false);
          this.snackBar.open(
            this.t('plans.suivis.tableauDeBord.export.error'),
            this.t('common.actions.close'),
            { duration: 4000 },
          );
        },
      });
  }

  private t(key: string): string {
    return this.translate.instant(key);
  }

  /** Libellé de la 3e colonne : il dépend de l'onglet affiché. */
  private subHeaderKey(): string {
    return this.activeTab() === 'etat'
      ? 'plans.suivis.tableauDeBord.niveauExigence'
      : this.activeTab() === 'pression'
        ? 'plans.suivis.tableauDeBord.resultatAttendu'
        : 'plans.suivis.tableauDeBord.niveauOuResultat';
  }

  /**
   * Rappel des filtres actifs, en tête du classeur : sans lui, deux exports du
   * même plan sont indiscernables une fois le fichier détaché de l'écran.
   */
  private buildExportMeta(): [string, string][] {
    const objectifs = this.filters.objectifs();
    const enjeuIds = this.filters.enjeuIds();
    const recherche = this.filters.name();
    const meta: [string, string][] = [
      [this.t('plans.suivis.tableauDeBord.export.onglet'),
       this.t(`plans.suivis.tableauDeBord.${this.activeTab()}`)],
    ];
    if (objectifs.length) {
      meta.push([this.t('plans.suivis.tableauDeBord.nomObjectif'), objectifs.join(', ')]);
    }
    if (enjeuIds.length) {
      const libelles = this.enjeuFilterOptions()
        .filter(o => enjeuIds.includes(o.value))
        .map(o => o.label);
      meta.push([this.t('plans.suivis.tableauDeBord.enjeu'), libelles.join(', ')]);
    }
    if (recherche.trim()) {
      meta.push([this.t('common.actions.search'), recherche.trim()]);
    }
    return meta;
  }

  private buildExportPayload(): GridExportPayload {
    const { entetes, lignes } = this.buildExportGrid();
    return {
      titre: `${this.t('plans.suivis.tableauDeBord.title')} — ${this.planNom()}`,
      onglet: this.t(`plans.suivis.tableauDeBord.${this.activeTab()}`),
      meta: this.buildExportMeta(),
      entetes,
      // Fige les 5 colonnes d'identification : sans elles à l'écran, les
      // colonnes d'années ne se rattachent plus à rien.
      gel: 5,
      lignes,
    };
  }

  private buildExportGrid(): { entetes: string[]; lignes: GridRow[] } {
    const years = this.yearColumns();
    const entetes = [
      this.t('plans.suivis.tableauDeBord.enjeu'),
      this.t('plans.suivis.tableauDeBord.nomObjectif'),
      this.t(this.subHeaderKey()),
      this.t('plans.suivis.tableauDeBord.indicateurs'),
      this.t('plans.suivis.tableauDeBord.export.metrique'),
      ...years.map(String),
      this.t('plans.suivis.tableauDeBord.global'),
      this.t('plans.suivis.tableauDeBord.actions'),
    ];

    const lignes: GridRow[] = [];
    for (const group of this.filteredGroups()) {
      const objectif = `${group.kind === 'olt' ? 'OLT' : 'OO'} ${group.index} : ${group.label}`;
      for (const row of group.rows) {
        lignes.push({
          type: 'normal',
          cellules: [
            group.enjeuLibelle,
            objectif,
            row.subLabel,
            row.indicateur.nom_indicateur,
            '',
            ...years.map(y => this.exportScoreCell(this.getScoreForYear(row, y))),
            this.exportScoreCell(this.getGlobalScoreForRow(row)),
            this.actionsForIndicator(row).map(a => a.code).join(' '),
          ],
        });
        for (const met of row.metriques) {
          lignes.push({
            type: 'detail',
            cellules: [
              group.enjeuLibelle,
              objectif,
              row.subLabel,
              row.indicateur.nom_indicateur,
              met.unite ? `${met.nom_metrique} (${met.unite})` : met.nom_metrique,
              ...years.map(y => this.exportScoreCell(this.getMetriqueScoreForYear(met, y))),
              '', '',
            ],
          });
        }
      }
    }
    return { entetes, lignes };
  }

  /**
   * Case de score : le libellé pour la lecture, le niveau pour que le serveur
   * la colore comme la pastille correspondante à l'écran.
   */
  private exportScoreCell(level: ScoreLevel | null): GridCell {
    return level ? { t: this.getScoreLabel(level), s: level } : '';
  }

  getNeRowspan(group: DashboardGroup, rowIdx: number): number {
    const subId = group.rows[rowIdx].subId;
    let count = 0;
    for (let i = rowIdx; i < group.rows.length; i++) {
      if (group.rows[i].subId !== subId) break;
      // Ligne indicateur
      count += 1;
      // Sous-lignes métriques (uniquement quand l'indicateur est déplié)
      if (group.rows[i].expanded) {
        count += group.rows[i].metriques.length;
      }
    }
    return count;
  }
}

