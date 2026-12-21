import { Component, OnInit, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { SuiviPoursuiviBannerComponent } from '../suivi-poursuivi-banner/suivi-poursuivi-banner.component';
import { chargerPlansDuSuivi } from '../suivi-en-vigueur';
import { SuiviPoursuiviDans } from '../../../../core/models/admin.model';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { HeaderComponent } from '../../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../../shared/plan-sidebar/plan-sidebar.component';
import { AdminService } from '../../../../core/services/admin.service';
import { AuthService } from '../../../../core/services/auth.service';
import { EnjeuService } from '../../../../core/services/enjeu.service';
import { PlanificationAnnuelleService } from '../../../../core/services/planification-annuelle.service';
import {
  AjustementsParAction, operationAjustee, ranger,
} from '../../../../shared/utils/planification-effective';
import { Operation, OperationAnnee, Mesure } from '../../../../core/models/enjeu.model';
import {
  ActionStatus, ACTION_LEGEND_ITEMS, getActionIcon, getActionStatusForYear, hasSaisieRealisation,
} from '../action-status.util';
import { computeMetriqueScore, computeCombinedScore, scoreLevelName } from '../metrique-seuils.util';
import {
  prevAnnees, yearBudgetPrev, yearBudgetReal, yearJoursAgentsPrev, yearJoursAgentsReal,
} from '../../../../shared/utils/operation-budget';
import { dateDepuisISO, anneeDe } from '../../../../shared/utils/dates.utils';
import { messageErreur } from '../../../../shared/utils/erreur-api';

interface YearRow {
  annee: number;
  status: ActionStatus | null;
  /** `null` : action programmée globalement, pas de prévu annuel (#735). */
  budgetPrev: number | null;
  /** `null` : aucun suivi saisi pour l'année (« non saisi », distinct de 0 — #699). */
  budgetReal: number | null;
  etpPrev: number | null;
  etpReal: number | null;
  /** #794 — prévu du plan de gestion, quand il diffère du prévu ajusté. */
  budgetPrevPg: number | null;
  etpPrevPg: number | null;
}

/** Somme des réalisés saisis ; `null` si aucune année n'a de suivi (#699). */
function sumSaisis(values: (number | null)[]): number | null {
  const saisis = values.filter((v): v is number => v != null);
  return saisis.length ? saisis.reduce((a, b) => a + b, 0) : null;
}

interface ResponseIndicator {
  id_metrique: number;
  indicateur_nom: string | null;
  nom_metrique: string;
  valeur_cible: string;
  byYear: Map<number, string>;
  // #247 — valeurs par bloc complémentaire, par année (métrique multi-blocs).
  byYearBlocks: Map<number, Record<string, string>>;
  // #452 — métrique complète (grille) pour calculer un badge de score en visu.
  meta: any;
}

/** Surcharge manuelle proposée sur la page (3 résultats). */
type ManualResult = 'TERMINE' | 'PARTIEL' | 'NON_REALISE';

/**
 * #379 — Page globale d'une action : statut de réalisation global (modifiable),
 * indicateurs de réponse (cible + valeur par année), totaux budget/RH et
 * récapitulatif annuel (icône de réalisation + budget/RH).
 */
@Component({
  selector: 'app-action-global',
  standalone: true,
  imports: [
    SuiviPoursuiviBannerComponent,
    CommonModule, FormsModule, RouterModule, MatButtonModule, MatProgressSpinnerModule,
    MatTooltipModule, TranslateModule, HeaderComponent, PlanSidebarComponent
  ],
  templateUrl: './action-global.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './action-global.component.scss'
})
export class ActionGlobalComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);
  private readonly enjeuService = inject(EnjeuService);
  private readonly planificationService = inject(PlanificationAnnuelleService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  planId = signal<number | null>(null);
  planSlug = signal<string | null>(null);
  isLoading = signal(true);
  errorMessage = signal<string | null>(null);
  operation = signal<Operation | null>(null);

  /** #356 — Commentaire global (textarea), non obligatoire. */
  commentaire = signal<string>('');

  /**
   * #356 — L'ajustement manuel de la réalisation globale est une OPTION, pas une
   * action forcée : les contrôles restent repliés tant que l'utilisateur ne clique
   * pas sur « Ajuster manuellement » (déplié d'office si une surcharge ou un
   * commentaire existe déjà).
   */
  showOverride = signal<boolean>(false);

  /**
   * #356 — Section affichée sous la réalisation globale, via un toggle façon
   * tableau de bord : « Indicateurs de réponse » ou « Récapitulatif »
   * (budget/RH + récapitulatif annuel). « Récapitulatif » est l'onglet par défaut.
   */
  activeSection = signal<'reponse' | 'recap'>('recap');
  setSection(s: 'reponse' | 'recap'): void { this.activeSection.set(s); }

  legendItems = ACTION_LEGEND_ITEMS;

  /** Surcharge globale : droits gestionnaire (cf. canManageLifecycle). */
  private niveauIdByMnemonique = signal<Map<string, number>>(new Map());
  /** mesures par métrique (indicateurs de réponse). */
  private mesuresByMetrique = signal<Map<number, Mesure[]>>(new Map());
  /** Boutons de résultat proposés. */
  readonly manualResults: { value: ManualResult; labelKey: string }[] = [
    { value: 'TERMINE', labelKey: 'plans.suivis.actionGlobal.statut.realise' },
    { value: 'PARTIEL', labelKey: 'plans.suivis.actionGlobal.statut.partiel' },
    { value: 'NON_REALISE', labelKey: 'plans.suivis.actionGlobal.statut.nonRealise' },
  ];

  /** #896 — forcer le résultat global : qui gère le plan (`peut_gerer`, même
   *  règle que le serveur, `user_can_manage_plan`). */
  private planPeutGerer = signal(false);
  /** Brouillon d'une nouvelle version : la version en vigueur qui porte le suivi (lecture seule ici). */
  suiviEnVigueur = signal<SuiviPoursuiviDans | null>(null);
  canManageGlobal = computed<boolean>(() => this.planPeutGerer() && !this.suiviEnVigueur());

  /** Années couvertes par l'action (annee_min..annee_max). */
  years = computed<number[]>(() => {
    const op = this.operation();
    if (!op) return [];
    const min = op.annee_min ?? new Date().getFullYear();
    const max = op.annee_max ?? min;
    const arr: number[] = [];
    for (let y = min; y <= max; y++) arr.push(y);
    return arr;
  });

  /** Indicateurs de réponse de l'action (type REPONSE) + valeurs par année. */
  responseIndicators = computed<ResponseIndicator[]>(() => {
    const op = this.operation();
    if (!op) return [];
    const reps = (op.metriques || []).filter(
      m => (m.indicateur_type || '').toUpperCase() === 'REPONSE');
    const map = this.mesuresByMetrique();
    return reps.map(m => {
      // Une métrique peut avoir plusieurs mesures la même année : on retient la
      // PLUS RÉCENTE (date_mesure), pour être cohérent avec le formulaire de suivi.
      const byYear = new Map<number, string>();
      const byYearBlocks = new Map<number, Record<string, string>>();
      const bestTs = new Map<number, number>();
      for (const mes of (map.get(m.id_metrique) || [])) {
        if (!mes.date_mesure) continue;
        // #862 — année lue dans la chaîne (pas de fuseau) ; l'instant ne sert
        // qu'à comparer deux mesures de la même année.
        const y = anneeDe(mes.date_mesure)!;
        const t = dateDepuisISO(mes.date_mesure)!.getTime();
        if (!bestTs.has(y) || t >= (bestTs.get(y) as number)) {
          bestTs.set(y, t);
          byYear.set(y, mes.valeur);
          byYearBlocks.set(y, mes.valeurs_blocs || {});
        }
      }
      return {
        id_metrique: m.id_metrique,
        indicateur_nom: m.indicateur_nom ?? null,
        nom_metrique: m.nom_metrique,
        valeur_cible: m.etat_reference || '',
        byYear,
        byYearBlocks,
        meta: m,
      };
    });
  });

  /** #452 — Niveau de score (badge SVG) d'une valeur saisie pour un indicateur
   *  de réponse en grille. Renvoie null si non scorable (format simple / hors grille). */
  responseScoreLevel(ri: ResponseIndicator, year: number): string | null {
    const value = ri.byYear.get(year);
    const hasBlocks = (ri.meta?.score_blocks?.length ?? 0) > 0;
    if (!value && !hasBlocks) return null;
    // #247 — score combiné multi-blocs (mono-bloc = valeur unique).
    const score = hasBlocks
      ? computeCombinedScore(ri.meta, value, ri.byYearBlocks.get(year))
      : computeMetriqueScore(ri.meta, value);
    return score == null ? null : scoreLevelName(score);
  }

  /** #794 — années ajustées des actions du plan (planification annuelle). */
  ajustements = signal<AjustementsParAction>(new Map());

  /** #794 — l'action telle que le suivi la lit : programmation ajustée. */
  operationEffective = computed<Operation | null>(() => {
    const op = this.operation();
    return op ? operationAjustee(op, this.ajustements()) : null;
  });

  yearRows = computed<YearRow[]>(() => {
    const op = this.operationEffective();
    const pg = this.operation();
    if (!op || !pg) return [];
    const globale = !!op.programmation_globale;
    const pgParAnnee = new Map((pg.operation_annees || []).map(oa => [oa.annee, oa]));
    return [...(op.operation_annees || [])]
      .sort((a, b) => a.annee - b.annee)
      .map(oa => {
        const saisi = hasSaisieRealisation(oa);
        const ajustee = !!(oa as { ajustee?: boolean }).ajustee;
        const pgOa = pgParAnnee.get(oa.annee);
        // Action globale (#735) : prévu annuel seulement s'il a été ajusté.
        const budgetPrev = globale && !ajustee ? null : yearBudgetPrev(op, oa).total ?? 0;
        const etpPrev = globale && !ajustee ? null : yearJoursAgentsPrev(oa, true) ?? 0;
        const budgetPrevPg = globale ? null : pgOa ? yearBudgetPrev(pg, pgOa).total ?? 0 : 0;
        const etpPrevPg = globale ? null : pgOa ? yearJoursAgentsPrev(pgOa, true) ?? 0 : 0;
        return {
        annee: oa.annee,
        // #794 — le statut se lit sur la planification ajustée.
        status: getActionStatusForYear(op, oa.annee),
        // #616 — budget et temps de travail DÉRIVÉS de ce qui est réellement
        // saisi (détail des coûts, lignes RH), sinon les modes « + type de
        // poste » et les suivis n'apparaissaient jamais dans les totaux.
        budgetPrev,
        // #699 — année sans suivi (jamais saisie ou effacée) : « non saisi »,
        // pour ne pas lire un 0 à côté du prévu comme une réalisation.
        budgetReal: saisi ? yearBudgetReal(op, oa).total ?? 0 : null,
        etpPrev,
        etpReal: saisi ? yearJoursAgentsReal(oa) ?? 0 : null,
        budgetPrevPg: ajustee && budgetPrevPg !== budgetPrev ? budgetPrevPg : null,
        etpPrevPg: ajustee && etpPrevPg !== etpPrev ? etpPrevPg : null,
        };
      });
  });

  // #735 — le prévu se lit sur les lignes qui le portent (`prevAnnees`) : la
  // ligne globale d'une action programmée sur sa période, sinon ses années.
  // #794 — années ajustées comprises.
  budgetTotal = computed(() => {
    const op = this.operationEffective();
    const rows = this.yearRows();
    return {
      prev: op ? this.anneesDuPrevu(op).reduce((s, oa) => s + (yearBudgetPrev(op, oa).total ?? 0), 0) : 0,
      real: sumSaisis(rows.map(r => r.budgetReal)),
    };
  });

  etpTotal = computed(() => {
    const op = this.operationEffective();
    const rows = this.yearRows();
    return {
      prev: op ? this.anneesDuPrevu(op).reduce((s, oa) => s + (yearJoursAgentsPrev(oa, true) ?? 0), 0) : 0,
      real: sumSaisis(rows.map(r => r.etpReal)),
    };
  });

  /** #794 — action globale ajustée : ses années ajustées remplacent le prévu
   *  « sur la période » (comme le Bilan et les exports). */
  private anneesDuPrevu(op: Operation): OperationAnnee[] {
    const ajustees = (op.operation_annees || []).filter(oa => (oa as { ajustee?: boolean }).ajustee);
    return op.programmation_globale && ajustees.length ? ajustees : prevAnnees(op);
  }

  ngOnInit(): void {
    const slug = this.route.snapshot.paramMap.get('slug');
    const opId = Number(this.route.snapshot.paramMap.get('operation_id'));
    if (slug) {
      this.planSlug.set(slug);
      // Brouillon d'une nouvelle version : suivi de la version en vigueur, en lecture.
      chargerPlansDuSuivi(this.adminService, slug).subscribe({
        next: ({ plan, enVigueur }) => {
          this.suiviEnVigueur.set(enVigueur);
          this.planId.set(plan.id_pg);
          this.planPeutGerer.set(plan.peut_gerer === true);
          // #794 — prévu de la planification annuelle ajustée.
          this.planificationService.ajustements(plan.id_pg).subscribe({
            next: (r) => this.ajustements.set(ranger(r.ajustements)),
            error: () => this.ajustements.set(new Map()),
          });
        },
      });
    }
    this.adminService.getNomenclaturesByType('NIVEAU_REALISATION').subscribe({
      next: (noms) => {
        const map = new Map<string, number>();
        noms.forEach(n => { if (n.mnemonique) map.set(n.mnemonique, n.id_nomenclature); });
        this.niveauIdByMnemonique.set(map);
      }
    });
    if (opId) {
      this.enjeuService.getOperation(opId).subscribe({
        next: (op) => {
          this.operation.set(op);
          this.commentaire.set((op as any).niveau_realisation_global_commentaire ?? '');
          this.isLoading.set(false);
          this.loadResponseMesures(op);
        },
        error: () => {
          this.errorMessage.set('Erreur lors du chargement de l\'action');
          this.isLoading.set(false);
        },
      });
    } else {
      this.isLoading.set(false);
    }
  }

  /** Charge les mesures des indicateurs de réponse (type REPONSE). */
  private loadResponseMesures(op: Operation): void {
    const reps = (op.metriques || []).filter(
      m => (m.indicateur_type || '').toUpperCase() === 'REPONSE');
    for (const m of reps) {
      this.enjeuService.getMesuresByMetrique(m.id_metrique).subscribe({
        next: (list) => {
          const map = new Map(this.mesuresByMetrique());
          map.set(m.id_metrique, list);
          this.mesuresByMetrique.set(map);
        },
      });
    }
  }

  /**
   * #531 — Lien vers la fiche synthétique de l'action. Le paramètre `from=suivi`
   * indique à la fiche de revenir vers le suivi des actions au clic « Retour ».
   */
  goToFiche(): void {
    const slug = this.planSlug();
    const op = this.operation();
    if (slug && op) {
      this.router.navigate(
        ['/plans', slug, 'enjeux', 'operations', op.id_operation, 'fiche'],
        { queryParams: { from: 'suivi' } },
      );
    }
  }

  // --- Statut global ---
  getActionIcon(status: ActionStatus | null): string { return getActionIcon(status); }

  /**
   * État global affiché. La réalisation globale est une appréciation sur TOUTE
   * la période de l'action — pas un avancement « à ce jour ». Les états temporels
   * du calcul (« en cours », « non démarré ») ne concluent donc rien : on renvoie
   * `a_evaluer`, qui invite à une évaluation manuelle plutôt que d'afficher un
   * statut trompeur.
   */
  globalState(): 'realise' | 'partiel' | 'non_realise' | 'a_evaluer' {
    const op = this.operation();
    const m = op?.niveau_realisation_global_mnemonique;
    switch (m) {
      case 'TERMINE': return 'realise';
      case 'PARTIEL': return 'partiel';
      case 'ABANDONNE':
      case 'REPORTE':
      case 'NON_REALISE':
        // #417 — la croix « non réalisé » du global n'apparaît que si le
        // gestionnaire a explicitement indiqué la non-réalisation : soit via
        // une appréciation globale manuelle, soit en marquant au moins une
        // année « non réalisée ». Sinon, la case reste vide (à évaluer).
        return (op?.niveau_realisation_global_manuel || this.hasYearMarkedNotRealized())
          ? 'non_realise' : 'a_evaluer';
      default: return 'a_evaluer'; // NON_DEMARRE, EN_COURS, null → rien de conclu
    }
  }

  /** #417 — vrai si au moins une année est explicitement marquée « non réalisée ». */
  private hasYearMarkedNotRealized(): boolean {
    const op = this.operation();
    return !!op?.operation_annees?.some(
      (a: any) => a.realisation?.niveau_realisation_mnemonique === 'NON_REALISE',
    );
  }

  /** Vrai quand aucune conclusion automatique n'est possible (à évaluer). */
  isAEvaluer(): boolean { return this.globalState() === 'a_evaluer'; }

  /** Icône du statut global affiché (vide pour « à évaluer »). */
  globalStateIcon(): string {
    switch (this.globalState()) {
      case 'realise': return 'assets/images/icons/realise.png';
      case 'partiel': return 'assets/images/icons/partiellement-realise.png';
      case 'non_realise': return 'assets/images/icons/non-realise-seul.svg';
      default: return '';
    }
  }

  /** Clé i18n du libellé du statut global affiché. */
  globalStateLabelKey(): string {
    switch (this.globalState()) {
      case 'realise': return 'plans.suivis.actionGlobal.statut.realise';
      case 'partiel': return 'plans.suivis.actionGlobal.statut.partiel';
      case 'non_realise': return 'plans.suivis.actionGlobal.statut.nonRealise';
      default: return 'plans.suivis.actionGlobal.statut.aEvaluer';
    }
  }

  /** Bouton actif = surcharge manuelle correspondant au résultat courant. */
  isCurrentResult(value: ManualResult): boolean {
    const op = this.operation();
    return !!op?.niveau_realisation_global_manuel
      && op?.niveau_realisation_global_mnemonique === value;
  }

  /**
   * Pose (value) ou retire (null = automatique) la surcharge du résultat global.
   * Le commentaire courant est préservé (#356).
   */
  setGlobalManuel(value: ManualResult | null): void {
    const op = this.operation();
    if (!op) return;
    const niveauId = value === null ? null : (this.niveauIdByMnemonique().get(value) ?? null);
    if (value !== null && niveauId === null) return;
    const comment = this.commentaire().trim();
    // Auto sans commentaire → suppression complète ; sinon on conserve le commentaire.
    const commentArg = (value === null && !comment) ? undefined : comment;
    this.enjeuService.setGlobalRealisation(op.id_operation, niveauId, commentArg).subscribe({
      next: (res) => this.applyGlobalResponse(res),
      error: (err: unknown) => this.snackBar.open(
        messageErreur(err, this.translate.instant('plans.suivis.actionGlobal.saveError')),
        this.translate.instant('common.actions.close'),
        { duration: 6000 },
      ),
    });
  }

  /** #356 — Enregistre le commentaire seul (sans toucher au statut forcé). */
  saveComment(): void {
    const op = this.operation();
    if (!op) return;
    // Conserve le niveau forcé courant le cas échéant (commentaire indépendant).
    const niveauId = op.niveau_realisation_global_manuel
      ? (this.niveauIdByMnemonique().get(op.niveau_realisation_global_mnemonique || '') ?? null)
      : null;
    this.enjeuService.setGlobalRealisation(op.id_operation, niveauId, this.commentaire().trim()).subscribe({
      next: (res) => {
        this.applyGlobalResponse(res);
        this.snackBar.open(
          this.translate.instant('plans.suivis.actionGlobal.commentSaved'),
          this.translate.instant('common.actions.close'),
          { duration: 2500 }
        );
      },
      error: (err: unknown) => this.snackBar.open(
        messageErreur(err, this.translate.instant('plans.suivis.actionGlobal.saveError')),
        this.translate.instant('common.actions.close'),
        { duration: 6000 },
      ),
    });
  }

  private applyGlobalResponse(res: { niveau_realisation_global_mnemonique: string | null;
                                     niveau_realisation_global_label: string | null;
                                     niveau_realisation_global_manuel: boolean;
                                     niveau_realisation_global_commentaire?: string | null; }): void {
    this.operation.update(cur => cur ? {
      ...cur,
      niveau_realisation_global_mnemonique: res.niveau_realisation_global_mnemonique,
      niveau_realisation_global_label: res.niveau_realisation_global_label,
      niveau_realisation_global_manuel: res.niveau_realisation_global_manuel,
      niveau_realisation_global_commentaire: res.niveau_realisation_global_commentaire ?? '',
    } as Operation : cur);
  }

  ecartPct(prev: number, real: number): number | null {
    return prev > 0 ? ((real - prev) / prev) * 100 : null;
  }
}
