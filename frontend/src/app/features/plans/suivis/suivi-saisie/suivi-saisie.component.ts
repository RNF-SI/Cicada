/**
 * Page de saisie d'un suivi de réalisation (Phase 2 - Suivis).
 *
 * Route : /plans/:slug/suivis/saisie/:operation_id/:annee
 *
 * Modes de ventilation gérés :
 *   - 'none'        : budget + ETP saisis au niveau de l'année (un seul jeu de champs)
 *   - 'by_type'     : split fonctionnement / investissement au niveau de l'année
 *   - 'by_org'      : un sous-tableau par organisme, budget total par organisme
 *   - 'by_org_type' : un sous-tableau par organisme avec fonct + invest
 * Dans les deux modes ventilés par organisme, une ligne TOTAL agrège les organismes.
 *
 * La carte SIG et les indicateurs de réponse seront ajoutés en itération suivante.
 */
import { AvecSaisieNonEnregistree, avertirAvantFermeture, confirmerAbandonSaisie } from '../../../../shared/utils/saisie-non-enregistree';
import { chargerPlansDuSuivi } from '../suivi-en-vigueur';
import { SuiviPoursuiviBannerComponent } from '../suivi-poursuivi-banner/suivi-poursuivi-banner.component';
import { SuiviPoursuiviDans } from '../../../../core/models/admin.model';
import { Component, OnInit, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import {
  AbstractControl, FormArray, FormBuilder, FormGroup, FormsModule, ReactiveFormsModule,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatSelectModule } from '@angular/material/select';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Observable, finalize, forkJoin, of, switchMap, tap } from 'rxjs';

import { HeaderComponent } from '../../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../../shared/plan-sidebar/plan-sidebar.component';
import { FormFieldComponent } from '../../../../shared/components/form-field/form-field.component';
import { EmpriseEditorComponent } from '../../../../shared/components/emprise-editor/emprise-editor.component';
import { ConfirmDialogComponent, ConfirmDialogData } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import { AdminService } from '../../../../core/services/admin.service';
import { EnjeuService } from '../../../../core/services/enjeu.service';
import { RealisationService } from '../../../../core/services/realisation.service';
import { RhService } from '../../../../core/services/rh.service';
import { Financeur, Poste, OperationRHLigne, CategorieDepense, RealisationFinanceur } from '../../../../core/models/rh.model';
import { Mesure, MesureCreatePayload } from '../../../../core/models/enjeu.model';
import {
  Operation,
  OperationAnnee,
  OperationAnneeOrganisme,
  RealisationUpsertPayload,
  RealisationOrganismeUpsertPayload,
} from '../../../../core/models/enjeu.model';
import { formatScoreRange, computeMetriqueScore, computeCombinedScore, scoreLevelName, formatBlockFormula } from '../metrique-seuils.util';
import { hasSaisieRealisation } from '../action-status.util';
import { posteDisplayLabel, posteDisplayLabelById } from '../../../../shared/utils/poste-label';
import {
  hasTypeBudget, salaryIsComputed, tempsParPoste, salaryIsComputedReal, salaryOptionAvailable, yearBudgetPrev, yearBudgetReal, yearJoursPrev, yearJoursReal,
} from '../../../../shared/utils/operation-budget';
import { planEndYear } from '../../../../shared/utils/plan-periode';
import { PlanificationAnnuelleService } from '../../../../core/services/planification-annuelle.service';
import {
  AjustementsParAction, infoAjustementAnnee, operationAjustee, ranger,
} from '../../../../shared/utils/planification-effective';
import { downloadBlob } from '../../../../shared/utils/chart-image-export';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { anneeDe } from '../../../../shared/utils/dates.utils';
import { messageErreur } from '../../../../shared/utils/erreur-api';

interface Niveau {
  id_nomenclature: number;
  mnemonique: string;
  label: string;
}

/** Mêmes statuts que plan-suivi-actions, partagés pour cohérence visuelle. */
type ActionStatus = 'planned' | 'planned-realized' | 'planned-partial' | 'realized-unplanned' | 'partial-unplanned';

@Component({
  selector: 'app-suivi-saisie',
  standalone: true,
  imports: [
    SuiviPoursuiviBannerComponent,
    CommonModule, RouterModule, FormsModule, ReactiveFormsModule,
    MatButtonModule, MatProgressSpinnerModule, MatSnackBarModule,
    MatSelectModule, MatDialogModule,
    TranslateModule,
    MatTooltipModule,
    HeaderComponent, PlanSidebarComponent, FormFieldComponent,
    EmpriseEditorComponent, CheckboxComponent,
  ],
  templateUrl: './suivi-saisie.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './suivi-saisie.component.scss',
})
export class SuiviSaisieComponent implements OnInit, AvecSaisieNonEnregistree {
  /** #803 — version du même rang qui porte désormais le suivi (renvoi). */
  suiteSuivi = signal<SuiviPoursuiviDans | null>(null);
  /** Brouillon d'une nouvelle version : la version en vigueur qui porte le suivi jusqu'à la validation. */
  suiviEnVigueur = signal<SuiviPoursuiviDans | null>(null);

  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly fb = inject(FormBuilder);
  private readonly snack = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  private readonly translate = inject(TranslateService);
  // #855 — fermeture de l'onglet ou F5 avec une saisie en cours.
  private readonly _avertir = avertirAvantFermeture(() => this.aDesModificationsNonEnregistrees());
  private readonly adminService = inject(AdminService);
  private readonly enjeuService = inject(EnjeuService);
  private readonly realisationService = inject(RealisationService);
  private readonly rhService = inject(RhService);
  private readonly planificationService = inject(PlanificationAnnuelleService);

  /** #794 — l'action telle que le plan de gestion la programme ; `operation`
   *  porte la planification annuelle ajustée (prévu affiché, statuts). */
  operationPg = signal<Operation | null>(null);
  private ajustements: AjustementsParAction | null = null;
  private actionChargee = false;

  /** #794 — année sélectionnée : prévu ajusté et prévu du plan, si ajustée. */
  ajustementAnnee = computed(() =>
    infoAjustementAnnee(this.operation(), this.operationPg(), this.selectedYear()));

  /** #794 — « Reporté » proposé (année reportée, suivi pas encore saisi). */
  niveauReportePropose = signal(false);

  // -------- Routing / context --------
  planSlug = signal<string | null>(null);
  planId = signal<number | null>(null);
  planNom = signal<string>('');
  planStatut = signal<string | null>(null);
  // #418 — plage d'années du PLAN (et non de l'action) : permet la saisie d'un
  // suivi sur une année où l'action n'était pas programmée (« réalisée non prévue »).
  planYearStart = signal<number | null>(null);
  planYearEnd = signal<number | null>(null);
  operationId = signal<number | null>(null);
  selectedYear = signal<number>(new Date().getFullYear());

  // #379 — la saisie n'est possible qu'une fois le plan validé. Sinon, la page
  // reste consultable mais le formulaire est désactivé (source d'erreurs sinon).
  private readonly VALIDATED_STATUSES = ['valide', 'modifie', 'mi_parcours', 'archive'];
  planNotValidated = computed(() => {
    const s = this.planStatut();
    return !!s && !this.VALIDATED_STATUSES.includes(s);
  });
  /** #740 — utilisateur lié au plan sans droit de saisie : il consulte le suivi. */
  lectureSeule = signal(false);
  /** #727 — droit d'export du plan (référents et gestionnaires). */
  peutExporter = signal(false);
  isExportingFiche = signal(false);
  /** Saisie impossible : plan non validé (#379) ou consultation seule (#740). */
  saisieBloquee = computed(() => this.planNotValidated() || this.lectureSeule());
  /** #762 — « Modifier » cliqué : l'année déjà enregistrée repasse en saisie. */
  editionDemandee = signal(false);
  /** #762 — année déjà enregistrée : affichée en lecture tant qu'on n'a pas
   *  cliqué sur « Modifier ». Une année jamais saisie s'ouvre en saisie. */
  enLecture = computed(() =>
    !this.saisieBloquee() && this.hasSaisieForYear() && !this.editionDemandee());
  /** Formulaire non modifiable : saisie bloquée (#379 / #740) ou lecture (#762). */
  formVerrouille = computed(() => this.saisieBloquee() || this.enLecture());

  // -------- Data --------
  operation = signal<Operation | null>(null);
  niveaux = signal<Niveau[]>([]);

  // #379 — Le formulaire ne propose que 3 niveaux : Réalisée / Partiellement
  // réalisée / Non réalisée (les autres mnémoniques restent en base pour les
  // données historiques et le statut global).
  private readonly NIVEAU_SAISIE: { mnemonique: string; labelKey: string }[] = [
    { mnemonique: 'TERMINE', labelKey: 'plans.suivis.saisie.niveau.realisee' },
    { mnemonique: 'PARTIEL', labelKey: 'plans.suivis.saisie.niveau.partielle' },
    { mnemonique: 'NON_REALISE', labelKey: 'plans.suivis.saisie.niveau.nonRealisee' },
  ];
  niveauSaisieOptions = computed<{ id: number; labelKey: string }[]>(() => {
    const byMnem = new Map(this.niveaux().map(n => [n.mnemonique, n]));
    // #794 — « Reportée » s'ajoute pour une année reportée par la planification
    // annuelle (ou déjà saisie ainsi).
    const reportee = this.ajustementAnnee()?.statut === 'reportee'
      || this.currentOperationAnnee()?.realisation?.niveau_realisation_mnemonique === 'REPORTE';
    const options = reportee
      ? [...this.NIVEAU_SAISIE, { mnemonique: 'REPORTE', labelKey: 'plans.suivis.saisie.niveau.reportee' }]
      : this.NIVEAU_SAISIE;
    return options
      .map(o => {
        const n = byMnem.get(o.mnemonique);
        return n ? { id: n.id_nomenclature, labelKey: o.labelKey } : null;
      })
      .filter((x): x is { id: number; labelKey: string } => x !== null);
  });
  isLoading = signal(true);
  isSaving = signal(false);
  errorMessage = signal<string | null>(null);

  /** #609 — affiche l'erreur « niveau obligatoire » après une tentative d'enregistrement. */
  showNiveauError = signal(false);

  /** Mnémonique d'un niveau de réalisation depuis son id (ou null). */
  private niveauMnemo(id: number | null | undefined): string | null {
    if (id == null) return null;
    return this.niveaux().find(n => n.id_nomenclature === id)?.mnemonique ?? null;
  }

  /**
   * #609 — Périodicité réalisée dérivée du niveau : « réalisé » (TERMINE) ou
   * « partiellement réalisé » (PARTIEL) ⇒ cochée ; sinon décochée.
   */
  private periodiciteFromNiveau(niveauId: number | null | undefined): boolean {
    const m = this.niveauMnemo(niveauId);
    return m === 'TERMINE' || m === 'PARTIEL';
  }

  /**
   * Mode édition de l'emprise réalisée. Quand `true`, on remplace la
   * `app-leaflet-map` (lecture seule) par `app-leaflet-map-edit`
   * (avec outils de dessin Leaflet-Draw). L'emprise prévue de l'opération
   * reste affichée en arrière-plan (pointillés terra-cotta) comme repère.
   */
  isEditingGeom = signal(false);

  /**
   * Emprise réalisée en cours d'édition (avant sauvegarde).
   * `undefined` = pas de modification locale, on utilise la valeur serveur.
   * `null` = l'utilisateur a effacé la géométrie.
   */
  pendingGeomRealisee = signal<any | undefined>(undefined);

  // -------- Form --------
  form: FormGroup = this.fb.group({
    // #609 — le niveau de réalisation est obligatoire pour enregistrer un suivi.
    id_niveau_realisation: [null, Validators.required],
    // #609 — la périodicité réalisée n'est plus saisie : elle est dérivée du
    // niveau (réalisé / partiel → cochée, non réalisé → décochée). Conservée dans
    // le form pour la rétro-compat des données existantes.
    periodicite_realisee: [false],
    budget_realise: [null],
    budget_fonctionnement_realise: [null],
    budget_investissement_realise: [null],
    etp_realise: [null],
    // #624 — détail des coûts réalisés au niveau année (mode « par type de
    // budget + type de poste » : même décomposition que la ventilation
    // maximale, sans organisme).
    // #722 — coût salarial réalisé SAISI (case « calculé automatiquement » décochée).
    cout_salarial_realise: [null],
    cout_salarial_invest_realise: [null],
    cout_stage_realise: [null],
    cout_prestataire_realise: [null],
    autre_cout_realise: [null],
    autre_cout_commentaire_realise: [''],
    cout_prestataire_invest_realise: [null],
    autre_cout_invest_realise: [null],
    autre_cout_invest_commentaire_realise: [''],
    // #541 — opérateur(s) réalisé(s) (par année). Les financeurs de l'année
    // sont ceux du tableau des montants (#790).
    operateurs_realises: [''],
    commentaires: [''],
    /** Une ligne par organisme quand ventilation_mode ∈ {by_org, by_org_type}. */
    organismes: this.fb.array<FormGroup>([]),
    /** Une ligne par métrique liée à l'opération (indicateurs de réponse). */
    indicateurs: this.fb.array<FormGroup>([]),
    /** #560 — une ligne par temps de travail réalisé (poste/organisme). */
    rhLignes: this.fb.array<FormGroup>([]),
  });

  /** Helper d'accès typé aux FormArrays. */
  get organismesFA(): FormArray<FormGroup> {
    return this.form.get('organismes') as FormArray<FormGroup>;
  }
  get indicateursFA(): FormArray<FormGroup> {
    return this.form.get('indicateurs') as FormArray<FormGroup>;
  }
  get rhLignesFA(): FormArray<FormGroup> {
    return this.form.get('rhLignes') as FormArray<FormGroup>;
  }

  // #560 — postes du PG, cibles possibles du temps de travail réalisé.
  postes = signal<Poste[]>([]);
  /** #790 — financeurs du plan et montants de l'année affichée. */
  financeursPlan = signal<Financeur[]>([]);
  financeursAnnee = signal<LigneFinanceurSuivi[]>([]);
  /** Financeur choisi dans « ajouter un financeur non prévu ». */
  financeurAAjouter: number | null = null;

