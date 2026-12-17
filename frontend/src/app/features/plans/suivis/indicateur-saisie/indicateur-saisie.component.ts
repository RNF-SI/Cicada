/**
 * Page de saisie d'un suivi d'indicateur (Phase Tableau de bord).
 *
 * Route : /plans/:slug/tableau-de-bord/saisie/:indicateur_id/:annee
 *
 * Conforme aux maquettes Figma 4132-21663, 4148-19285, 4140-24568, 4132-22057.
 *
 * Modes :
 *  - 'recap'         : vue tableau read-only (indicateur + métriques avec pastilles)
 *  - 'edit-auto'     : saisie des valeurs des métriques, score auto calculé
 *  - 'edit-override' : override manuel du score, message info + textarea raisons
 */
import { chargerPlansDuSuivi } from '../suivi-en-vigueur';
import { SuiviPoursuiviBannerComponent } from '../suivi-poursuivi-banner/suivi-poursuivi-banner.component';
import { SuiviPoursuiviDans } from '../../../../core/models/admin.model';
import { Component, OnInit, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { FormBuilder, FormGroup, FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { forkJoin, of, Subscription } from 'rxjs';
import { map, switchMap } from 'rxjs/operators';

import { HeaderComponent } from '../../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../../shared/plan-sidebar/plan-sidebar.component';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { ConfirmDialogComponent, ConfirmDialogData } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import { AdminService } from '../../../../core/services/admin.service';
import { EnjeuService } from '../../../../core/services/enjeu.service';
import { Indicateur, Metrique, Mesure, MesureCreatePayload } from '../../../../core/models/enjeu.model';
import { formatScoreRange, isMetriqueIndetermine, computeMetriqueScore, computeCombinedScore, formatBlockFormula, matchingGridLevels } from '../metrique-seuils.util';
import { planEndYear } from '../../../../shared/utils/plan-periode';
import { anneeDe } from '../../../../shared/utils/dates.utils';
import { messageErreur } from '../../../../shared/utils/erreur-api';

// #510 — un seul mode d'édition cohérent (les anciens 'edit-auto'/'edit-override'
// sont fusionnés : auto par défaut, forçage manuel optionnel via une case).
type DisplayMode = 'recap' | 'edit';
type ScoreLevel = 'very-bad' | 'bad' | 'neutral' | 'good' | 'very-good' | 'no-data';

const SCORE_LEVELS: ScoreLevel[] = ['very-bad', 'bad', 'neutral', 'good', 'very-good'];

@Component({
  selector: 'app-indicateur-saisie',
  standalone: true,
  imports: [
    SuiviPoursuiviBannerComponent,
    CommonModule, RouterModule, FormsModule, ReactiveFormsModule,
    MatButtonModule, MatProgressSpinnerModule, MatSnackBarModule, MatTooltipModule, MatDialogModule, TranslateModule,
    HeaderComponent, PlanSidebarComponent, CheckboxComponent,
  ],
  templateUrl: './indicateur-saisie.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './indicateur-saisie.component.scss',
})
export class IndicateurSaisieComponent implements OnInit {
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
  private readonly adminService = inject(AdminService);
  private readonly enjeuService = inject(EnjeuService);

  planSlug = signal<string | null>(null);
  planId = signal<number | null>(null);
  planNom = signal<string>('');
  planStatut = signal<string | null>(null);

  /** #375 — La saisie des résultats (mesures) n'est possible que sur un plan
   *  validé et actif (`valide`/`modifie`). En brouillon (plan non terminé), en
   *  workflow CSRPN ou archivé, les champs sont en lecture seule. */
  canEnterSuivi = computed<boolean>(() => this.suiviEditable(this.planStatut(), !this.lectureSeule()));
  /** #740 — utilisateur lié au plan sans droit de saisie : il consulte les résultats. */
  lectureSeule = signal(false);

  /** Saisie ouverte : plan validé et actif (#375) ET droit de saisie (#740). */
  suiviEditable(statut: string | null | undefined, peutSaisir: boolean): boolean {
    return peutSaisir && this.statusAllowsSuivi(statut);
  }

  /** #375 — statuts (validés et actifs) autorisant la saisie des résultats. */
  statusAllowsSuivi(statut: string | null | undefined): boolean {
    return statut === 'valide' || statut === 'modifie';
  }
  indicateurId = signal<number | null>(null);
  selectedYear = signal<number>(new Date().getFullYear());

  indicateur = signal<Indicateur | null>(null);
  isLoading = signal(true);
  isSaving = signal(false);
  errorMessage = signal<string | null>(null);

  mode = signal<DisplayMode>('edit');
  scoreAuto = signal<number | null>(null);
  scoreOverride = signal<number | null>(null);
  commentaireOverride = signal<string>('');
  isOverridden = signal(false);
  overrideId = signal<number | null>(null);

  // #510 — Forçage manuel du résultat (case « Forcer le résultat manuellement »).
  // Décoché = résultat auto ; coché = override manuel. Indépendant de la saisie
  // des métriques (toujours possible).
  manualOverride = signal(false);

  // #453 — Métriques dont la mesure reprise porte un libellé présent sur
  // plusieurs niveaux, sans niveau enregistré : le palier doit être confirmé.
  needsLevelConfirmation = signal<Set<number>>(new Set<number>());

  // #510 — Tick incrémenté à chaque changement de valeur du formulaire pour
  // rendre `liveAutoScore` réellement réactif (les FormControl ne sont pas des
  // signals : sans cette dépendance, le computed restait figé).
  private formTick = signal(0);
  private formSub?: Subscription;

  /** Liste des années (annee_debut → annee_fin du plan). */
  planYearStart = signal<number>(new Date().getFullYear() - 5);
  planYearEnd = signal<number>(new Date().getFullYear() + 5);
  years = computed<number[]>(() => {
    const out: number[] = [];
    for (let y = this.planYearStart(); y <= this.planYearEnd(); y++) out.push(y);
    return out;
  });

  /** FormArray des valeurs par métrique. */
  form: FormGroup = this.fb.group({});

  /** Mesures préexistantes pour l'année active, indexées par id_metrique. */
  private mesuresByMetrique = new Map<number, Mesure>();

  // ---- Score helpers ----------------------------------------------------

  scoreLabels: Record<ScoreLevel, string> = {
    'very-bad': 'Très mauvais',
    'bad': 'Mauvais',
    'neutral': 'Moyen',
    'good': 'Bon',
    'very-good': 'Très bon',
    // #519 — un résultat sans donnée est désormais un état « indéterminé »
    // explicitement sélectionnable en saisie manuelle (rond gris conservé).
    'no-data': 'Indéterminé',
  };

  scoreToLevel(score: number | null | undefined): ScoreLevel {
    if (score === null || score === undefined) return 'no-data';
    const map: ScoreLevel[] = ['no-data', 'very-bad', 'bad', 'neutral', 'good', 'very-good'];
    return map[score] || 'no-data';
  }

  /** Score 1-5 d'une valeur selon la grille d'une métrique. Délègue à l'utilitaire
   *  partagé qui gère les 3 types (NUMERIQUE par seuils, CHIFFRE par valeur,
   *  TEXTE par libellé) — #464/#465 (avant : seuils NUMERIQUE uniquement). */
  valueToScore(value: any, met: Metrique): number | null {
    return computeMetriqueScore(met, value);
  }

  // #247 — Saisie multi-blocs : une valeur par bloc, score combiné (formule ET/OU).

  /** Vrai si la métrique a des blocs de scoring complémentaires (multi-blocs). */
  isMultiBlock(met: Metrique): boolean {
    return ((met as any).score_blocks?.length ?? 0) > 0;
  }

  /** Étiquette « intitulé (unité) » d'un bloc, avec repli. */
  private blockLabelText(intitule?: string | null, unite?: string | null, fallback = ''): string {
    const i = (intitule ?? '').trim();
    const u = (unite ?? '').trim();
    if (!i) return fallback;
    return u ? `${i} (${u})` : i;
  }

  /**
   * Descripteurs des champs de saisie d'une métrique multi-blocs : bloc principal
   * (`m_{id}`) puis chaque bloc complémentaire (`m_{id}_b{position}`). Chaque entrée
   * porte le `meta` (grille NUMERIQUE) servant à scorer et afficher les seuils.
   */
  blockInputs(met: Metrique): { ctrl: string; label: string; unite: string; meta: any }[] {
    const blocks: any[] = (met as any).score_blocks || [];
    const out = [{
      ctrl: `m_${met.id_metrique}`,
      // #550 — libellés de blocs cohérents avec la formule : « Bloc A » pour le
      // bloc principal (et non le nom de la métrique), « Bloc B/C/D » ensuite.
      label: this.blockLabelText((met as any).bloc_intitule, met.unite, 'Bloc A'),
      unite: (met.unite ?? '').trim(),
      meta: met,
    }];
    blocks.forEach((b, idx) => {
      out.push({
        ctrl: `m_${met.id_metrique}_b${b.position}`,
        label: this.blockLabelText(b.intitule, b.unite, `Bloc ${String.fromCharCode(66 + idx)}`),
        unite: (b.unite ?? '').trim(),
        meta: { ...b, type_metrique_mnemonique: 'NUMERIQUE' },
      });
    });
    return out;
  }

  /** Formule ET/OU des blocs (rappel des liens) — vide si mono-bloc. */
  blockFormula(met: Metrique): string {
    return formatBlockFormula(met);
  }

  /** Score 1-5 d'une métrique depuis le formulaire (combiné si multi-blocs). */
  metricScore(met: Metrique): number | null {
    if (!this.isMultiBlock(met)) {
      // #453 — grille discrète : le formulaire porte directement le niveau choisi,
      // il n'y a donc plus rien à déduire (et plus d'ambiguïté possible).
      if (this.metricSaisieMode(met) !== 'free') return this.selectedLevel(met);
      return computeMetriqueScore(met, this.form.get(`m_${met.id_metrique}`)?.value);
    }
    const blockValues: Record<string, any> = {};
    for (const b of ((met as any).score_blocks || [])) {
      blockValues[String(b.position)] = this.form.get(`m_${met.id_metrique}_b${b.position}`)?.value;
    }
    return computeCombinedScore(met, this.form.get(`m_${met.id_metrique}`)?.value, blockValues);
  }

  /**
   * #453 — Paliers en conflit pour une mesure **enregistrée avant** que le
   * niveau choisi ne soit persisté (`Mesure.niveau` vide) et dont le libellé
   * existe sur plusieurs niveaux : on ne peut pas savoir lequel était visé.
   *
   * Depuis que la liste déroulante porte le niveau, une saisie *nouvelle* n'est
   * jamais ambiguë — ce cas ne concerne donc que la reprise de l'existant. Les
   * paliers concernés sont mis en évidence et un bandeau invite à confirmer le
   * niveau ; l'ambiguïté disparaît définitivement au premier enregistrement.
   */
  ambiguousLevels(met: Metrique): number[] {
    if (this.isMultiBlock(met)) return [];
    if (!this.needsLevelConfirmation().has(met.id_metrique)) return [];
    const mesure = this.mesuresByMetrique.get(met.id_metrique);
    return matchingGridLevels(met, mesure?.valeur);
  }

  /** #453 — Vrai si le niveau d'une mesure reprise reste à confirmer. */
  hasAmbiguousGrid(met: Metrique): boolean {
    return this.ambiguousLevels(met).length > 0;
  }

  /** #453 — L'utilisateur a tranché : l'avertissement de reprise disparaît. */
  onGridLevelPicked(met: Metrique): void {
    const pending = this.needsLevelConfirmation();
    if (!pending.has(met.id_metrique)) return;
    const next = new Set(pending);
    next.delete(met.id_metrique);
    this.needsLevelConfirmation.set(next);
  }

  // #464/#465 — Saisie d'une métrique CHIFFRE/TEXTE : choix parmi les options de
  // la grille (libellés / valeurs), au lieu d'un champ texte libre.
  metricSaisieMode(met: Metrique): 'text-select' | 'chiffre-select' | 'free' {
    const type = (met as any).type_metrique_mnemonique;
    if ((type === 'TEXTE' || type === 'CHIFFRE') && this.metricGridOptions(met).length > 0) {
      return type === 'TEXTE' ? 'text-select' : 'chiffre-select';
    }
    return 'free';
  }

  /**
   * Options sélectionnables d'une métrique CHIFFRE/TEXTE (niveaux actifs).
   *
   * #453 — chaque option porte **son niveau** : c'est lui qui est stocké dans le
   * formulaire (et persisté via `Mesure.niveau`), pas le libellé. Sans cela, deux
   * niveaux portant le même libellé produisent deux `<option>` indiscernables :
   * le navigateur sélectionne toujours la première et le palier réellement
   * choisi est perdu.
   *
   * `display` ajoute « (niveau N) » **uniquement** sur les libellés dupliqués,
   * pour que l'utilisateur puisse les distinguer sans alourdir les grilles
   * normales.
   */
  metricGridOptions(met: Metrique): { level: number; value: string; display: string }[] {
    const inactive: number[] = Array.isArray((met as any).inactive_levels) ? (met as any).inactive_levels : [];
    const type = (met as any).type_metrique_mnemonique;
    const out: { level: number; value: string; display: string }[] = [];
    for (let lvl = 1; lvl <= 5; lvl++) {
      if (inactive.includes(lvl)) continue;
      if (type === 'TEXTE') {
        const label = ((met as any)[`score_${lvl}_label`] ?? '').toString().trim();
        if (label) out.push({ level: lvl, value: label, display: label });
      } else if (type === 'CHIFFRE') {
        const val = (met as any)[`score_${lvl}_val`];
        // #464 — les valeurs CHIFFRE sont stockées en DecimalField (« 2.000 ») :
        // on affiche exactement la valeur saisie à la création (sans zéros inutiles).
        if (val !== null && val !== undefined) {
          const v = this.formatChiffre(val);
          out.push({ level: lvl, value: v, display: v });
        }
      }
    }
    // Désambiguïsation ciblée : seuls les libellés présents ≥2 fois sont suffixés.
    const counts = new Map<string, number>();
    for (const o of out) counts.set(o.value, (counts.get(o.value) ?? 0) + 1);
    for (const o of out) {
      if ((counts.get(o.value) ?? 0) > 1) {
        o.display = this.translate.instant('plans.suivis.indicateur.gridOptionLevel', {
          label: o.value, level: o.level,
        });
      }
    }
    return out;
  }

  /** #453 — Libellé/valeur de grille correspondant à un niveau (pour `Mesure.valeur`). */
  private gridValueForLevel(met: Metrique, level: number | null): string {
    if (!level) return '';
    return this.metricGridOptions(met).find(o => o.level === level)?.value ?? '';
  }

  /** #453 — Niveau actuellement sélectionné dans le formulaire (grilles discrètes). */
  selectedLevel(met: Metrique): number | null {
    const raw = this.form?.get(`m_${met.id_metrique}`)?.value;
    const n = parseInt(String(raw ?? ''), 10);
    return Number.isNaN(n) || n < 1 || n > 5 ? null : n;
  }

  /** Normalise une valeur CHIFFRE : retire les zéros décimaux superflus
   *  (« 2.000 » → « 2 », « 2.5000 » → « 2.5 »). #464 */
  private formatChiffre(v: any): string {
    const n = Number(v);
    return Number.isNaN(n) ? String(v) : String(parseFloat(n.toFixed(4)));
  }

  /**
   * Moyenne pondérée BRUTE (non arrondie) des scores des métriques saisies, ou
   * `null` si aucune n'est scorée. Base commune du résultat auto (#510) et de
   * l'affichage de la moyenne (#548). Lit `formTick()` pour se réévaluer à chaque
   * modification du formulaire.
   */
  weightedMetricMean(): number | null {
    this.formTick(); // dépendance réactive (valueChanges du formulaire)
    const ind = this.indicateur();
    if (!ind?.metriques?.length) return null;
    let sum = 0;
    let weight = 0;
    for (const met of ind.metriques) {
      // #247 — score métrique = combiné des blocs (mono-bloc = valeur unique).
      const score = this.metricScore(met);
      if (score !== null) {
        const w = Number(met.ponderation || 1);
        sum += score * w;
        weight += w;
      }
    }
    return weight === 0 ? null : sum / weight;
  }

  /** Score auto (niveau 1-5) = moyenne pondérée arrondie et bornée (#510). */
  liveAutoScore = computed<number | null>(() => {
    const mean = this.weightedMetricMean();
    return mean === null ? null : Math.max(1, Math.min(5, Math.round(mean)));
  });

  /** #548 — Moyenne pondérée à 1 décimale, affichée en saisie pour expliciter
   *  d'où vient le résultat auto (arrondi). */
  liveAutoAverage = computed<number | null>(() => {
    const mean = this.weightedMetricMean();
    return mean === null ? null : Math.round(mean * 10) / 10;
  });

  /** Score effectif affiché en récap (override sauvegardé prioritaire). */
  effectiveScore = computed<number | null>(() => {
    return this.isOverridden() ? this.scoreOverride() : this.scoreAuto();
  });

  scoreLevelsList: ScoreLevel[] = SCORE_LEVELS;

  /** Niveaux de score 1-5 (pour itérer les colonnes du tableau récapitulatif). */
  readonly numericLevels = [1, 2, 3, 4, 5];

  /** Bornes seuil d'une métrique pour un score donné (1-5). */
  /** #421 — intervalle d'un palier formaté comme dans la saisie PG ([50 ; 200], ]30 ; 50]…). */
  scoreRange(met: Metrique, level: number): string {
    return formatScoreRange(met, level);
  }

  /**
   * #573 — Lignes d'une cellule de palier pour une métrique multi-blocs : bloc
   * principal + chaque bloc complémentaire (avec opérateur ET/OU et parenthèses),
   * afin d'afficher l'ensemble de la métrique et pas seulement le bloc 1 dans le
   * tableau récapitulatif des seuils. Même rendu que l'arborescence des enjeux.
   */
  metriqueCellLines(met: Metrique, level: number): {
    label: string; text: string; op?: 'AND' | 'OR'; open: boolean; close: boolean;
  }[] {
    const anyMet = met as any;
    const empty = (t: string) => !t || t === '-' || t === '- - -';
    const lines: { label: string; text: string; op?: 'AND' | 'OR'; open: boolean; close: boolean }[] = [];

    const mainText = formatScoreRange(met, level);
    if (!empty(mainText)) {
      lines.push({
        label: this.blockLabelText(anyMet.bloc_intitule, met.unite, 'Bloc A'),
        text: mainText,
        open: (anyMet.group_open ?? 0) > 0,
        close: (anyMet.group_close ?? 0) > 0,
      });
    }

    const blocks: any[] = anyMet.score_blocks || [];
    blocks.forEach((b, idx) => {
      const text = formatScoreRange({ ...b, type_metrique_mnemonique: 'NUMERIQUE' }, level);
      if (empty(text)) return;
      lines.push({
        label: this.blockLabelText(b.intitule, b.unite, `Bloc ${String.fromCharCode(66 + idx)}`),
        text,
        op: b.logical_op,
        open: (b.group_open ?? 0) > 0,
        close: (b.group_close ?? 0) > 0,
      });
    });

    return lines;
  }

  /** #421 — vrai si la métrique est de type indéterminé. */
  isMetriqueIndetermine(met: Metrique): boolean {
    return isMetriqueIndetermine(met);
  }

  getScoreBound(met: Metrique, scoreIdx: number, kind: 'inf' | 'sup'): string {
    const key = `score_${scoreIdx}_${kind}` as keyof Metrique;
    const v = (met as any)[key];
    if (v === null || v === undefined || v === '') return '—';
    // Les seuils sont stockés en DecimalField(4 décimales) → « 50.0000 ».
    // On retire les zéros superflus (jusqu'à 4 décimales utiles), format fr-FR.
    const num = Number(v);
    return Number.isNaN(num)
      ? String(v)
      : num.toLocaleString('fr-FR', { maximumFractionDigits: 4 });
  }

  /**
   * Libellé « unité » d'une métrique pour le tableau des seuils.
   * - Mono-bloc : l'unité de la métrique (ou « — »).
   * - Multi-blocs : la liste « intitulé (unité) » de chaque bloc (principal +
   *   complémentaires), séparée par « / » (ex: « hauteur (m) / recouvrement (%) »).
   */
  metriqueUniteLabel(met: Metrique): string {
    const blocks = met.score_blocks || [];
    if (blocks.length === 0) {
      return (met.unite || '').trim() || '—';
    }
    const fmt = (intitule?: string | null, unite?: string | null, fallback = '') => {
      const i = (intitule ?? '').trim();
      const u = (unite ?? '').trim();
      if (!i) return fallback;
      return u ? `${i} (${u})` : i;
    };
    const labels = [
      fmt(met.bloc_intitule, met.unite, 'Bloc A'),
      ...blocks.map((b, idx) => fmt(b.intitule, b.unite, `Bloc ${String.fromCharCode(66 + idx)}`)),
    ].filter(Boolean);
    return labels.length ? labels.join(' / ') : '—';
  }

  /** Getter/setter pour ngModel du commentaire (basé sur signal). */
  get commentaireOverrideModel(): string { return this.commentaireOverride(); }
  set commentaireOverrideModel(v: string) { this.commentaireOverride.set(v); }

  // ---- Init -------------------------------------------------------------

  ngOnInit(): void {
    this.route.paramMap.subscribe(p => {
      const slug = p.get('slug');
      const idStr = p.get('indicateur_id');
      const yStr = p.get('annee');
      if (slug) this.planSlug.set(slug);
      if (idStr) this.indicateurId.set(Number(idStr));
      if (yStr) this.selectedYear.set(Number(yStr));
      this.loadAll();
    });
  }

  private loadAll(): void {
    const slug = this.planSlug();
    const indId = this.indicateurId();
    if (!slug || !indId) return;

    this.isLoading.set(true);
    this.errorMessage.set(null);

    // Plan
    // Brouillon d'une nouvelle version : suivi de la version en vigueur, en lecture.
    chargerPlansDuSuivi(this.adminService, slug).subscribe({
      next: ({ page, plan, enVigueur }) => {
        this.suiteSuivi.set(plan.suivi_poursuivi_dans ?? null);  // #803
        this.suiviEnVigueur.set(enVigueur);
        this.planId.set(plan.id_pg);
        this.planNom.set(page.nom);
        this.planStatut.set((plan as any).statut ?? null);
        this.lectureSeule.set(plan.peut_saisir_suivis === false || !!enVigueur);
        const fin = planEndYear(plan);  // #672 — prolongation comprise
        if (plan.annee_debut && fin) {
          this.planYearStart.set(plan.annee_debut);
          this.planYearEnd.set(fin);
        }
        this.applyReadonlyState();
      },
    });

    // Indicateur
    this.enjeuService.getIndicateur(indId).subscribe({
      next: (ind: Indicateur) => {
        this.indicateur.set(ind);
        this.hydrateForm();
        this.loadResolvedAndMesures();
      },
      error: () => {
        this.errorMessage.set(this.translate.instant('plans.suivis.indicateur.errors.indicateurNotFound'));
        this.isLoading.set(false);
      },
    });
  }

  private hydrateForm(): void {
    const ind = this.indicateur();
    const fb = this.fb;
    const group: any = {};
    for (const met of ind?.metriques || []) {
      group[`m_${met.id_metrique}`] = [''];
      // #247 — un contrôle par bloc complémentaire (métrique multi-blocs).
      for (const b of ((met as any).score_blocks || [])) {
        group[`m_${met.id_metrique}_b${b.position}`] = [''];
      }
    }
    this.form = fb.group(group);
    // #510 — réactivité du score auto : chaque saisie de métrique bumpe le tick
    // dont dépend `liveAutoScore`. On résouscrit à chaque (ré)hydratation du form.
    this.formSub?.unsubscribe();
    this.formSub = this.form.valueChanges.subscribe(() => this.formTick.update(v => v + 1));
    this.applyReadonlyState();
  }

  /** #375 — Active/désactive les champs de saisie selon `canEnterSuivi` (plan
   *  validé). Appelé après (re)construction du form et à réception du statut. */
  private applyReadonlyState(): void {
    if (!this.form) return;
    if (this.canEnterSuivi()) {
      if (this.form.disabled) this.form.enable({ emitEvent: false });
    } else if (!this.form.disabled) {
      this.form.disable({ emitEvent: false });
    }
  }

  /** Charge le score résolu (auto + override) + les Mesures existantes. */
  /**
   * #859 — Après un échec partiel : relit les mesures du serveur (celles
   * créées avant l'échec y sont) sans toucher au formulaire, pour que le
   * second essai les mette à jour au lieu de les recréer.
   */
  private relireMesures(): void {
    this.fetchAllMesures().subscribe({
      next: (mesures) => {
        this.mesuresByMetrique.clear();
        for (const [metId, ms] of mesures) this.mesuresByMetrique.set(metId, ms);
      },
      error: () => undefined, // la création idempotente (API) évite tout doublon
    });
  }

  private loadResolvedAndMesures(): void {
    const indId = this.indicateurId();
    const year = this.selectedYear();
    if (!indId) return;

    forkJoin({
      resolved: this.enjeuService.getIndicatorResolved(indId, year),
      mesures: this.fetchAllMesures(),
    }).subscribe({
      next: ({ resolved, mesures }) => {
        // Hydrate mesures map
        this.mesuresByMetrique.clear();
        const metById = new Map((this.indicateur()?.metriques || []).map(m => [m.id_metrique, m]));
        const toConfirm = new Set<number>();
        for (const [metId, ms] of mesures) {
          this.mesuresByMetrique.set(metId, ms);
          // #464 — normaliser une valeur CHIFFRE restaurée (« 2.000 ») pour qu'elle
          // corresponde à l'option formatée du select.
          const met = metById.get(metId);
          const restored = (met as any)?.type_metrique_mnemonique === 'CHIFFRE'
            ? this.formatChiffre(ms.valeur) : ms.valeur;

          // #453 — grille discrète : le contrôle porte le NIVEAU, pas le libellé.
          if (met && this.metricSaisieMode(met) !== 'free') {
            const matches = matchingGridLevels(met, restored);
            // Priorité au niveau enregistré ; sinon on le déduit de la valeur.
            let level = ms.niveau ?? (matches.length ? matches[0] : null);
            if (!ms.niveau && matches.length > 1) {
              // Mesure antérieure au champ `niveau` et libellé dupliqué : le
              // palier visé est indevinable, on présélectionne le premier et on
              // demande confirmation plutôt que d'inventer un score.
              toConfirm.add(metId);
              level = matches[0];
            }
            this.form.get(`m_${metId}`)?.setValue(level != null ? String(level) : '');
          } else {
            this.form.get(`m_${metId}`)?.setValue(restored);
          }
          // #247 — restaurer les valeurs par bloc complémentaire.
          const vb = ms.valeurs_blocs || {};
          for (const [pos, val] of Object.entries(vb)) {
            this.form.get(`m_${metId}_b${pos}`)?.setValue(val);
          }
        }
        this.needsLevelConfirmation.set(toConfirm);
        // Hydrate scores
        this.scoreAuto.set(resolved.score_auto);
        this.scoreOverride.set(resolved.score_override);
        this.commentaireOverride.set(resolved.commentaire_override || '');
        this.isOverridden.set(resolved.is_overridden);
        // #510 — l'état « forçage manuel » de l'éditeur reflète l'override
        // sauvegardé (réinitialisé à chaque (ré)chargement d'année).
        this.manualOverride.set(resolved.is_overridden);
        // #424 — l'API resolved renvoie désormais l'id de l'override : on le
        // mémorise pour pouvoir le supprimer lors du repassage en auto.
        this.overrideId.set(resolved.id_indicateur_mesure ?? null);
        // Mode initial : recap si on a déjà au moins une mesure ou un override
        const hasAnyData = mesures.length > 0 || resolved.is_overridden;
        this.mode.set(hasAnyData ? 'recap' : 'edit');
        this.applyReadonlyState();
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set(this.translate.instant('plans.suivis.indicateur.errors.loadFailed'));
        this.isLoading.set(false);
      },
    });
  }

  /** Fetch des Mesures de chaque métrique pour l'année active. */
  private fetchAllMesures() {
    const ind = this.indicateur();
    const year = this.selectedYear();
    const mets = ind?.metriques || [];
    if (!mets.length) return of([] as Array<[number, Mesure]>);
    return forkJoin(
      mets.map((m: Metrique) => this.enjeuService.getMesuresByMetrique(m.id_metrique)),
    ).pipe(
      map((arr: Mesure[][]) => {
        const out: Array<[number, Mesure]> = [];
        const yearOf = (m: Mesure) => anneeDe(m.date_mesure);
        arr.forEach((list, idx) => {
          const met = mets[idx];
          const exact = list.find(m => yearOf(m) === year);
          if (exact) out.push([met.id_metrique, exact]);
        });
        return out;
      }),
    );
  }

  // ---- Actions UI -------------------------------------------------------

  selectYear(year: number): void {
    this.selectedYear.set(year);
    this.loadResolvedAndMesures();
  }

  /** #510 — « Modifier » depuis le récap : ouvre l'éditeur unique en
   *  préservant l'état de forçage manuel précédemment enregistré. */
  editFromRecap(): void {
    this.manualOverride.set(this.isOverridden());
    this.mode.set('edit');
  }

  /** #510 — Bascule de la case « Forcer le résultat manuellement ». À
   *  l'activation, on initialise le score forcé sur le score auto courant
   *  (point de départ cohérent) s'il n'y en a pas déjà un. */
  setManualOverride(force: boolean): void {
    this.manualOverride.set(force);
    if (force && this.scoreOverride() === null) {
      this.scoreOverride.set(this.liveAutoScore());
    }
  }

  /** #510 — le bloc « résultat automatique » est grisé (non retenu) dès que le
   *  forçage manuel est actif, pour ne pas perdre l'utilisateur. */
  autoResultDimmed(): boolean {
    return this.manualOverride();
  }

  goBack(): void {
    this.router.navigate(['/plans', this.planSlug(), 'tableau-de-bord']);
  }

  pickManualScore(score: number): void {
    this.scoreOverride.set(score);
  }

  /**
   * #699 — Efface toute la saisie de l'année active (après confirmation) :
   * mesures des métriques et résultat forcé. La case de l'indicateur redevient
   * vide sur le tableau de bord. On supprime (pas de valeur « vide ») pour que
   * les bilans et graphiques ne comptent plus l'année. Les mesures sont relues
   * côté serveur afin d'effacer TOUTES celles de l'année, pas seulement celle
   * affichée.
   */
  clearSaisie(): void {
    const ind = this.indicateur();
    if (!ind || !this.indicateurId() || !this.canEnterSuivi()) return;
    const year = this.selectedYear();
    const data: ConfirmDialogData = {
      title: this.translate.instant('plans.suivis.indicateur.clear.title', { year }),
      message: this.translate.instant('plans.suivis.indicateur.clear.message', { year }),
      warningText: this.translate.instant('plans.suivis.indicateur.clear.warning'),
      confirmText: this.translate.instant('plans.suivis.indicateur.clear.confirm'),
      cancelText: this.translate.instant('common.actions.cancel'),
      destructive: true,
    };
    this.dialog.open(ConfirmDialogComponent, { width: '500px', data })
      .afterClosed().subscribe((confirmed: boolean) => {
        if (!confirmed) return;
        this.isSaving.set(true);
        const mets = ind.metriques || [];
        const yearOf = (m: Mesure) => anneeDe(m.date_mesure);
        const mesures$ = mets.length
          ? forkJoin(mets.map((m: Metrique) => this.enjeuService.getMesuresByMetrique(m.id_metrique)))
          : of([] as Mesure[][]);
        const overrideId = this.overrideId();
        mesures$.pipe(
          switchMap((lists: Mesure[][]) => {
            const calls: any[] = lists.flat()
              .filter(m => yearOf(m) === year)
              .map(m => this.enjeuService.deleteMesure(m.id_mesure));
            if (overrideId) calls.push(this.enjeuService.deleteIndicateurMesure(overrideId));
            return calls.length ? forkJoin(calls) : of([]);
          }),
        ).subscribe({
          next: () => {
            this.isSaving.set(false);
            this.form.reset();
            this.manualOverride.set(false);
            this.scoreOverride.set(null);
            this.commentaireOverride.set('');
            this.snack.open(
              this.translate.instant('plans.suivis.indicateur.messages.cleared', { year }),
              this.translate.instant('common.actions.close'),
              { duration: 3000 },
            );
            this.loadResolvedAndMesures();
          },
          error: () => {
            this.isSaving.set(false);
            this.snack.open(
              this.translate.instant('plans.suivis.indicateur.errors.clearFailed'),
              this.translate.instant('common.actions.close'),
              { duration: 4000 },
            );
            // Effacement partiel possible : on relit l'état réel du serveur.
            this.loadResolvedAndMesures();
          },
        });
      });
  }

  /** Sauvegarde Mesures (mode auto) + override éventuel. */
  validate(): void {
    const ind = this.indicateur();
    const indId = this.indicateurId();
    const year = this.selectedYear();
    if (!ind || !indId) return;
    // #375 — sécurité : pas d'enregistrement de résultats sur un plan non validé.
    if (!this.canEnterSuivi()) {
      this.snack.open(
        this.translate.instant('plans.suivis.indicateur.readonlyNotValidated'),
        this.translate.instant('common.actions.close'), { duration: 4000 });
      return;
    }

    this.isSaving.set(true);

    // 1) Mesures par métrique — toujours enregistrées (la saisie des métriques
    //    reste possible que le résultat soit auto ou forcé manuellement, #510).
    const mesureCalls: any[] = [];
    // #549 — Ne normaliser la virgule décimale (« 20,6 » → « 20.6 ») QUE pour les
    // valeurs numériques. Un libellé TEXTE doit être stocké verbatim, sinon un
    // libellé contenant une virgule (« Bon, fonctionnel ») est corrompu et ne
    // correspond plus à aucun `score_i_label` au rechargement (dropdown « — »)
    // ni au scoring backend `_value_to_score`.
    const cleanNumeric = (v: any) => String(v).replace(',', '.').trim();
    const cleanText = (v: any) => String(v).trim();
    const isEmpty = (v: any) => v === null || v === undefined || String(v).trim() === '';
    for (const met of ind.metriques || []) {
      const rawValue = this.form.get(`m_${met.id_metrique}`)?.value;
      // #453 — grille discrète : le formulaire porte le NIVEAU choisi. On
      // persiste le niveau (source de vérité du score) ET le libellé/chiffre
      // correspondant, pour que `valeur` reste lisible telle quelle partout
      // ailleurs (récap, exports, historique).
      const pickedLevel = this.metricSaisieMode(met) !== 'free' ? this.selectedLevel(met) : null;
      const value = pickedLevel !== null ? this.gridValueForLevel(met, pickedLevel) : rawValue;
      // Le bloc principal est TEXTE, CHIFFRE ou NUMERIQUE ; seuls les libellés
      // TEXTE échappent à la normalisation virgule.
      const cleanMain = (met as any).type_metrique_mnemonique === 'TEXTE' ? cleanText : cleanNumeric;
      // #247 — valeurs des blocs complémentaires (toujours des seuils numériques).
      const valeurs_blocs: Record<string, string> = {};
      for (const b of ((met as any).score_blocks || [])) {
        const bv = this.form.get(`m_${met.id_metrique}_b${b.position}`)?.value;
        if (!isEmpty(bv)) valeurs_blocs[String(b.position)] = cleanNumeric(bv);
      }
      const existing = this.mesuresByMetrique.get(met.id_metrique);
      // #528 — Aucune valeur saisie (ni principal ni bloc) : si une mesure
      // existait, l'utilisateur a effacé les valeurs → on la supprime pour que
      // la modification soit persistée. Sinon (rien à créer), on ignore.
      if (isEmpty(value) && Object.keys(valeurs_blocs).length === 0) {
        if (existing) mesureCalls.push(this.enjeuService.deleteMesure(existing.id_mesure));
        continue;
      }
      const payload: MesureCreatePayload = {
        id_metrique: met.id_metrique,
        valeur: isEmpty(value) ? '' : cleanMain(value),
        // #453 — null sur une grille libre/NUMERIQUE : le score reste déduit de
        // la valeur (et un ancien niveau est effacé si la grille a changé de type).
        niveau: pickedLevel,
        valeurs_blocs,
        date_mesure: `${year}-12-31`,
      };
      mesureCalls.push(
        existing
          ? this.enjeuService.updateMesure(existing.id_mesure, payload)
          : this.enjeuService.createMesure(payload),
      );
    }

    // 2) Override du RÉSULTAT de l'indicateur (#510) : piloté par la case
    //    « Forcer le résultat manuellement », indépendamment des métriques.
    //    - cochée + score choisi → upsert de l'override ;
    //    - décochée → suppression de l'override existant (retour à l'auto,
    //      action explicite de l'utilisateur, plus d'effet de bord silencieux).
    let indMesCall: any;
    if (this.manualOverride() && this.scoreOverride() !== null) {
      indMesCall = this.enjeuService.upsertIndicateurMesure({
        id_indicateur: indId,
        annee: year,
        score_override: this.scoreOverride(),
        commentaire_override: this.commentaireOverride() || null,
      });
    } else if (this.overrideId()) {
      indMesCall = this.enjeuService.deleteIndicateurMesure(this.overrideId()!);
    } else {
      indMesCall = of(null);
    }

    const mesuresObs = mesureCalls.length ? forkJoin(mesureCalls) : of([]);

    forkJoin([mesuresObs, indMesCall]).subscribe({
      next: () => {
        this.isSaving.set(false);
        this.snack.open(
          this.translate.instant('plans.suivis.indicateur.messages.saved'),
          this.translate.instant('common.actions.close'),
          { duration: 3000 },
        );
        this.loadResolvedAndMesures();
        this.mode.set('recap');
      },
      // #859 — une partie a pu être écrite : le motif, et l'état du serveur
      // relu (identifiants des mesures créées) ; le formulaire reste ouvert.
      error: (err: unknown) => {
        this.isSaving.set(false);
        this.snack.open(
          messageErreur(err, this.translate.instant('plans.suivis.indicateur.errors.saveFailed')),
          this.translate.instant('common.actions.close'),
          { duration: 8000 },
        );
        this.relireMesures();
      },
    });
  }
}