  /**
   * Ce que le tableau RH cible, aligné sur le mode de saisie de l'action :
   * ses postes si elle est déclinée, sinon les organismes de la ventilation
   * budgétaire, sinon un temps total sans cible (#580 — mode global).
   */
  rhMode = computed<'postes' | 'organismes' | 'global'>(() => this.computeRhMode());

  /** Même règle que la fiche action (`rhModeFor`). */
  computeRhMode(): 'postes' | 'organismes' | 'global' {
    // #760 — c'est la case du SUIVI qui fixe les lignes du temps réalisé ;
    // décochée, on retombe sur la disposition du mode sans poste.
    if (this.declinaisonPosteRealise()) return 'postes';
    const mode = this.operation()?.ventilation_mode;
    return mode === 'by_org' || mode === 'by_org_type' ? 'organismes' : 'global';
  }

  /** #760 — programmation déclinée par poste (même règle que la fiche action). */
  declinaisonPosteVerrouillee(): boolean {
    const op = this.operation();
    return !!op && tempsParPoste(op);
  }

  /**
   * #760 — temps réalisé décliné par type de poste : réglage du suivi, cochée
   * d'office (et non décochable) si la programmation l'est, décochée sinon.
   */
  declinaisonPosteRealise(): boolean {
    if (this.declinaisonPosteVerrouillee()) return true;
    return !!this.operation()?.declinaison_par_poste_realise;
  }

  /** #735 (retour 21/10) — la catégorie (fonctionnement / investissement /
   *  bénévolat) du temps réalisé n'est demandée que si le mode ventile par type
   *  de budget, comme à la saisie de l'action. */
  showRhCategorie(): boolean {
    return this.showInvest();
  }

  /**
   * #759 — temps global sans catégorie de dépense (aucune ventilation) : un
   * seul « Temps de travail total » par année, sans ajout de ligne ni
   * distinction agent / partenaire.
   */
  rhTotalUnique(): boolean {
    return !!this.operation() && this.computeRhMode() === 'global' && !this.showRhCategorie();
  }

  // ---- #735 — action programmée GLOBALEMENT sur sa période ------------------

  /** Budget et temps de travail prévus pour toute la période, sans détail annuel. */
  isGlobale(): boolean {
    return !!this.operation()?.programmation_globale;
  }

  /** Ligne qui porte le prévu d'une action globale. */
  globalRow(): OperationAnnee | null {
    return this.isGlobale() ? this.operation()?.operation_annee_globale ?? null : null;
  }

  /** Années programmées de l'action, ou toutes ses années à défaut. */
  periodeLabel = computed<string>(() => {
    const annees = this.operation()?.operation_annees ?? [];
    const programmees = annees.filter(a => a.periodicite).map(a => a.annee);
    const ys = programmees.length ? programmees : annees.map(a => a.annee);
    if (!ys.length) return '';
    const min = Math.min(...ys);
    const max = Math.max(...ys);
    return min === max ? String(min) : `${min}–${max}`;
  });

  /** Prévu sur la période (rappel au-dessus du tableau). */
  prevuPeriode = computed<{ budget: number; fonct: number | null; invest: number | null; jours: number } | null>(() => {
    const op = this.operation();
    const g = this.globalRow();
    if (!op || !g) return null;
    const b = yearBudgetPrev(op, g);
    return { budget: b.total ?? 0, fonct: b.fonctionnement, invest: b.investissement, jours: yearJoursPrev(g) ?? 0 };
  });

  /** Réalisé ENREGISTRÉ, cumulé sur toutes les années (à comparer au prévu de la période). */
  realiseCumule = computed<{ budget: number; jours: number }>(() => {
    const op = this.operation();
    let budget = 0;
    let jours = 0;
    for (const oa of op?.operation_annees ?? []) {
      budget += yearBudgetReal(op!, oa).total ?? 0;
      jours += yearJoursReal(oa) ?? 0;
    }
    return { budget, jours };
  });

  /** Lignes porteuses d'organismes : les années, plus la ligne globale. */
  private orgSources(): OperationAnnee[] {
    const op = this.operation();
    const g = this.globalRow();
    return [...(op?.operation_annees ?? []), ...(g ? [g] : [])];
  }

  /** Organismes de la ventilation de l'action (cibles en mode organisme). */
  rhOrganismes = computed<{ id_organisme: number; nom_organisme: string }[]>(() => {
    const map = new Map<number, { id_organisme: number; nom_organisme: string }>();
    for (const oa of this.orgSources()) {
      for (const oao of oa.organismes ?? []) {
        if (oao.id_organisme != null && !map.has(oao.id_organisme)) {
          map.set(oao.id_organisme, {
            id_organisme: oao.id_organisme,
            nom_organisme: oao.organisme_nom ?? '',
          });
        }
      }
    }
    return Array.from(map.values()).sort((a, b) =>
      a.nom_organisme.localeCompare(b.nom_organisme),
    );
  });

  /** Mesures existantes par metrique_id, pré-chargées au load. */
  private mesuresByMetrique = new Map<number, Mesure[]>();

  // -------- Computed --------
  /**
   * Layout de saisie du réalisé — pendant du `budgetMode()` de la fiche action.
   * #600 (retour 08/2026) : le détail des coûts ne dépend plus du « type de
   * poste » mais de la case « déclinaison par type de coût » de l'action ; les
   * 4 modes ventilant par type de budget peuvent donc l'afficher (ou pas).
   */
  ventilationMode = computed<
    'none' | 'by_org' | 'by_type' | 'by_org_type' | 'by_type_poste' | 'by_org_type_poste'
  >(() => {
    const op = this.operation();
    const mode = op?.ventilation_mode ?? 'none';
    const parOrganisme = mode === 'by_org' || mode === 'by_org_type' || mode === 'by_org_type_poste';
    // #735 — « aucune » et « par organisme » détaillent aussi leurs coûts :
    // même tableau, sans bloc investissement (`showInvest()`).
    // #741 — c'est la déclinaison du RÉALISÉ qui fixe le tableau de saisie.
    if (this.declinaisonRealise()) {
      return parOrganisme ? 'by_org_type_poste' : 'by_type_poste';
    }
    if (!hasTypeBudget(mode)) return mode;
    return parOrganisme ? 'by_org_type' : 'by_type';
  });

  // ---- #741 — réglages propres au suivi ------------------------------------

  /** Réalisé décliné par type de coût (≥ programmation). */
  declinaisonRealise(): boolean {
    const op = this.operation();
    return op?.declinaison_par_type_cout_realise ?? (op?.declinaison_par_type_cout !== false);
  }

  /** Programmation déclinée par type de coût : le suivi l'est d'office. */
  declinaisonVerrouillee(): boolean {
    return this.operation()?.declinaison_par_type_cout !== false;
  }

  /** Prévu détaillé par type de coût : sinon, seuls ses totaux sont rappelés. */
  prevDetail(): boolean {
    return this.operation()?.declinaison_par_type_cout !== false;
  }

  /** La case « coût salarial calculé » n'a de sens que pour un temps décliné par poste. */
  showSalaireRealiseOption(): boolean {
    return salaryOptionAvailable(this.declinaisonRealise(), this.declinaisonPosteRealise());
  }

  isSavingReglages = signal(false);

  // ---- #761 — réglages du 1er suivi du plan proposés par défaut ------------

  /** Réglages proposés (non encore enregistrés) ; null s'il n'y a rien à proposer. */
  reglagesProposes = signal<{
    declinaison_par_type_cout_realise: boolean;
    declinaison_par_poste_realise: boolean;
  } | null>(null);
  private reglagesDemandes = false;

  /**
   * #761 — action sans réglage ni suivi : on lui propose les réglages du 1er
   * suivi saisi du plan. Les règles de la programmation priment (cases
   * verrouillées). Rien n'est enregistré avant le 1er enregistrement du suivi
   * ou un changement de case : ce n'est qu'une valeur par défaut.
   */
  proposerReglagesDuPlan(): void {
    const op = this.operation();
    const planId = this.planId();
    if (!op || planId == null || this.reglagesDemandes || this.saisieBloquee()) return;
    if (op.reglages_suivi_definis !== false) return;
    const annees = [...(op.operation_annees ?? []), ...(op.operation_annee_globale ? [op.operation_annee_globale] : [])];
    if (annees.some(oa => hasSaisieRealisation(oa))) return;
    this.reglagesDemandes = true;
    this.enjeuService.getSuiviDefaults(planId).subscribe({
      next: d => {
        if (d.source_operation_id == null) return;
        const courant = this.operation();
        if (!courant) return;
        const proposes = {
          declinaison_par_type_cout_realise:
            this.declinaisonVerrouillee() || !!d.declinaison_par_type_cout_realise,
          declinaison_par_poste_realise:
            this.declinaisonPosteVerrouillee() || !!d.declinaison_par_poste_realise,
        };
        this.reglagesProposes.set(proposes);
        this.operation.set({ ...courant, ...proposes });
        this.hydrateRhArray(this.currentOperationAnnee());
      },
      error: () => { /* défaut de la programmation */ },
    });
  }

  /** #761 — enregistre les réglages proposés (1er enregistrement du suivi). */
  persisterReglagesProposes(): Observable<unknown> {
    const proposes = this.reglagesProposes();
    const op = this.operation();
    if (!proposes || !op) return of(null);
    // #859 — vidés seulement une fois enregistrés : si l'appel échoue, le
    // second essai les enregistre encore (ils l'étaient avant l'appel).
    return this.enjeuService.setSuiviReglages(op.id_operation, proposes).pipe(
      tap(() => this.reglagesProposes.set(null)),
    );
  }

  /** Enregistre un réglage du suivi (valable pour toutes les années de l'action). */
  setReglage(
    champ: 'declinaison_par_type_cout_realise' | 'cout_salarial_auto_realise'
      | 'declinaison_par_poste_realise',
    valeur: boolean,
  ): void {
    const op = this.operation();
    if (!op) return;
    this.isSavingReglages.set(true);
    // #761 — la proposition de l'autre case est enregistrée en même temps.
    const proposes = this.reglagesProposes();
    this.enjeuService.setSuiviReglages(op.id_operation, { ...(proposes ?? {}), [champ]: valeur }).subscribe({
      next: r => {
        this.isSavingReglages.set(false);
        this.reglagesProposes.set(null);
        this.operation.set({
          ...op,
          declinaison_par_type_cout_realise: r.declinaison_par_type_cout_realise,
          cout_salarial_auto_realise: r.cout_salarial_auto_realise,
          declinaison_par_poste_realise: r.declinaison_par_poste_realise,
        });
        // #760 — les lignes du temps réalisé changent (postes ↔ total / organismes).
        if (champ === 'declinaison_par_poste_realise') {
          this.hydrateRhArray(this.currentOperationAnnee());
        }
      },
      error: () => {
        this.isSavingReglages.set(false);
        this.snack.open(
          this.translate.instant('plans.suivis.saisie.reglages.error'),
          this.translate.instant('common.actions.close'), { duration: 5000 },
        );
      },
    });
  }

  /** #735 — fonctionnement / investissement séparés seulement si le mode les ventile. */
  showInvest(): boolean {
    return hasTypeBudget(this.operation()?.ventilation_mode);
  }

  /** Mode supporté par le MVP : pas de ventilation par organisme (#600 inclus). */
  isOrgVentilation = computed(() => {
    const mode = this.ventilationMode();
    return mode === 'by_org' || mode === 'by_org_type' || mode === 'by_org_type_poste';
  });

  /** Affiche la décomposition fonctionnement/investissement (enveloppes saisies). */
  isByType = computed(() => this.ventilationMode() === 'by_type');

  /**
   * #624 — « par type de budget + type de poste » : même détail des coûts que
   * la ventilation maximale (salarial calculé, stage, prestataire, autres,
   * séparés fonctionnement / investissement), mais SANS organisme.
   */
  isGlobalDetailVentilation = computed(() => this.ventilationMode() === 'by_type_poste');

  /**
   * #608 — ventilation maximale : le tableau de réalisation détaille les coûts
   * (salarial auto + prestataire + autres) par organisme et par type de budget.
   */
  isMaxVentilation = computed(() => this.ventilationMode() === 'by_org_type_poste');

  // ---- #608 — coûts salariaux RÉALISÉS calculés (jours réalisés × coût jour) --

  /**
   * Coût salarial réalisé d'un organisme pour une année et une catégorie de
   * dépense (fonctionnement / investissement). Pour l'année active, on lit les
   * lignes RH en cours d'édition (form) ; pour les autres années, les lignes
   * réalisées enregistrées côté serveur.
   */
  realCoutSalarial(year: number, orgId: number, categorie: 'fonctionnement' | 'investissement'): number {
    // #722 — coût salarial saisi : c'est le montant réalisé saisi qui fait foi.
    if (!this.salaireCalcule()) {
      const champ = categorie === 'investissement' ? 'cout_salarial_invest_realise' : 'cout_salarial_realise';
      if (year === this.selectedYear()) {
        const grp = this.organismesFA.controls.find(c => c.get('id_organisme')?.value === orgId);
        return Number(grp?.get(champ)?.value) || 0;
      }
      return Number((this.getOaoForYearOrg(year, orgId)?.realisation as any)?.[champ]) || 0;
    }
    const posteById = (id: number | null | undefined) =>
      id == null ? undefined : this.postes().find(p => p.id_poste === id);

    if (year === this.selectedYear()) {
      let total = 0;
      for (const c of this.rhLignesFA.controls) {
        const poste = posteById(c.get('id_poste')?.value);
        if (!poste || poste.id_organisme !== orgId) continue;
        if ((c.get('categorie_depense')?.value ?? 'fonctionnement') !== categorie) continue;
        total += (Number(c.get('jours')?.value) || 0) * (Number(poste.cout_jour ?? 0) || 0);
      }
      return total;
    }

    const oa = this.getOaForYear(year);
    let total = 0;
    for (const r of oa?.realisation?.rh_lignes ?? []) {
      const poste = posteById(r.id_poste);
      if (!poste || poste.id_organisme !== orgId) continue;
      if ((r.categorie_depense ?? 'fonctionnement') !== categorie) continue;
      total += (Number(r.jours) || 0) * (Number(poste.cout_jour ?? 0) || 0);
    }
    return total;
  }

  /** Valeur d'un champ coût réalisé d'un organisme pour une année (form si active, sinon serveur). */
  private realOrgCost(year: number, orgId: number, field:
    'cout_stage_realise' | 'cout_prestataire_realise' | 'autre_cout_realise'
    | 'cout_prestataire_invest_realise' | 'autre_cout_invest_realise'): number {
    if (year === this.selectedYear()) {
      const grp = this.organismesFA.controls.find(c => c.get('id_organisme')?.value === orgId);
      return Number(grp?.get(field)?.value) || 0;
    }
    const oao = this.getOaoForYearOrg(year, orgId);
    return Number((oao?.realisation as any)?.[field]) || 0;
  }

  /** Total fonctionnement réalisé d'un organisme/année (salarial + stage + prestataire + autres). */
  realOrgFonctTotal(year: number, orgId: number): number {
    return this.realCoutSalarial(year, orgId, 'fonctionnement')
      + this.realOrgCost(year, orgId, 'cout_stage_realise')
      + this.realOrgCost(year, orgId, 'cout_prestataire_realise')
      + this.realOrgCost(year, orgId, 'autre_cout_realise');
  }

  /** Total investissement réalisé d'un organisme/année. */
  realOrgInvestTotal(year: number, orgId: number): number {
    return this.realCoutSalarial(year, orgId, 'investissement')
      + this.realOrgCost(year, orgId, 'cout_prestataire_invest_realise')
      + this.realOrgCost(year, orgId, 'autre_cout_invest_realise');
  }

  /** Budget total réalisé d'un organisme/année (fonct + invest). */
  realOrgTotal(year: number, orgId: number): number {
    return this.realOrgFonctTotal(year, orgId) + this.realOrgInvestTotal(year, orgId);
  }

  /** Cumuls inter-organismes réalisés (mode ventilation maximale). */
  realYearFonctTotal(year: number): number {
    return this.organismesList().reduce((s, o) => s + this.realOrgFonctTotal(year, o.id_organisme), 0);
  }
  realYearInvestTotal(year: number): number {
    return this.organismesList().reduce((s, o) => s + this.realOrgInvestTotal(year, o.id_organisme), 0);
  }
  realYearTotal(year: number): number {
    return this.realYearFonctTotal(year) + this.realYearInvestTotal(year);
  }

  // ---- #614 — mêmes coûts, côté PRÉVISIONNEL, pour comparer prévu / réalisé --

  /**
   * Coût jour + organisme d'une ligne RH prévisionnelle. Le serializer porte
   * déjà `poste_cout_jour` / `poste_id_organisme` sur la ligne ; on retombe sur
   * les postes du plan si l'API ne les a pas dénormalisés.
   */
  private rhPosteInfo(ligne: OperationRHLigne): { orgId: number | null; coutJour: number } {
    const poste = ligne.id_poste == null
      ? undefined
      : this.postes().find(p => p.id_poste === ligne.id_poste);
    return {
      orgId: ligne.poste_id_organisme ?? poste?.id_organisme ?? ligne.id_organisme ?? null,
      coutJour: Number(ligne.poste_cout_jour ?? poste?.cout_jour ?? 0) || 0,
    };
  }

  /**
   * #600 (retour 08/2026) — le coût salarial n'est CALCULÉ que dans les modes
   * « + type de poste » ; partout ailleurs il est saisi. Même règle que la
   * fiche action (`shared/utils/operation-budget`), pour que le suivi affiche
   * exactement les mêmes montants.
   */
  salaireCalcule(): boolean {
    // #741 — réglage du SUIVI : le coût jour réel diffère souvent du prévu.
    const op = this.operation();
    return op ? salaryIsComputedReal(op) : true;
  }

  /** Coût salarial PRÉVU calculé ou saisi (réglage de la programmation). */
  salaireCalculePrev(): boolean {
    const op = this.operation();
    return salaryIsComputed(
      op?.declinaison_par_type_cout !== false, !!op && tempsParPoste(op),
      op?.cout_salarial_auto !== false,
    );
  }

  /**
   * Coût salarial PRÉVISIONNEL d'un organisme pour une année et une catégorie
   * de dépense — calculé depuis les lignes RH prévues (jours × coût jour), comme
   * son pendant réalisé `realCoutSalarial`.
   */
  prevCoutSalarial(year: number, orgId: number, categorie: 'fonctionnement' | 'investissement'): number {
    // #600 — coût salarial saisi (et non calculé) : c'est le montant porté par
    // l'organisme qui fait foi, pas les jours × coût jour.
    if (!this.salaireCalculePrev()) {
      const oao = this.getOaoForYearOrg(year, orgId) as any;
      const champ = categorie === 'investissement' ? 'cout_salarial_invest' : 'cout_salarial';
      return Number(oao?.[champ]) || 0;
    }
    let total = 0;
    for (const l of this.getOaForYear(year)?.rh_lignes ?? []) {
      const { orgId: lineOrg, coutJour } = this.rhPosteInfo(l);
      if (lineOrg !== orgId) continue;
      if ((l.categorie_depense ?? 'fonctionnement') !== categorie) continue;
      total += (Number(l.jours) || 0) * coutJour;
    }
    return total;
  }

  /** Valeur d'un coût PRÉVISIONNEL saisi sur l'organisme/année (0 si absent). */
  private prevOrgCost(year: number, orgId: number, field:
    'cout_stage' | 'cout_prestataire' | 'autre_cout'
    | 'cout_prestataire_invest' | 'autre_cout_invest'): number {
    const oao = this.getOaoForYearOrg(year, orgId);
    return Number((oao as any)?.[field]) || 0;
  }

  /** Total fonctionnement prévu d'un organisme/année (salarial + stage + prestataire + autres). */
  prevOrgFonctTotal(year: number, orgId: number): number {
    // #741 — prévu non détaillé : son enveloppe (le réalisé, lui, l'est).
    if (!this.prevDetail()) return Number(this.getOaoForYearOrg(year, orgId)?.budget_fonctionnement) || 0;
    return this.prevCoutSalarial(year, orgId, 'fonctionnement')
      + this.prevOrgCost(year, orgId, 'cout_stage')
      + this.prevOrgCost(year, orgId, 'cout_prestataire')
      + this.prevOrgCost(year, orgId, 'autre_cout');
  }

  /** Total investissement prévu d'un organisme/année. */
  prevOrgInvestTotal(year: number, orgId: number): number {
    if (!this.prevDetail()) return Number(this.getOaoForYearOrg(year, orgId)?.budget_investissement) || 0;
    return this.prevCoutSalarial(year, orgId, 'investissement')
      + this.prevOrgCost(year, orgId, 'cout_prestataire_invest')
      + this.prevOrgCost(year, orgId, 'autre_cout_invest');
  }

  /** Budget total prévu d'un organisme/année (fonct + invest). */
  prevOrgTotal(year: number, orgId: number): number {
    return this.prevOrgFonctTotal(year, orgId) + this.prevOrgInvestTotal(year, orgId);
  }

  /** Cumuls inter-organismes prévus (mode ventilation maximale). */
  prevYearFonctTotal(year: number): number {
    return this.organismesList().reduce((s, o) => s + this.prevOrgFonctTotal(year, o.id_organisme), 0);
  }
  prevYearInvestTotal(year: number): number {
    return this.organismesList().reduce((s, o) => s + this.prevOrgInvestTotal(year, o.id_organisme), 0);
  }
  prevYearTotal(year: number): number {
    return this.prevYearFonctTotal(year) + this.prevYearInvestTotal(year);
  }

  // ---- #624 — mêmes coûts, mais GLOBAUX (mode « type de budget + poste ») ----

  /**
   * Coût salarial d'une année et d'une catégorie, toutes cibles confondues.
   * Pendant « sans organisme » de `realCoutSalarial` / `prevCoutSalarial`.
   */
  realGlobalCoutSalarial(year: number, categorie: 'fonctionnement' | 'investissement'): number {
    // #722 — coût salarial saisi : montant réalisé porté par l'année.
    if (!this.salaireCalcule()) {
      const champ = categorie === 'investissement' ? 'cout_salarial_invest_realise' : 'cout_salarial_realise';
      if (year === this.selectedYear()) return Number(this.form.get(champ)?.value) || 0;
      return Number((this.getOaForYear(year)?.realisation as any)?.[champ]) || 0;
    }
    const coutJourOf = (id: number | null | undefined) =>
      Number(this.postes().find(p => p.id_poste === id)?.cout_jour ?? 0) || 0;

    if (year === this.selectedYear()) {
      let total = 0;
      for (const c of this.rhLignesFA.controls) {
        if ((c.get('categorie_depense')?.value ?? 'fonctionnement') !== categorie) continue;
        total += (Number(c.get('jours')?.value) || 0) * coutJourOf(c.get('id_poste')?.value);
      }
      return total;
    }

    let total = 0;
    for (const r of this.getOaForYear(year)?.realisation?.rh_lignes ?? []) {
      if ((r.categorie_depense ?? 'fonctionnement') !== categorie) continue;
      total += (Number(r.jours) || 0) * coutJourOf(r.id_poste);
    }
    return total;
  }

  prevGlobalCoutSalarial(year: number, categorie: 'fonctionnement' | 'investissement'): number {
    // #600 — coût salarial saisi : montant porté par l'année (mode sans organisme).
    if (!this.salaireCalculePrev()) {
      const oa = this.getOaForYear(year) as any;
      const champ = categorie === 'investissement' ? 'cout_salarial_invest' : 'cout_salarial';
      return Number(oa?.[champ]) || 0;
    }
    let total = 0;
    for (const l of this.getOaForYear(year)?.rh_lignes ?? []) {
      if ((l.categorie_depense ?? 'fonctionnement') !== categorie) continue;
      total += (Number(l.jours) || 0) * this.rhPosteInfo(l).coutJour;
    }
    return total;
  }

  /** Coût réalisé saisi au niveau de l'année (form si année active, sinon serveur). */
  private realGlobalCost(year: number, field:
    'cout_stage_realise' | 'cout_prestataire_realise' | 'autre_cout_realise'
    | 'cout_prestataire_invest_realise' | 'autre_cout_invest_realise'): number {
    if (year === this.selectedYear()) {
      return Number(this.form.get(field)?.value) || 0;
    }
    return Number((this.getOaForYear(year)?.realisation as any)?.[field]) || 0;
  }

  /** Coût prévisionnel saisi au niveau de l'année. */
  private prevGlobalCost(year: number, field:
    'cout_stage' | 'cout_prestataire' | 'autre_cout'
    | 'cout_prestataire_invest' | 'autre_cout_invest'): number {
    return Number((this.getOaForYear(year) as any)?.[field]) || 0;
  }

  realGlobalFonctTotal(year: number): number {
    return this.realGlobalCoutSalarial(year, 'fonctionnement')
      + this.realGlobalCost(year, 'cout_stage_realise')
      + this.realGlobalCost(year, 'cout_prestataire_realise')
      + this.realGlobalCost(year, 'autre_cout_realise');
  }

  realGlobalInvestTotal(year: number): number {
    return this.realGlobalCoutSalarial(year, 'investissement')
      + this.realGlobalCost(year, 'cout_prestataire_invest_realise')
      + this.realGlobalCost(year, 'autre_cout_invest_realise');
  }

  realGlobalTotal(year: number): number {
    return this.realGlobalFonctTotal(year) + this.realGlobalInvestTotal(year);
  }

  prevGlobalFonctTotal(year: number): number {
    // #741 — prévu non détaillé : ses totaux (enveloppe, ou budget direct).
    if (!this.prevDetail()) return this.prevEnveloppe(year).fonct;
    return this.prevGlobalCoutSalarial(year, 'fonctionnement')
      + this.prevGlobalCost(year, 'cout_stage')
      + this.prevGlobalCost(year, 'cout_prestataire')
      + this.prevGlobalCost(year, 'autre_cout');
  }

  prevGlobalInvestTotal(year: number): number {
    if (!this.prevDetail()) return this.prevEnveloppe(year).invest;
    return this.prevGlobalCoutSalarial(year, 'investissement')
      + this.prevGlobalCost(year, 'cout_prestataire_invest')
      + this.prevGlobalCost(year, 'autre_cout_invest');
  }

  prevGlobalTotal(year: number): number {
    return this.prevGlobalFonctTotal(year) + this.prevGlobalInvestTotal(year);
  }

  /** #741 — totaux prévus d'une année dont la programmation n'est pas détaillée. */
  private prevEnveloppe(year: number): { fonct: number; invest: number } {
    const op = this.operation();
    const oa = this.getOaForYear(year);
    if (!op || !oa) return { fonct: 0, invest: 0 };
    const b = yearBudgetPrev(op, oa);
    return { fonct: b.fonctionnement ?? b.total ?? 0, invest: b.investissement ?? 0 };
  }

  /** Valeur brute d'un coût prévisionnel de l'année (pour l'affichage direct). */
  planCost(year: number, field:
    'cout_stage' | 'cout_prestataire' | 'autre_cout'
    | 'cout_prestataire_invest' | 'autre_cout_invest'): number | null {
    const v = (this.getOaForYear(year) as any)?.[field];
    return v == null ? null : Number(v);
  }

  /** Valeur brute d'un coût réalisé enregistré (années non actives). */
  realCostValue(year: number, field:
    'cout_stage_realise' | 'cout_prestataire_realise' | 'autre_cout_realise'
    | 'cout_prestataire_invest_realise' | 'autre_cout_invest_realise'): number | null {
    const v = (this.getOaForYear(year)?.realisation as any)?.[field];
    return v == null ? null : Number(v);
  }

  /** Commentaire « autre coût » réalisé enregistré (années non actives). */
  realCostComment(year: number, field:
    'autre_cout_commentaire_realise' | 'autre_cout_invest_commentaire_realise'): string {
    return (this.getOaForYear(year)?.realisation as any)?.[field] || '';
  }

  /**
   * Années affichées en onglets. #418 — on couvre toute la plage du PLAN (et non
   * la seule plage de l'action), afin de permettre la saisie d'un suivi sur une
   * année où l'action n'était pas programmée (« réalisée non prévue »). Repli sur
   * la plage de l'action si la plage du plan est inconnue. L'année sélectionnée
   * (depuis l'URL) est toujours incluse par sécurité.
   */
  years = computed<number[]>(() => {
    const op = this.operation();
    let start = this.planYearStart();
    let end = this.planYearEnd();
    if (start == null || end == null) {
      // Repli : plage de l'action
      start = op?.annee_min ?? null;
      end = op?.annee_max ?? null;
    }
    const set = new Set<number>();
    if (start != null && end != null) {
      for (let y = start; y <= end; y++) set.add(y);
    }
    // Inclure l'année ciblée par l'URL même si hors plage connue.
    const sel = this.selectedYear();
    if (sel) set.add(sel);
    return [...set].sort((a, b) => a - b);
  });

  /** Programmation de l'année active (prévisionnel). */
  currentOperationAnnee = computed<OperationAnnee | null>(() => {
    const op = this.operation();
    const year = this.selectedYear();
    return op?.operation_annees?.find(oa => oa.annee === year) ?? null;
  });

  /** #699 — Vrai si un suivi a été saisi pour l'année active (réalisation
   *  annuelle ou ventilation par organisme) : conditionne « Effacer la saisie ». */
  hasSaisieForYear = computed<boolean>(() => hasSaisieRealisation(this.currentOperationAnnee()));

  /** Emprise prévue (operation.geom). Affichée en arrière-plan/repère. */
  plannedGeom = computed<any>(() => this.operation()?.geom_geojson ?? null);

  /**
   * Emprise réalisée à afficher/éditer : priorité aux modifications locales
   * (`pendingGeomRealisee`), sinon valeur du serveur pour l'année active.
   */
  realisedGeom = computed<any>(() => {
    const pending = this.pendingGeomRealisee();
    if (pending !== undefined) return pending;
    return this.currentOperationAnnee()?.realisation?.geom_realisee ?? null;
  });

  // (Plus de FeatureCollection : on partage le même composant
  // `app-leaflet-map-edit` entre lecture et écriture, ce qui permet
  // d'utiliser `backgroundGeometry` pour l'emprise prévue dans les deux
  // modes — pas besoin d'aplatir en FeatureCollection.)

  /** Capture les modifications de l'éditeur d'emprise. */
  onGeomRealiseeChange(geom: any): void {
    this.pendingGeomRealisee.set(geom);
  }

  /** Vrai s'il existe une emprise prévue (emprise de l'action) à copier (#434). */
  hasPlannedGeom = computed<boolean>(() => this.plannedGeom() != null);

  /**
   * #511 — Instantané de l'état de l'emprise réalisée juste AVANT une copie de
   * l'emprise prévue, pour pouvoir revenir en arrière si on s'est trompé.
   * `null` = aucune copie annulable en cours.
   */
  private empriseSnapshot = signal<{ geom: any | undefined; editing: boolean } | null>(null);

  /** Vrai si une copie de l'emprise prévue peut être annulée (#511). */
  canUndoCopyEmprise = computed<boolean>(() => this.empriseSnapshot() != null);

  /**
   * #434 — Copie l'emprise prévue (emprise de l'action) comme emprise réalisée
   * et bascule en mode édition pour pouvoir l'ajuster. La carte se recharge via
   * le binding `[geometry]="realisedGeom()"` (qui lit `pendingGeomRealisee`).
   * #511 — Mémorise l'état précédent pour permettre un retour en arrière.
   */
  copyPlannedEmprise(): void {
    const planned = this.plannedGeom();
    if (planned == null) return;
    // Mémoriser l'état courant avant écrasement (pour l'annulation #511).
    this.empriseSnapshot.set({
      geom: this.pendingGeomRealisee(),
      editing: this.isEditingGeom(),
    });
    // Clone pour éviter de partager la référence avec l'emprise prévue affichée
    // en arrière-plan.
    this.pendingGeomRealisee.set(structuredClone(planned));
    this.isEditingGeom.set(true);
  }

  /**
   * #511 — Annule la dernière copie de l'emprise prévue et restaure l'emprise
   * réalisée telle qu'elle était avant la copie.
   */
  undoCopyPlannedEmprise(): void {
    const snapshot = this.empriseSnapshot();
    if (snapshot == null) return;
    this.pendingGeomRealisee.set(snapshot.geom);
    this.isEditingGeom.set(snapshot.editing);
    this.empriseSnapshot.set(null);
  }

  /** Retourne l'OperationAnnee pour une année donnée (ou null). */
  getOaForYear(year: number): OperationAnnee | null {
    return this.operation()?.operation_annees?.find(oa => oa.annee === year) ?? null;
  }

  /** #418 — vrai si l'action était PROGRAMMÉE cette année (périodicité prévue).
   *  Sert à distinguer visuellement les onglets « prévu » / « non prévu ». */
  isYearPlanned(year: number): boolean {
    return !!this.getOaForYear(year)?.periodicite;
  }

  /** Liste des organismes ventilés pour le mode by_org/by_org_type (déduplication entre années). */
  organismesList = computed<{ id_organisme: number; nom: string }[]>(() => {
    if (!this.isOrgVentilation()) return [];
    const seen = new Map<number, string>();
    for (const oa of this.orgSources()) {
      for (const oao of oa.organismes || []) {
        if (!seen.has(oao.id_organisme)) {
          seen.set(oao.id_organisme, oao.organisme_nom || `Org #${oao.id_organisme}`);
        }
      }
    }
    return [...seen.entries()].map(([id_organisme, nom]) => ({ id_organisme, nom }));
  });

  /** Retourne l'OperationAnneeOrganisme pour un (year, organisme_id). */
  getOaoForYearOrg(year: number, orgId: number) {
    const oa = this.getOaForYear(year);
    return oa?.organismes?.find(o => o.id_organisme === orgId) ?? null;
  }

  // -------- Icônes statut programmation (mêmes que plan-suivi-actions) --------
  private readonly actionIconMap: Record<ActionStatus, string> = {
    'planned': 'assets/images/icons/prevu.png',
    'planned-realized': 'assets/images/icons/prevu-realise.png',
    'planned-partial': 'assets/images/icons/prevu-partiellement-realise.png',
    'realized-unplanned': 'assets/images/icons/realise.png',
    'partial-unplanned': 'assets/images/icons/partiellement-realise.png',
  };

  /** Statut d'une cellule (operation, année). Utilise les mêmes règles que plan-suivi-actions. */
  getCellStatus(oa: OperationAnnee | null): ActionStatus | null {
    if (!oa) return null;
    const prevu = !!oa.periodicite;
    const niveau = oa.realisation?.niveau_realisation_mnemonique ?? null;
    const realiseTotal = niveau === 'TERMINE';
    const realisePartiel = niveau === 'PARTIEL';
    if (prevu) {
      if (realiseTotal) return 'planned-realized';
      if (realisePartiel) return 'planned-partial';
      return 'planned';
    }
    if (realiseTotal) return 'realized-unplanned';
    if (realisePartiel) return 'partial-unplanned';
    return null;
  }

  /** URL de l'icône pour un statut donné (ou chaîne vide si null). */
  getCellIcon(oa: OperationAnnee | null): string {
    const st = this.getCellStatus(oa);
    return st ? this.actionIconMap[st] : '';
  }

  /** Helper d'affichage pour les cellules numériques (€/jours). */
  formatNumber(value: any, suffix: string = ''): string {
    if (value === null || value === undefined || value === '') return '—';
    const num = typeof value === 'number' ? value : parseFloat(value);
    if (isNaN(num)) return '—';
    return new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 }).format(num) + suffix;
  }

  /** Totaux ventilés par année — pour ligne TOTAL en mode by_org/by_org_type. */
  getTotalForYear(year: number, key: 'prev_fonct' | 'prev_invest' | 'prev_etp'
                                  | 'real_fonct' | 'real_invest' | 'real_etp'): number {
    const oa = this.getOaForYear(year);
    if (!oa) return 0;
    let sum = 0;
    for (const oao of oa.organismes || []) {
      switch (key) {
        case 'prev_fonct':  sum += Number(oao.budget_fonctionnement || 0); break;
        case 'prev_invest': sum += Number(oao.budget_investissement || 0); break;
        case 'prev_etp':    sum += Number(oao.etp || 0); break;
        case 'real_fonct':  sum += Number(oao.realisation?.budget_fonctionnement_realise || 0); break;
        case 'real_invest': sum += Number(oao.realisation?.budget_investissement_realise || 0); break;
        case 'real_etp':    sum += Number(oao.realisation?.etp_realise || 0); break;
      }
    }
    return sum;
  }

  ngOnInit(): void {
    // #356 — fragment d'URL (ex. depuis la page globale d'action) pour scroller
    // automatiquement vers une section (les indicateurs de réponse, en bas).
    this.requestedFragment = this.route.snapshot.fragment;

    this.route.paramMap.subscribe(params => {
      const slug = params.get('slug');
      const opId = params.get('operation_id');
      const annee = params.get('annee');

      this.planSlug.set(slug);
      if (opId) this.operationId.set(Number(opId));
      if (annee) this.selectedYear.set(Number(annee));

      this.loadData();
    });
  }

  /** Fragment cible (#indicateurs-reponse) à scroller une fois la page chargée. */
  private requestedFragment: string | null = null;

  /** Scrolle vers le fragment demandé (une seule fois), après rendu de la section. */
  private scrollToRequestedFragment(): void {
    const frag = this.requestedFragment;
    if (!frag) return;
    this.requestedFragment = null;
    setTimeout(() => {
      document.getElementById(frag)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 400);
  }

  private loadData(): void {
    const slug = this.planSlug();
    const opId = this.operationId();
    if (!slug || !opId) return;

    this.isLoading.set(true);
    this.errorMessage.set(null);
    this.editionDemandee.set(false);
    this.reglagesProposes.set(null);
    this.reglagesDemandes = false;
    // #794 — l'action et la planification ajustée arrivent séparément.
    this.ajustements = null;
    this.actionChargee = false;
    this.operationPg.set(null);
    this.niveauReportePropose.set(false);

    // Plan (pour breadcrumb + sidebar) — slug → plan via AdminService
    // Brouillon d'une nouvelle version : suivi de la version en vigueur, en lecture.
    chargerPlansDuSuivi(this.adminService, slug).subscribe({
      next: ({ page, plan, enVigueur }) => {
        this.suiteSuivi.set(plan.suivi_poursuivi_dans ?? null);  // #803
        this.suiviEnVigueur.set(enVigueur);
        this.planId.set(plan.id_pg);
        this.planNom.set(page.nom);
        this.planStatut.set(plan.statut ?? null);
        this.lectureSeule.set(plan.peut_saisir_suivis === false || !!enVigueur);
        this.peutExporter.set(plan.peut_exporter === true);
        this.planYearStart.set(plan.annee_debut ?? null);
        this.planYearEnd.set(planEndYear(plan));  // #672
        this.proposerReglagesDuPlan();  // #761
        // #560 — postes du PG, pour la saisie / ré-attribution du RH réalisé.
        this.rhService.getPostesByPlan(plan.id_pg).subscribe(
          (list) => this.postes.set(list),
        );
        // #790 — financeurs du plan (ajout d'un financeur non prévu).
        this.rhService.getFinanceursByPlan(plan.id_pg).subscribe({
          next: (list) => this.financeursPlan.set(list),
          error: () => this.financeursPlan.set([]),
        });
        // #794 — planification annuelle ajustée.
        this.planificationService.ajustements(plan.id_pg).subscribe({
          next: (r) => this.recevoirAjustements(ranger(r.ajustements)),
          error: () => this.recevoirAjustements(new Map()),
        });
        this.applyReadOnlyLock();
      },
      error: (err) => {
        this.errorMessage.set(this.translate.instant('plans.suivis.saisie.errors.planNotFound'));
        this.isLoading.set(false);
      },
    });

    // Nomenclature niveaux de réalisation
    this.adminService.getNomenclaturesByType('NIVEAU_REALISATION').subscribe({
      next: (list) => {
        this.niveaux.set(list);
        if (this.operation()) this.proposerNiveauReporte();  // #794
      },
      error: () => this.niveaux.set([]),
    });

    // Opération + sa programmation annuelle et ses réalisations
    this.enjeuService.getOperation(opId).subscribe({
      next: (op) => {
        this.operationPg.set(op);
        this.operation.set(op);
        this.actionChargee = true;
        this.afficherQuandPret();
      },
      error: () => {
        this.errorMessage.set(this.translate.instant('plans.suivis.saisie.errors.operationNotFound'));
        this.isLoading.set(false);
      },
    });
  }

  private recevoirAjustements(ajustements: AjustementsParAction): void {
    this.ajustements = ajustements;
    this.afficherQuandPret();
  }

  /**
   * #794 — L'action ET sa planification ajustée sont là : le formulaire se
   * remplit sur le prévu ajusté (une seule fois, pour ne rien écraser).
   */
  private afficherQuandPret(): void {
    const pg = this.operationPg();
    if (!pg || !this.actionChargee || this.ajustements === null) return;
    this.actionChargee = false;
    const op = operationAjustee(pg, this.ajustements);
    this.operation.set(op);
    this.loadMesuresForMetriques(op);
    this.hydrateFormFromCurrentYear();
    this.proposerReglagesDuPlan();  // #761
    this.isLoading.set(false);
    this.scrollToRequestedFragment();
  }

  /**
   * #794 — Année reportée par la planification annuelle et pas encore suivie :
   * le niveau « Reporté » est proposé (modifiable, enregistré avec le suivi).
   */
  private proposerNiveauReporte(): void {
    const ajust = this.ajustementAnnee();
    const oa = this.currentOperationAnnee();
    const reporte = this.niveaux().find(n => n.mnemonique === 'REPORTE');
    const propose = !!ajust && ajust.statut === 'reportee' && !oa?.realisation && !!reporte;
    this.niveauReportePropose.set(propose);
    if (propose && !this.form.get('id_niveau_realisation')?.value) {
      this.form.patchValue({ id_niveau_realisation: reporte!.id_nomenclature });
    }
  }

  /**
   * #542 — Métriques des seuls indicateurs de RÉPONSE de l'action. La page de
   * saisie du suivi ne concerne que les indicateurs de réponse ; sans ce filtre,
   * toutes les métriques d'état/pression liées à l'action remontaient aussi dans
   * la section « Indicateurs de réponse ». Miroir de `action-global`.
   */
  private responseMetriques(op: Operation): any[] {
    return (op.metriques || []).filter(
      (m: any) => (m.indicateur_type || '').toString().toUpperCase() === 'REPONSE',
    );
  }

  /** Charge les Mesures existantes pour chaque métrique de l'opération. */
  private loadMesuresForMetriques(op: Operation): void {
    this.mesuresByMetrique.clear();
    const metriques = this.responseMetriques(op);
    if (!metriques.length) {
      this.hydrateIndicateursArray();
      return;
    }
    // #859 — `finalize` (et non `complete`, jamais appelé après une erreur) :
    // un chargement en échec ne laisse plus la section vide sans message.
    let remaining = metriques.length;
    let echec = false;
    for (const m of metriques) {
      this.enjeuService.getMesuresByMetrique(m.id_metrique).pipe(
        finalize(() => {
          if (--remaining > 0) return;
          this.hydrateIndicateursArray();
          if (echec) {
            this.snack.open(
              this.translate.instant('plans.suivis.saisie.errors.mesuresLoadFailed'),
              this.translate.instant('common.actions.close'),
              { duration: 8000 },
            );
          }
        }),
      ).subscribe({
        next: (list) => this.mesuresByMetrique.set(m.id_metrique, list),
        error: () => {
          echec = true;
          this.mesuresByMetrique.set(m.id_metrique, []);
        },
      });
    }
  }

  /**
   * Mesure retenue pour une année : la PLUS RÉCENTE (date_mesure, puis date_ajout).
   * Une métrique peut avoir plusieurs mesures la même année ; on choisit
   * déterministiquement la dernière, pour être cohérent avec la page globale
   * de l'action et la page globale de l'indicateur.
   */
  private latestMesureForYear(mesures: Mesure[], year: number): Mesure | undefined {
    return mesures
      .filter(mm => anneeDe(mm.date_mesure) === year)
      .sort((a, b) => {
        const da = new Date(a.date_mesure!).getTime();
        const db = new Date(b.date_mesure!).getTime();
        if (db !== da) return db - da;
        return new Date(b.date_ajout ?? 0).getTime() - new Date(a.date_ajout ?? 0).getTime();
      })[0];
  }

  /** Reconstruit le FormArray des indicateurs depuis les métriques liées. */
  private hydrateIndicateursArray(): void {
    const fa = this.indicateursFA;
    while (fa.length) fa.removeAt(0);

    const op = this.operation();
    const year = this.selectedYear();
    if (!op?.metriques?.length) return;

    // #542 — n'hydrater que les métriques des indicateurs de réponse.
    for (const met of this.responseMetriques(op)) {
      const mesures = this.mesuresByMetrique.get(met.id_metrique) ?? [];
      const existing = this.latestMesureForYear(mesures, year);

      const grp = this.fb.group({
        id_metrique: [met.id_metrique],
        nom_metrique: [met.nom_metrique],
        indicateur_nom: [met.indicateur_nom],
        // « Valeur cible » stockée dans etat_reference côté Metrique
        // (cf. operation-form, accordéon « Indicateur(s) de réponse »).
        valeur_cible: [met.etat_reference ?? ''],
        id_mesure: [existing?.id_mesure ?? null],
        valeur: [existing?.valeur ?? ''],
        // #452/#464/#465 — métadonnées de format/grille pour une saisie type-aware
        // (select des libellés TEXTE, valeurs CHIFFRE, input numérique NUMERIQUE).
        format_mnemo: [met.format_metrique_mnemonique ?? null],
        type_mnemo: [met.type_metrique_mnemonique ?? null],
        meta: [met],
      });
      // #247 — un contrôle par bloc complémentaire (métrique multi-blocs),
      // restauré depuis la mesure existante (valeurs_blocs indexé par position).
      const vb = existing?.valeurs_blocs || {};
      for (const b of ((met as any).score_blocks || [])) {
        (grp as FormGroup).addControl(`bloc_${b.position}`, this.fb.control(vb[String(b.position)] ?? ''));
      }
      fa.push(grp);
    }
    this.applyReadOnlyLock();
  }

  /**
   * #452/#464/#465 — Mode de saisie d'un indicateur de réponse selon son format
   * (SIMPLE / GRILLE) et son type (TEXTE / CHIFFRE / NUMERIQUE) :
   *  - `text-select`   : grille TEXTE → select des libellés (#464)
   *  - `chiffre-select`: grille CHIFFRE → select des valeurs discrètes
   *  - `number`        : CHIFFRE/NUMERIQUE sans grille de libellés → input numérique (#465)
   *  - `text`          : valeur libre (comportement historique)
   */
  saisieMode(ctrl: AbstractControl): 'text-select' | 'chiffre-select' | 'number' | 'text' {
    const v = ctrl.value;
    const type = v?.type_mnemo;
    // #464/#465 — une métrique TEXTE/CHIFFRE se saisit en choisissant une des
    // options de sa grille (libellés / valeurs), qu'elle soit un indicateur de
    // réponse en grille OU une métrique d'état/pression associée. Seul le cas
    // « réponse SIMPLE » (saisie libre, sans grille) reste un champ libre.
    const isSimpleResponse = v?.format_mnemo === 'SIMPLE';
    if (!isSimpleResponse && (type === 'TEXTE' || type === 'CHIFFRE') && this.gridOptions(ctrl).length > 0) {
      return type === 'TEXTE' ? 'text-select' : 'chiffre-select';
    }
    if (type === 'CHIFFRE' || type === 'NUMERIQUE') return 'number';
    return 'text';
  }

  /** Libellés (TEXTE) ou valeurs (CHIFFRE) sélectionnables, issus de la grille
   *  de la métrique (niveaux actifs uniquement). */
  gridOptions(ctrl: AbstractControl): string[] {
    const meta: any = ctrl.value?.meta;
    if (!meta) return [];
    const inactive: number[] = Array.isArray(meta.inactive_levels) ? meta.inactive_levels : [];
    const type = ctrl.value?.type_mnemo;
    const out: string[] = [];
    for (let lvl = 1; lvl <= 5; lvl++) {
      if (inactive.includes(lvl)) continue;
      if (type === 'TEXTE') {
        const label = (meta[`score_${lvl}_label`] ?? '').toString().trim();
        if (label) out.push(label);
      } else if (type === 'CHIFFRE') {
        const val = meta[`score_${lvl}_val`];
        if (val !== null && val !== undefined) out.push(String(val));
      }
    }
    return out;
  }

  /** #452 — Vrai si l'indicateur de réponse utilise une grille de scoring : on
   *  rappelle alors la grille (5 niveaux) sous le champ de saisie. */
  isGrille(ctrl: AbstractControl): boolean {
    return ctrl.value?.format_mnemo === 'GRILLE';
  }

  /**
   * #452 — Rappel de la grille d'évaluation d'un indicateur de réponse : les 5
   * niveaux avec leur libellé/valeur/intervalle (cf. saisie d'un indicateur
   * d'état/pression). Le niveau correspondant à la valeur saisie est marqué
   * `active`. Les niveaux désactivés sont marqués `inactive`.
   */
  gridLevels(ctrl: AbstractControl): { level: number; name: string; text: string; inactive: boolean; active: boolean }[] {
    const meta: any = ctrl.value?.meta;
    return this.buildGridLevels(meta, ctrl.value?.valeur);
  }

  /** Rappel de grille (5 niveaux) pour une métrique/bloc donné + valeur saisie. */
  private buildGridLevels(meta: any, value: any): { level: number; name: string; text: string; inactive: boolean; active: boolean }[] {
    if (!meta) return [];
    const inactive: number[] = Array.isArray(meta.inactive_levels) ? meta.inactive_levels : [];
    const activeLevel = computeMetriqueScore(meta, value);
    const out: { level: number; name: string; text: string; inactive: boolean; active: boolean }[] = [];
    for (let lvl = 1; lvl <= 5; lvl++) {
      out.push({
        level: lvl,
        name: scoreLevelName(lvl),
        text: formatScoreRange(meta, lvl),
        inactive: inactive.includes(lvl),
        active: activeLevel === lvl,
      });
    }
    return out;
  }

  // #247 — Saisie multi-blocs d'un indicateur de réponse (une valeur par bloc).

  /** Vrai si la métrique de réponse a des blocs complémentaires. */
  isMultiBlock(ctrl: AbstractControl): boolean {
    return (ctrl.value?.meta?.score_blocks?.length ?? 0) > 0;
  }

  private blockLabelText(intitule?: string | null, unite?: string | null, fallback = ''): string {
    const i = (intitule ?? '').trim();
    const u = (unite ?? '').trim();
    if (!i) return fallback;
    return u ? `${i} (${u})` : i;
  }

  /** Descripteurs des champs par bloc : principal (`valeur`) + `bloc_{position}`.
   *  #247 — chaque bloc porte sa propre unité (les blocs peuvent en avoir des différentes). */
  blockInputs(ctrl: AbstractControl): { ctrl: string; label: string; unite: string; meta: any }[] {
    const meta: any = ctrl.value?.meta;
    const blocks: any[] = meta?.score_blocks || [];
    const out = [{
      ctrl: 'valeur',
      label: this.blockLabelText(meta?.bloc_intitule, meta?.unite, meta?.nom_metrique),
      unite: (meta?.unite ?? '').trim(),
      meta,
    }];
    blocks.forEach((b, idx) => {
      out.push({
        ctrl: `bloc_${b.position}`,
        label: this.blockLabelText(b.intitule, b.unite, `Bloc ${idx + 2}`),
        unite: (b.unite ?? '').trim(),
        meta: { ...b, type_metrique_mnemonique: 'NUMERIQUE' },
      });
    });
    return out;
  }

  /** Pondération de la métrique de réponse (défaut 1). */
  ponderation(ctrl: AbstractControl): number {
    const p = ctrl.value?.meta?.ponderation;
    return p == null || p === '' ? 1 : Number(p);
  }

  /** Formule ET/OU des blocs (rappel des liens) — vide si mono-bloc. */
  blockFormula(ctrl: AbstractControl): string {
    return formatBlockFormula(ctrl.value?.meta);
  }

  /** Rappel de grille d'un bloc donné (input `bloc_{position}` ou `valeur`). */
  blockGridLevels(ctrl: AbstractControl, controlName: string, meta: any) {
    return this.buildGridLevels(meta, ctrl.get(controlName)?.value);
  }

  /** Score combiné 1-5 (formule ET/OU) de la métrique multi-blocs. */
  combinedScore(ctrl: AbstractControl): number | null {
    const meta: any = ctrl.value?.meta;
    if (!meta) return null;
    const blockValues: Record<string, any> = {};
    for (const b of (meta.score_blocks || [])) {
      blockValues[String(b.position)] = ctrl.get(`bloc_${b.position}`)?.value;
    }
    return computeCombinedScore(meta, ctrl.get('valeur')?.value, blockValues);
  }

  /** Nom de badge (very-bad…very-good) du score combiné, ou null. */
  combinedScoreName(ctrl: AbstractControl): string | null {
    const s = this.combinedScore(ctrl);
    return s == null ? null : scoreLevelName(s);
  }

  /**
   * #379 — Verrou lecture seule : si le plan n'est pas validé, on désactive
   * tout le formulaire (y compris les contrôles ajoutés dynamiquement aux
   * FormArrays). À rappeler après chaque (ré)hydratation.
   * #762 — idem pour une année déjà enregistrée tant qu'on n'a pas cliqué sur
   * « Modifier » ; le formulaire est réactivé dans le cas contraire.
   */
  private applyReadOnlyLock(): void {
    if (this.formVerrouille()) {
      this.form.disable({ emitEvent: false });
    } else {
      this.form.enable({ emitEvent: false });
    }
  }

  /** #762 — repasse l'année enregistrée en saisie. */
  modifier(): void {
    if (this.saisieBloquee()) return;
    this.editionDemandee.set(true);
    this.applyReadOnlyLock();
  }

  private hydrateFormFromCurrentYear(): void {
    const oa = this.currentOperationAnnee();
    const r = oa?.realisation;
    this.form.patchValue({
      id_niveau_realisation: r?.id_niveau_realisation ?? null,
      periodicite_realisee: r?.periodicite_realisee ?? false,
      budget_realise: r?.budget_realise ?? null,
      budget_fonctionnement_realise: r?.budget_fonctionnement_realise ?? null,
      budget_investissement_realise: r?.budget_investissement_realise ?? null,
      etp_realise: r?.etp_realise ?? null,
      // #624 — détail des coûts réalisés au niveau année.
      cout_salarial_realise: r?.cout_salarial_realise ?? null,
      cout_salarial_invest_realise: r?.cout_salarial_invest_realise ?? null,
      cout_stage_realise: r?.cout_stage_realise ?? null,
      cout_prestataire_realise: r?.cout_prestataire_realise ?? null,
      autre_cout_realise: r?.autre_cout_realise ?? null,
      autre_cout_commentaire_realise: r?.autre_cout_commentaire_realise ?? '',
      cout_prestataire_invest_realise: r?.cout_prestataire_invest_realise ?? null,
      autre_cout_invest_realise: r?.autre_cout_invest_realise ?? null,
      autre_cout_invest_commentaire_realise: r?.autre_cout_invest_commentaire_realise ?? '',
      operateurs_realises: r?.operateurs_realises ?? '',
      commentaires: r?.commentaires ?? '',
    });
    this.hydrateOrganismesArray(oa);
    this.hydrateRhArray(oa);
    this.proposerNiveauReporte();  // #794
    this.hydrateFinanceurs(oa);
    this.applyReadOnlyLock();
    // #855 — le formulaire reflète l'enregistré : rien n'est modifié.
    this.form.markAsPristine();
  }

  /**
   * #560 — Reconstruit le FormArray RH de l'année active.
   *
   * On part des lignes RH **prévisionnelles** de l'année (qui était prévu, et
   * combien de jours), et on y fusionne le **réalisé** déjà saisi, apparié via
   * la FK `id_operation_annee_rh` portée par la ligne réelle. C'est ce lien —
   * et non un rapprochement sur (cible, financé) — qui permet de ré-attribuer
   * le temps au moment du suivi (« en fait c'est ce poste-là qui l'a fait »)
   * sans que le prévu et le réel se dissocient en deux lignes.
   *
   * Les lignes réelles sans lien (`id_operation_annee_rh` NULL) sont du temps
   * réalisé non prévu : elles s'ajoutent à la suite, sans référence de prévu.
   */
  private hydrateRhArray(oa: OperationAnnee | null): void {
    const fa = this.rhLignesFA;
    while (fa.length) fa.removeAt(0);

    // #759 — une seule ligne : le prévu et le réalisé de l'année, tous lots
    // confondus, rattachée à la première ligne prévue.
    if (this.rhTotalUnique()) {
      const prevus = this.isGlobale() ? [] : oa?.rh_lignes ?? [];
      const reels = oa?.realisation?.rh_lignes ?? [];
      const somme = (ls: OperationRHLigne[]) => ls.length
        ? ls.reduce((t, l) => t + (Number(l.jours) || 0), 0)
        : null;
      fa.push(this.fb.group({
        id_operation_annee_rh: [prevus[0]?.id_operation_annee_rh ?? null],
        id_poste: [null],
        id_organisme: [null],
        finance: [true],
        categorie_depense: ['fonctionnement'],
        plan_jours: [somme(prevus)],
        plan_finance: [true],
        jours: [somme(reels.filter(l => l.jours != null))],
      }));
      return;
    }
    if (!oa) return;

    const reelles = oa.realisation?.rh_lignes ?? [];
    const reelParPrevu = new Map<number, OperationRHLigne>();
    for (const r of reelles) {
      if (r.id_operation_annee_rh != null) reelParPrevu.set(r.id_operation_annee_rh, r);
    }

    // #735 — action globale : les lignes de référence sont celles de la période,
    // sans prévu annuel à rappeler.
    const globale = this.isGlobale();
    const prevus = globale ? this.globalRow()?.rh_lignes ?? [] : oa.rh_lignes ?? [];
    // #783 — suivi décliné par poste d'un temps programmé sans poste (total ou
    // par organisme) : ce prévu n'appartient à aucun poste. Il reste sur une
    // ligne de rappel, en lecture seule, et le réalisé se saisit par poste.
    const parPoste = this.computeRhMode() === 'postes';
    let rappels = 0;
    for (const prev of prevus) {
      const reel = prev.id_operation_annee_rh != null
        ? reelParPrevu.get(prev.id_operation_annee_rh)
        : undefined;
      if (parPoste && !globale && prev.id_poste == null) {
        rappels++;
        fa.push(this.fb.group({
          reference: [true],
          id_operation_annee_rh: [prev.id_operation_annee_rh ?? null],
          id_poste: [null],
          id_organisme: [prev.id_organisme ?? null],
          finance: [!!prev.finance],
          categorie_depense: [this.rhCategorie(prev) ?? this.categorieFromFinance(!!prev.finance)],
          plan_jours: [prev.jours ?? null],
          plan_finance: [!!prev.finance],
          jours: [null],
        }));
        if (reel) fa.push(this.rhReelGroup(reel, prev.id_operation_annee_rh ?? null));
        continue;
      }
      // La cible affichée est celle du réel dès qu'il existe (le suivi peut
      // l'avoir ré-attribuée) ; sinon on propose celle du prévisionnel.
      const source = reel ?? prev;
      fa.push(this.fb.group({
        id_operation_annee_rh: [prev.id_operation_annee_rh ?? null],
        id_poste: [source.id_poste ?? null],
        id_organisme: [source.id_organisme ?? null],
        finance: [!!source.finance],
        // #608 — catégorie de dépense : sert au calcul du coût salarial réalisé
        // séparé fonctionnement / investissement.
        // #615 — désormais saisissable au suivi : la valeur du RÉALISÉ prime,
        // sinon on hérite du prévisionnel (et à défaut de son financement).
        categorie_depense: [this.rhCategorie(reel) ?? this.rhCategorie(prev)
          ?? this.categorieFromFinance(!!source.finance)],
        /** Prévu (lecture seule, référence affichée). */
        plan_jours: [globale ? null : prev.jours ?? null],
        /**
         * Financement du PRÉVU, distinct de `finance` : une ré-attribution au
         * suivi (prévu = garde financé, réel = bénévole) ne doit pas
         * reclasser rétroactivement le prévisionnel dans les sous-totaux.
         */
        plan_finance: [!!prev.finance],
        /** Réalisé (éditable). */
        jours: [reel?.jours ?? null],
      }));
    }

    for (const reel of reelles) {
      if (reel.id_operation_annee_rh != null) continue;
      fa.push(this.rhReelGroup(reel, null));
    }
    // #783 — une ligne de poste à remplir sous le rappel, si aucune n'existe.
    if (rappels && fa.length === rappels) this.addRhLigne();
  }

  /** Ligne de temps réalisé sans prévu à rappeler (non prévu, ou #783). */
  private rhReelGroup(reel: OperationRHLigne, idPrevu: number | null): FormGroup {
    return this.fb.group({
      id_operation_annee_rh: [idPrevu],
      id_poste: [reel.id_poste ?? null],
      id_organisme: [reel.id_organisme ?? null],
      finance: [!!reel.finance],
      categorie_depense: [this.rhCategorie(reel) ?? this.categorieFromFinance(!!reel.finance)],
      plan_jours: [null],
      plan_finance: [!!reel.finance],
      jours: [reel.jours ?? null],
    });
  }

  /**
   * Lignes de temps réalisé envoyées à l'API (« replace-all ») : les lignes
   * vides et les rappels du prévu (#783) sont écartés.
   */
  rhLignesAEnvoyer() {
    return this.rhLignesFA.controls
      .filter(c => !c.value.reference)
      .map(c => {
        const val = c.value as any;
        return {
          id_operation_annee_rh: val.id_operation_annee_rh ?? null,
          id_poste: val.id_poste ?? null,
          id_organisme: val.id_organisme ?? null,
          jours: val.jours ?? null,
          finance: !!val.finance,
          // #608 — conserver la catégorie pour le calcul du coût salarial réalisé.
          categorie_depense: val.categorie_depense ?? 'fonctionnement',
        };
      })
      // Une ligne sans cible reste valide (« temps non affecté »). Seul le
      // nombre de jours est discriminant : les lignes laissées vides ne sont
      // pas enregistrées.
      .filter(l => l.jours != null);
  }

  /** Catégorie de dépense portée par une ligne RH, ou null si absente (données
   *  antérieures à #597, où seul le booléen `finance` existait). */
  private rhCategorie(ligne: OperationRHLigne | null | undefined): CategorieDepense | null {
    return ligne?.categorie_depense ?? null;
  }

  /** #560 — ajoute une ligne RH réalisée (temps non prévu). */
  addRhLigne(): void {
    this.rhLignesFA.push(this.fb.group({
      id_operation_annee_rh: [null],
      id_poste: [null],
      id_organisme: [null],
      finance: [true],
      categorie_depense: ['fonctionnement'],
      plan_jours: [null],
      plan_finance: [true],
      jours: [null],
    }));
  }

  removeRhLigne(index: number): void {
    this.rhLignesFA.removeAt(index);
  }

  /** Cible d'une ligne RH : id du poste ou de l'organisme, null si aucune. */
  rhTargetValue(ctrl: AbstractControl): number | null {
    return ctrl.get('id_poste')?.value ?? ctrl.get('id_organisme')?.value ?? null;
  }

  setRhTarget(ctrl: AbstractControl, id: number | null): void {
    if (this.rhMode() === 'postes') {
      ctrl.get('id_poste')?.setValue(id);
      ctrl.get('id_organisme')?.setValue(null);
      // Défaut financé/non financé porté par les fonctions du poste.
      const poste = this.postes().find((p) => p.id_poste === id);
      if (poste) {
        const finance = poste.finance_par_defaut ?? true;
        ctrl.get('finance')?.setValue(finance);
        // #615 — la catégorie suit le défaut du poste (bénévolat si non financé).
        ctrl.get('categorie_depense')?.setValue(this.categorieFromFinance(finance));
      }
    } else {
      ctrl.get('id_organisme')?.setValue(id);
      ctrl.get('id_poste')?.setValue(null);
    }
  }

  /**
   * #615 — Options de la colonne « Catégorie de dépense » du temps de travail,
   * identiques à celles de la saisie de l'action (`operation-form`).
   */
  readonly categorieDepenseOptions: CategorieDepense[] = [
    'fonctionnement', 'investissement', 'benevolat_partenariat',
  ];

  /** Financé = tout sauf « bénévolat partenariat » (#597). */
  private financeFromCategorie(cat: CategorieDepense): boolean {
    return cat !== 'benevolat_partenariat';
  }

  /** Catégorie par défaut dérivée du booléen financé (compat / valeur initiale). */
  private categorieFromFinance(finance: boolean): CategorieDepense {
    return finance ? 'fonctionnement' : 'benevolat_partenariat';
  }

  /**
   * #615 — Change la catégorie de dépense d'une ligne RH réalisée et
   * resynchronise `finance`, qui reste la clé des sous-totaux financé /
   * non financé et n'est plus saisi directement.
   */
  setRhCategorie(ctrl: AbstractControl, cat: CategorieDepense): void {
    ctrl.get('categorie_depense')?.setValue(cat);
    ctrl.get('finance')?.setValue(this.financeFromCategorie(cat));
  }

  /**
   * Libellé d'un poste dans les listes de choix : suffixé de son indice quand
   * plusieurs postes du plan portent le même libellé (#611).
   */
  posteLabel(poste: Poste): string {
    return posteDisplayLabel(poste, this.postes())
      || this.translate.instant('plans.postes.untitled');
  }

  /** Libellé de la cible d'une ligne RH (poste ou organisme). */
  rhLineLabel(ctrl: AbstractControl): string {
    const posteId = ctrl.get('id_poste')?.value;
    if (posteId != null) {
      return posteDisplayLabelById(posteId, this.postes())
        || this.translate.instant('plans.postes.untitled');
    }
    const orgId = ctrl.get('id_organisme')?.value;
    if (orgId != null) {
      return this.rhOrganismes().find((o) => o.id_organisme === orgId)?.nom_organisme || '';
    }
    return '';
  }

  /** Organisme du poste, affiché sous son libellé. */
  rhLineSubLabel(ctrl: AbstractControl): string {
    const posteId = ctrl.get('id_poste')?.value;
    if (posteId == null) return '';
    return this.postes().find((p) => p.id_poste === posteId)?.organisme_nom || '';
  }

  /**
   * Total RH de l'année pour une colonne (prévu ou réalisé), éventuellement
   * restreint au financé (`true`) ou au non financé (`false`).
   *
   * Chaque colonne est ventilée selon SON propre financement : le prévu suit
   * `plan_finance`, le réalisé suit `finance`. Sans quoi ré-attribuer une
   * ligne au suivi (garde financé → bénévole) basculerait aussi le
   * prévisionnel du côté non financé.
   */
  sumRh(field: 'plan_jours' | 'jours', finance?: boolean): number {
    const financeField = field === 'plan_jours' ? 'plan_finance' : 'finance';
    return this.rhLignesFA.controls.reduce((sum, c) => {
      if (finance !== undefined && !!c.get(financeField)?.value !== finance) return sum;
      return sum + (Number(c.get(field)?.value) || 0);
    }, 0);
  }

  /** Reconstruit le FormArray des organismes à partir de l'OperationAnnee active. */
  private hydrateOrganismesArray(oa: OperationAnnee | null): void {
    const fa = this.organismesFA;
    while (fa.length) fa.removeAt(0);

    if (!this.isOrgVentilation() || !oa?.organismes?.length) return;

    for (const oao of oa.organismes) fa.push(this.orgRealisationGroup(oao));
  }

  /** Ligne de saisie d'un organisme : prévu (lecture) + réalisé (éditable). */
  private orgRealisationGroup(oao: OperationAnneeOrganisme | null): FormGroup {
    const r = oao?.realisation;
    return this.fb.group({
      id_operation_annee_organisme: [oao?.id_operation_annee_organisme],
      id_organisme: [oao?.id_organisme],
      organisme_nom: [oao?.organisme_nom ?? ''],
      // Planifié (lecture seule, exposé au template)
      plan_budget_fonctionnement: [oao?.budget_fonctionnement],
      plan_budget_investissement: [oao?.budget_investissement],
      plan_etp: [oao?.etp],
      // Réalisé (éditable)
      budget_fonctionnement_realise: [r?.budget_fonctionnement_realise ?? null],
      budget_investissement_realise: [r?.budget_investissement_realise ?? null],
      etp_realise: [r?.etp_realise ?? null],
      // #722 — coût salarial réalisé saisi.
      cout_salarial_realise: [r?.cout_salarial_realise ?? null],
      cout_salarial_invest_realise: [r?.cout_salarial_invest_realise ?? null],
      // #600 Q2b — coût stage réalisé (fonctionnement).
      cout_stage_realise: [r?.cout_stage_realise ?? null],
      // #608 — détail des coûts réalisés (mode ventilation maximale).
      cout_prestataire_realise: [r?.cout_prestataire_realise ?? null],
      autre_cout_realise: [r?.autre_cout_realise ?? null],
      autre_cout_commentaire_realise: [r?.autre_cout_commentaire_realise ?? ''],
      cout_prestataire_invest_realise: [r?.cout_prestataire_invest_realise ?? null],
      autre_cout_invest_realise: [r?.autre_cout_invest_realise ?? null],
      autre_cout_invest_commentaire_realise: [r?.autre_cout_invest_commentaire_realise ?? ''],
    });
  }

  /** #762 — organisme sans ligne l'année active : champs grisés, jamais enregistrés. */
  private readonly orgGroupAbsent: FormGroup = (() => {
    const g = this.orgRealisationGroup(null);
    g.disable();
    return g;
  })();

  /**
   * #762 — ligne de saisie d'un organisme pour l'année active, retrouvée par
   * son identifiant. Le gabarit s'y relie par `[formGroup]` et non par position
   * (`formGroupName`) : après « Effacer », les lignes sont reconstruites sans
   * changer d'année, et les champs restaient reliés aux anciennes — hors du
   * formulaire, donc ni verrouillés ni rouverts, et jamais enregistrés. La
   * position ne correspondait pas non plus quand la liste des organismes
   * (toutes années) diffère de celle de l'année.
   */
  orgGroup(orgId: number): FormGroup {
    return this.organismesFA.controls.find(c => c.get('id_organisme')?.value === orgId)
      ?? this.orgGroupAbsent;
  }

  // --- Totaux calculés pour le tableau ventilé (figma écran 05) ---

  totalPlanFonct = computed<number>(() => this.sumOrg('plan_budget_fonctionnement'));
  totalPlanInvest = computed<number>(() => this.sumOrg('plan_budget_investissement'));
  totalPlanEtp = computed<number>(() => this.sumOrg('plan_etp'));
  totalRealFonct = computed<number>(() => this.sumOrg('budget_fonctionnement_realise'));
  totalRealInvest = computed<number>(() => this.sumOrg('budget_investissement_realise'));
  totalRealEtp = computed<number>(() => this.sumOrg('etp_realise'));

  private sumOrg(controlName: string): number {
    return this.organismesFA.controls
      .map(c => Number(c.get(controlName)?.value || 0))
      .reduce((a, b) => a + b, 0);
  }

  /** #855 — saisie de l'année modifiée et pas encore enregistrée (formulaire ou emprise). */
  aDesModificationsNonEnregistrees(): boolean {
    if (this.formVerrouille()) return false;
    return this.form.dirty || this.pendingGeomRealisee() !== undefined;
  }

  selectYear(year: number): void {
    // #855 — changer d'année recharge le formulaire : ne pas écraser une saisie en cours.
    if (year !== this.selectedYear()
        && !confirmerAbandonSaisie(this.aDesModificationsNonEnregistrees(), this.translate)) {
      return;
    }
    this.selectedYear.set(year);
    // #762 — chaque année s'ouvre dans son propre état : en lecture si elle est
    // déjà enregistrée, en saisie sinon.
    this.editionDemandee.set(false);
    this.hydrateFormFromCurrentYear();
    // Les indicateurs de réponse sont saisis par année : recharger la mesure
    // correspondant à la nouvelle année. On PATCHE les contrôles existants
    // (sans reconstruire le FormArray) car le `@for (track id_metrique)` du
    // template réutiliserait les inputs sans les relier aux nouveaux contrôles.
    this.refreshIndicateursForYear();
    // Réinitialiser l'emprise en cours d'édition (chaque année a sa propre
    // emprise réalisée).
    this.pendingGeomRealisee.set(undefined);
    this.isEditingGeom.set(false);
    this.empriseSnapshot.set(null);
    this.form.markAsPristine();
  }

  /**
   * Met à jour, sur place, la valeur réalisée + l'id_mesure de chaque
   * indicateur de réponse pour l'année sélectionnée. Les mesures sont déjà
   * en cache (mesuresByMetrique), donc aucun appel API.
   */
  private refreshIndicateursForYear(): void {
    const year = this.selectedYear();
    for (const ctrl of this.indicateursFA.controls) {
      const metId = ctrl.get('id_metrique')?.value;
      const mesures = this.mesuresByMetrique.get(metId) ?? [];
      const existing = this.latestMesureForYear(mesures, year);
      ctrl.patchValue(
        { id_mesure: existing?.id_mesure ?? null, valeur: existing?.valeur ?? '' },
        { emitEvent: false },
      );
    }
    this.applyReadOnlyLock();
  }

  /** #727 — fiche de suivi de l'action pour l'année affichée (Excel). */
  exporterFicheSuivi(): void {
    const opId = this.operationId();
    if (opId == null || this.isExportingFiche()) return;
    const annee = this.selectedYear();
    const code = (this.operation()?.code_operation || `action-${opId}`).trim();
    this.isExportingFiche.set(true);
    this.enjeuService.downloadOperationFicheSuiviXlsx(opId, annee).subscribe({
      next: blob => {
        this.isExportingFiche.set(false);
        this.telechargerFichier(blob, `fiche-suivi-${code}-${annee}.xlsx`);
      },
      error: () => {
        this.isExportingFiche.set(false);
        this.snack.open(
          this.translate.instant('plans.exports.downloadError'),
          this.translate.instant('common.actions.close'), { duration: 5000 },
        );
      },
    });
  }

  private telechargerFichier(blob: Blob, filename: string): void {
    downloadBlob(filename, blob);
  }

  goBack(): void {
    const slug = this.planSlug();
    if (slug) {
      this.router.navigate(['/plans', slug, 'suivi-actions']);
    } else {
      this.router.navigate(['/plans']);
    }
  }

  /**
   * #699 — Efface toute la saisie de l'année active (après confirmation) pour
   * revenir à l'état « non encore saisie » (cercle pointillé). La donnée est
   * supprimée côté serveur — pas vidée — pour ne plus compter dans les bilans.
   */
  clearSaisie(): void {
    const oa = this.currentOperationAnnee();
    const idOa = oa?.id_operation_annee;
    if (this.saisieBloquee() || !oa || !idOa) return;
    const year = this.selectedYear();
    const data: ConfirmDialogData = {
      title: this.translate.instant('plans.suivis.saisie.clear.title', { year }),
      message: this.translate.instant('plans.suivis.saisie.clear.message', { year }),
      warningText: this.translate.instant('plans.suivis.saisie.clear.warning'),
      confirmText: this.translate.instant('plans.suivis.saisie.clear.confirm'),
      cancelText: this.translate.instant('common.actions.cancel'),
      destructive: true,
    };
    this.dialog.open(ConfirmDialogComponent, { width: '500px', data })
      .afterClosed().subscribe((confirmed: boolean) => {
        if (!confirmed) return;
        this.isSaving.set(true);
        this.realisationService.effacer(idOa).subscribe({
          next: () => {
            this.isSaving.set(false);
            // Nouvelle référence d'année : les computed dérivés de
            // `currentOperationAnnee` (statut, bouton) doivent se réévaluer.
            const op = this.operation()!;
            const cleared: OperationAnnee = {
              ...oa,
              realisation: null,
              organismes: (oa.organismes || []).map(oao => ({ ...oao, realisation: null })),
            };
            this.operation.set({
              ...op,
              operation_annees: (op.operation_annees || []).map(o => (o === oa ? cleared : o)),
            });
            this.pendingGeomRealisee.set(undefined);
            this.isEditingGeom.set(false);
            this.empriseSnapshot.set(null);
            // #762 — plus de saisie : le formulaire revient en saisie.
            this.editionDemandee.set(false);
            this.hydrateFormFromCurrentYear();
            this.snack.open(
              this.translate.instant('plans.suivis.saisie.messages.cleared', { year }),
              this.translate.instant('common.actions.close'),
              { duration: 3000 },
            );
          },
          error: () => {
            this.isSaving.set(false);
            this.snack.open(
              this.translate.instant('plans.suivis.saisie.errors.clearFailed'),
              this.translate.instant('common.actions.close'),
              { duration: 4000 },
            );
          },
        });
      });
  }

  submit(quit = false): void {
    // #379 / #740 — ni plan non validé, ni consultation seule.
    if (this.saisieBloquee()) {
      return;
    }
    // #609 — le niveau de réalisation est obligatoire pour enregistrer.
    if (!this.form.get('id_niveau_realisation')?.value) {
      this.showNiveauError.set(true);
      this.snack.open(
        this.translate.instant('plans.suivis.saisie.errors.niveauRequired'),
        this.translate.instant('common.actions.close'),
        { duration: 4000 },
      );
      return;
    }
    this.showNiveauError.set(false);
    // #760 — temps décliné par poste : chaque ligne saisie vise un poste.
    if (this.computeRhMode() === 'postes' && this.rhLignesFA.controls.some(
      c => c.get('jours')?.value != null && c.get('jours')?.value !== '' && c.get('id_poste')?.value == null,
    )) {
      this.snack.open(
        this.translate.instant('plans.suivis.saisie.errors.posteRequired'),
        this.translate.instant('common.actions.close'),
        { duration: 5000 },
      );
      return;
    }
    const oa = this.currentOperationAnnee();
    const v = this.form.value;
    const orgVentilation = this.isOrgVentilation();

    // 1) Payload annuel : niveau, périodicité, commentaires toujours.
    //    Budget/ETP au niveau année uniquement si pas de ventilation par org.
    // #418 — si l'année n'était pas programmée (pas d'OperationAnnee), on
    // transmet (id_operation, annee) : le backend crée l'année à la volée
    // (réalisée non prévue). Sinon on cible l'OperationAnnee existante.
    const annualPayload: RealisationUpsertPayload = {
      ...(oa?.id_operation_annee
        ? { id_operation_annee: oa.id_operation_annee }
        : { id_operation: this.operationId() ?? undefined, annee: this.selectedYear() }),
      id_niveau_realisation: v.id_niveau_realisation || null,
      // #609 — périodicité dérivée du niveau (le backend la recalcule aussi).
      periodicite_realisee: this.periodiciteFromNiveau(v.id_niveau_realisation),
      commentaires: v.commentaires || null,
      // #541 — opérateur(s) réalisé(s) (niveau année, tous modes). La saisie
      // libre des financeurs n'est plus envoyée (#790) : celle d'un suivi
      // antérieur reste telle quelle en base.
      operateurs_realises: v.operateurs_realises || '',
    };
    if (!orgVentilation) {
      annualPayload.etp_realise = v.etp_realise ?? null;
      if (this.isGlobalDetailVentilation()) {
        // #624 — détail des coûts au niveau année. Les enveloppes fonct/invest
        // ne sont PAS envoyées : elles se recalculent depuis les composants,
        // sinon l'export les recompterait par-dessus le détail.
        // #722 — le coût salarial réalisé n'est stocké que s'il est saisi.
        const saisi = !this.salaireCalcule();
        annualPayload.cout_salarial_realise = saisi ? v.cout_salarial_realise ?? null : null;
        annualPayload.cout_salarial_invest_realise = saisi ? v.cout_salarial_invest_realise ?? null : null;
        annualPayload.cout_stage_realise = v.cout_stage_realise ?? null;
        annualPayload.cout_prestataire_realise = v.cout_prestataire_realise ?? null;
        annualPayload.autre_cout_realise = v.autre_cout_realise ?? null;
        annualPayload.autre_cout_commentaire_realise = v.autre_cout_commentaire_realise ?? '';
        annualPayload.cout_prestataire_invest_realise = v.cout_prestataire_invest_realise ?? null;
        annualPayload.autre_cout_invest_realise = v.autre_cout_invest_realise ?? null;
        annualPayload.autre_cout_invest_commentaire_realise = v.autre_cout_invest_commentaire_realise ?? '';
      } else if (this.isByType()) {
        annualPayload.budget_fonctionnement_realise = v.budget_fonctionnement_realise ?? null;
        annualPayload.budget_investissement_realise = v.budget_investissement_realise ?? null;
      } else {
        annualPayload.budget_realise = v.budget_realise ?? null;
      }
    }
    // #560 — temps de travail réalisé : lignes RH (poste/organisme × jours ×
    // financé). Indépendant de la ventilation budgétaire par organisme, d'où
    // la position hors du bloc ci-dessus. Sémantique « replace-all » côté API :
    // on envoie l'état complet de l'année, les lignes vides sont écartées.
    annualPayload.rh_lignes = this.rhLignesAEnvoyer();
    // #790 — montants par financeur de l'année (facultatifs, replace-all).
    annualPayload.financeurs = this.financeursAEnvoyer();

    // Emprise réalisée : on n'inclut le champ dans le payload que si
    // l'utilisateur l'a modifié localement (sinon on ne touche pas au
    // serveur). `null` est une valeur valide (effacement explicite).
    const pendingGeom = this.pendingGeomRealisee();
    if (pendingGeom !== undefined) {
      annualPayload.geom_realisee = pendingGeom;
    }

    // 2) Payloads par organisme (mode by_org / by_org_type).
    const orgPayloads: RealisationOrganismeUpsertPayload[] = orgVentilation
      ? this.organismesFA.controls
          .filter(c => c.get('id_operation_annee_organisme')?.value || c.get('id_organisme')?.value)
          .map(c => {
            const val = c.value as any;
            const p: RealisationOrganismeUpsertPayload = {
              // #794 — organisme sans ligne au plan (année reportée, organisme
              // ajouté à l'ajustement) : désigné par l'action, l'année et
              // l'organisme, la ligne est créée sans prévu.
              ...(val.id_operation_annee_organisme
                ? { id_operation_annee_organisme: val.id_operation_annee_organisme }
                : { id_operation: this.operationId() ?? undefined, annee: this.selectedYear(),
                    id_organisme: val.id_organisme }),
              budget_fonctionnement_realise: val.budget_fonctionnement_realise ?? null,
              etp_realise: val.etp_realise ?? null,
            };
            if (this.ventilationMode() === 'by_org_type') {
              p.budget_investissement_realise = val.budget_investissement_realise ?? null;
            }
            // #608 — ventilation maximale : détail des coûts réalisés. Les budgets
            // fonct/invest restent calculés (salarial auto + prestataire + autres),
            // on ne stocke donc que les composants saisis.
            if (this.isMaxVentilation()) {
              p.budget_fonctionnement_realise = null;
              p.budget_investissement_realise = null;
              // #600 Q2b — coût stage réalisé (fonctionnement).
              // #722 — coût salarial réalisé stocké seulement s'il est saisi.
              const saisi = !this.salaireCalcule();
              p.cout_salarial_realise = saisi ? val.cout_salarial_realise ?? null : null;
              p.cout_salarial_invest_realise = saisi ? val.cout_salarial_invest_realise ?? null : null;
              p.cout_stage_realise = val.cout_stage_realise ?? null;
              p.cout_prestataire_realise = val.cout_prestataire_realise ?? null;
              p.autre_cout_realise = val.autre_cout_realise ?? null;
              p.autre_cout_commentaire_realise = val.autre_cout_commentaire_realise ?? '';
              p.cout_prestataire_invest_realise = val.cout_prestataire_invest_realise ?? null;
              p.autre_cout_invest_realise = val.autre_cout_invest_realise ?? null;
              p.autre_cout_invest_commentaire_realise = val.autre_cout_invest_commentaire_realise ?? '';
            }
            return p;
          })
      : [];

    // 3) Mesures (Indicateurs de réponse) : créer/mettre à jour pour l'année active.
    // #247 — métrique multi-blocs : `valeur` = bloc principal, `valeurs_blocs` = { position: valeur }.
    const yearActive = this.selectedYear();
    const notEmpty = (x: any) => (x ?? '').toString().trim() !== '';
    const measureCalls = this.indicateursFA.controls
      .map(c => c.value as any)
      .map(v => {
        const blocks: any[] = v.meta?.score_blocks || [];
        const valeurs_blocs: Record<string, string> = {};
        for (const b of blocks) {
          const bv = v[`bloc_${b.position}`];
          if (notEmpty(bv)) valeurs_blocs[String(b.position)] = String(bv);
        }
        const hasPrincipal = notEmpty(v.valeur);
        if (!hasPrincipal && Object.keys(valeurs_blocs).length === 0) return null;
        const payload: MesureCreatePayload = {
          id_metrique: v.id_metrique,
          valeur: hasPrincipal ? String(v.valeur) : '',
          valeurs_blocs,
          date_mesure: `${yearActive}-12-31`,
        };
        return v.id_mesure
          ? this.enjeuService.updateMesure(v.id_mesure, payload)
          : this.enjeuService.createMesure(payload);
      })
      .filter((call): call is NonNullable<typeof call> => call !== null);

    this.isSaving.set(true);
    const annualCall = this.realisationService.upsert(annualPayload);
    const orgCalls = orgPayloads.length
      ? forkJoin(orgPayloads.map(p => this.realisationService.upsertOrganisme(p)))
      : of([]);
    const mesureCallsObs = measureCalls.length ? forkJoin(measureCalls) : of([]);

    // #761 — 1er suivi de l'action : ses réglages proposés sont enregistrés d'abord.
    // #794 — les organismes après l'année : une ligne créée à la volée a
    // besoin de l'année, que l'enregistrement de l'année peut créer aussi.
    this.persisterReglagesProposes().pipe(
      switchMap(() => annualCall),
      switchMap(saved => forkJoin([of(saved), orgCalls, mesureCallsObs])),
    ).subscribe({
      next: ([savedAnnual, savedOrgs, savedMesures]) => {
        this.isSaving.set(false);
        // #542 — réinjecter les mesures renvoyées par le serveur dans le cache et
        // les contrôles : sans ça, `id_mesure` restait null (ré-enregistrement =
        // doublon) et `refreshIndicateursForYear` relisait un cache périmé, faisant
        // « disparaître » la valeur réalisée au changement d'année / rechargement.
        for (const m of (savedMesures as Mesure[]) ?? []) {
          const list = this.mesuresByMetrique.get(m.id_metrique) ?? [];
          const i = list.findIndex(x => x.id_mesure === m.id_mesure);
          if (i >= 0) list[i] = m; else list.push(m);
          this.mesuresByMetrique.set(m.id_metrique, list);
          this.indicateursFA.controls
            .find(c => c.get('id_metrique')?.value === m.id_metrique)
            ?.get('id_mesure')?.setValue(m.id_mesure, { emitEvent: false });
        }
        this.snack.open(
          this.translate.instant('plans.suivis.saisie.messages.saved'),
          this.translate.instant('common.actions.close'),
          { duration: 3000 },
        );
        // Synchroniser le signal `operation` avec les réponses serveur.
        const op = this.operation();
        if (op?.operation_annees) {
          // #794 — une année ajustée sans ligne au plan n'a pas d'identifiant.
          const idx = op.operation_annees.findIndex(
            o => o.id_operation_annee === savedAnnual.id_operation_annee
              || (!o.id_operation_annee && o.annee === this.selectedYear()),
          );
          if (idx >= 0) {
            // #758 — nouvelle référence d'année (et d'organismes) : modifiée sur
            // place, `currentOperationAnnee` rendrait le même objet et les
            // computed qui en dérivent (bouton « Effacer », statut) ne se
            // réévalueraient qu'au rechargement de la page.
            const target = op.operation_annees[idx];
            const savedByOao = new Map<number | undefined, any>(
              ((savedOrgs as any[]) ?? []).map(so => [so.id_operation_annee_organisme, so]),
            );
            // #794 — organisme créé à la volée : retrouvé par son organisme.
            const savedByOrg = new Map<number | undefined, any>(
              ((savedOrgs as any[]) ?? []).map(so => [so.id_organisme, so]),
            );
            const updated: OperationAnnee = {
              ...target,
              id_operation_annee: target.id_operation_annee ?? savedAnnual.id_operation_annee,
              realisation: savedAnnual,
              organismes: (target.organismes || []).map((oao: OperationAnneeOrganisme) => {
                const saved = savedByOao.get(oao.id_operation_annee_organisme)
                  ?? (oao.id_operation_annee_organisme ? undefined : savedByOrg.get(oao.id_organisme));
                return saved
                  ? { ...oao, id_operation_annee_organisme: saved.id_operation_annee_organisme, realisation: saved }
                  : oao;
              }),
            };
            this.operation.set({
              ...op,
              operation_annees: op.operation_annees.map((o, i) => (i === idx ? updated : o)),
            });
          } else {
            // #418 — année non planifiée créée à la volée : on l'ajoute
            // localement pour refléter immédiatement la saisie.
            op.operation_annees.push({
              id_operation_annee: savedAnnual.id_operation_annee,
              annee: this.selectedYear(),
              periodicite: false,
              organismes: [],
              realisation: savedAnnual,
            } as unknown as OperationAnnee);
            this.operation.set({ ...op });
          }
        }
        // Emprise sauvegardée : on revient en lecture seule et on purge le
        // brouillon (le serveur fait foi maintenant).
        this.pendingGeomRealisee.set(undefined);
        this.isEditingGeom.set(false);
        this.empriseSnapshot.set(null);
        // #762 — l'année est enregistrée : elle s'affiche en lecture.
        this.editionDemandee.set(false);
        this.applyReadOnlyLock();
        this.form.markAsPristine();  // #855 — enregistré : plus rien à protéger
        // « Enregistrer et quitter » : retour à la liste de suivi des actions.
        if (quit) this.goBack();
      },
      // #859 — une partie a pu être écrite (année, organismes, une partie des
      // mesures) : le motif du serveur, puis l'état du serveur relu pour
      // reprendre les identifiants des mesures créées. Le second essai met à
      // jour au lieu de recréer (création idempotente côté API).
      error: (err: unknown) => {
        this.isSaving.set(false);
        this.snack.open(
          this.translate.instant('plans.suivis.saisie.errors.saveIncomplet', {
            motif: messageErreur(err, this.translate.instant('plans.suivis.saisie.errors.saveFailed')),
          }),
          this.translate.instant('common.actions.close'),
          { duration: 10000 },
        );
        const op = this.operation();
        if (op) this.loadMesuresForMetriques(op);
      },
    });
  }

  // ════════════════════════════════════════════════
  // #790 — Montants par financeur (facultatifs)
  // ════════════════════════════════════════════════

  /**
   * Lignes de l'année : les financeurs prévus par l'action (montant prévu
   * global), ceux que l'ajustement de la planification prévoit pour cette
   * année (#915 — montant ajusté, annuel), puis ceux déjà saisis au suivi sans
   * être prévus. Le prévu de l'action étant global, il se compare au total
   * réalisé de toutes les années (fiche action) ; le prévu ajusté, lui, est
   * celui de l'année.
   */
  private hydrateFinanceurs(oa: OperationAnnee | null | undefined): void {
    const saisis = new Map<number, RealisationFinanceur>();
    for (const r of oa?.realisation?.financeurs ?? []) saisis.set(r.id_financeur, r);
    const ajustes = this.financeursAjustesDeLAnnee();
    const lignes: LigneFinanceurSuivi[] = [];
    const vus = new Set<number>();
    for (const f of this.operation()?.finances ?? []) {
      if (f.id_financeur == null || vus.has(f.id_financeur)) continue;
      vus.add(f.id_financeur);
      lignes.push({
        id_financeur: f.id_financeur, nom: f.libelle,
        categorie: f.categorie_affichage || f.categorie_label || '',
        prevu: f.montant == null || f.montant === '' ? null : Number(f.montant),
        prevuParAction: true,
        prevuAjuste: ajustes.get(f.id_financeur) ?? null,
        prevuParAjustement: ajustes.has(f.id_financeur),
        montant: this.montantSaisi(saisis.get(f.id_financeur)?.montant),
      });
    }
    // Financeur prévu par le seul ajustement de l'année : son nom et sa
    // catégorie se lisent dans les financeurs du plan (`nomFinanceur()`).
    for (const [id, montant] of ajustes) {
      if (vus.has(id)) continue;
      vus.add(id);
      const saisi = saisis.get(id);
      lignes.push({
        id_financeur: id, nom: saisi?.nom || '', categorie: saisi?.categorie_affichage || '',
        prevu: null, prevuParAction: false, prevuAjuste: montant, prevuParAjustement: true,
        montant: this.montantSaisi(saisi?.montant),
      });
    }
    for (const r of saisis.values()) {
      if (vus.has(r.id_financeur)) continue;
      lignes.push({
        id_financeur: r.id_financeur, nom: r.nom || '', categorie: r.categorie_affichage || '',
        prevu: null, prevuParAction: false, prevuAjuste: null, prevuParAjustement: false,
        montant: this.montantSaisi(r.montant),
      });
    }
    this.financeursAnnee.set(lignes);
    this.financeurAAjouter = null;
  }

  /**
   * #915 — Montants par financeur de l'ajustement de l'année affichée
   * (`id_financeur` → montant, `null` si laissé vide). Une année non prévue ou
   * reportée n'a pas de moyens, donc pas de financeur ajusté.
   */
  private financeursAjustesDeLAnnee(): Map<number, number | null> {
    const idOperation = this.operation()?.id_operation;
    const ajustement = idOperation == null
      ? undefined : this.ajustements?.get(idOperation)?.get(this.selectedYear());
    const montants = new Map<number, number | null>();
    if (ajustement?.statut !== 'planifiee') return montants;
    for (const f of ajustement.financeurs ?? []) {
      montants.set(f.id_financeur, this.montantSaisi(f.montant));
    }
    return montants;
  }

  /** Prévu par le plan de gestion ou par l'ajustement de l'année. */
  estPrevu(l: LigneFinanceurSuivi): boolean {
    return l.prevuParAction || l.prevuParAjustement;
  }

  /** L'année porte des financeurs ajustés : la colonne « Prévu ajusté » s'affiche. */
  aDuPrevuAjuste(): boolean {
    return this.financeursAnnee().some(l => l.prevuParAjustement);
  }

  totalPrevuAjuste(): number | null {
    const m = this.financeursAnnee().map(l => l.prevuAjuste).filter((v): v is number => v != null);
    return m.length ? m.reduce((a, b) => a + b, 0) : null;
  }

  nomFinanceur(l: LigneFinanceurSuivi): string {
    return l.nom || this.financeursPlan().find(f => f.id_financeur === l.id_financeur)?.nom || '';
  }

  categorieFinanceur(l: LigneFinanceurSuivi): string {
    return l.categorie
      || this.financeursPlan().find(f => f.id_financeur === l.id_financeur)?.categorie_affichage || '';
  }

  private montantSaisi(v: string | number | null | undefined): number | null {
    if (v == null || v === '') return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }

  /** Financeurs du plan pas encore présents sur l'année (financeur non prévu). */
  financeursAjoutables(): Financeur[] {
    const presents = new Set(this.financeursAnnee().map(l => l.id_financeur));
    return this.financeursPlan().filter(f => !presents.has(f.id_financeur));
  }

  ajouterFinanceurNonPrevu(): void {
    const f = this.financeursPlan().find(x => x.id_financeur === this.financeurAAjouter);
    if (!f) return;
    this.financeursAnnee.update(l => [...l, {
      id_financeur: f.id_financeur, nom: f.nom, categorie: f.categorie_affichage,
      prevu: null, prevuParAction: false, prevuAjuste: null, prevuParAjustement: false, montant: null,
    }]);
    this.financeurAAjouter = null;
  }

  retirerFinanceur(id: number): void {
    this.financeursAnnee.update(l => l.filter(x => x.id_financeur !== id || this.estPrevu(x)));
    this.form.markAsDirty();  // #855
  }

  setMontantFinanceur(id: number, valeur: string | number | null): void {
    this.financeursAnnee.update(l => l.map(x =>
      x.id_financeur === id ? { ...x, montant: this.montantSaisi(valeur) } : x));
    this.form.markAsDirty();  // #855 — saisi hors du formulaire, compte comme une modification
  }

  totalFinanceursAnnee(): number | null {
    const m = this.financeursAnnee().map(l => l.montant).filter((v): v is number => v != null);
    return m.length ? m.reduce((a, b) => a + b, 0) : null;
  }

  /** Payload : les lignes saisies (un financeur prévu laissé vide n'est pas envoyé). */
  financeursAEnvoyer(): { id_financeur: number; montant: string | null }[] {
    return this.financeursAnnee()
      .filter(l => l.montant != null || !this.estPrevu(l))
      .map(l => ({ id_financeur: l.id_financeur, montant: l.montant != null ? l.montant.toFixed(2) : null }));
  }
}

/** #790 — ligne du tableau « montants par financeur » de la saisie du suivi. */
export interface LigneFinanceurSuivi {
  id_financeur: number;
  nom: string;
  categorie: string;
  prevu: number | null;
  prevuParAction: boolean;
  /** #915 — montant que l'ajustement de la planification prévoit pour l'année. */
  prevuAjuste: number | null;
  prevuParAjustement: boolean;
  montant: number | null;
}
