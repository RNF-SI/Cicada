# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**CICADA** - Web application for managing conservation area management plans, developed for CEN (Conservatoire d'Espaces Naturels) and RNF (Réserves Naturelles de France).

- **Documentation** : point d'entrée [docs/README.md](docs/README.md) ; règles métier par fonctionnalité dans [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md) ; aide utilisateur, exploitant et API dans `documentation/`
- **Repository**: https://github.com/RNF-SI/Cicada

## ⚠️ RÈGLE OBLIGATOIRE : Design System

**Pour TOUTE tâche impliquant le frontend (Angular/SCSS), tu DOIS :**

1. **Consulter le Design System** : [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) avant de coder
2. **Respecter les couleurs** : Utiliser UNIQUEMENT les variables SCSS définies, jamais de valeurs hex directes
3. **Respecter la typographie** : Font Nunito, tailles et poids définis dans `_typography.scss`
4. **Respecter les composants** : Boutons, formulaires, chips selon les spécifications Figma
5. **Respecter l'accessibilité WCAG AA** : Combinaisons texte/fond approuvées uniquement

**Liens Figma de référence :** Voir `FIGMA_LINKS.md` (non versionné) ou contacter l'équipe design pour accéder aux maquettes (Couleurs, Boutons, Formulaires, Tableaux, Accordéons, Autres composants, Iconographie).

**Combinaisons texte/fond autorisées (WCAG AA) :**

| Fond | Texte autorisé |
|------|----------------|
| `#025359` (Primary) | Blanc uniquement |
| `#B74D5D` (Terra Cotta) | Blanc uniquement |
| `#04854B` (Succès) | Blanc uniquement |
| `#E12329` (Erreur) | Blanc uniquement |
| `#FEC180` (Jaune) | Noir `#343433` ou Primary `#025359` |
| `#F5B399` (Orange saumon) | Noir `#343433` ou Primary `#025359` |
| `#C0E3CF` (Vert pâle) | Noir `#343433` ou Primary `#025359` |
| Scores (`#FF7579`, `#FA9965`, `#F7D35C`, `#82DB8A`, `#81C9D8`) | Noir `#343433` uniquement |
| Tags (`#CFF1D3`, `#C1E5EC`, `#FFE6CC`, `#FFC7C9`, `#F9CFBE`, `#E4E4E4`) | Noir `#343433` uniquement |
| Blanc | Primary `#025359`, Noir `#343433`, Gris foncé `#746F6E` |

**NE JAMAIS utiliser :**
- Texte blanc sur fonds clairs (jaune, orange, vert pâle, scores)
- Texte couleur score sur fond blanc (pas assez de contraste)
- `mat.$blue-palette` - utiliser `mat.$cyan-palette`
- Couleurs hex directement - utiliser les variables SCSS

## Technology Stack

### Backend
- Django 5.2 with Django REST Framework 3.18
- PostgreSQL 17+ with PostGIS 3.5+ for spatial data
- Python 3.11+
- Celery + Redis for async tasks (email notifications)

### Frontend
- Angular 22 with TypeScript 6, Node.js 22
  - **Détection de changements** : depuis Angular 22, un composant sans `changeDetection` est en `OnPush`. La migration a posé `ChangeDetectionStrategy.Eager` (l'ancien défaut) sur tous les composants existants ; un nouveau composant qui modifie des champs ordinaires (pas des signaux) doit faire de même, sinon l'affichage ne suit pas.
- Angular Material for UI components
- Leaflet for interactive maps
- **Design System**: Custom SCSS based on Kit UI CICADA (11/2025)
  - **Source de référence**: `KitUI/` (PNG des maquettes)
  - **Status**: ⚠️ 95% complet
  - **Fichiers SCSS** (`frontend/src/assets/scss/`) :
    - `_variables.scss` - Tokens (couleurs, spacing, typography, breakpoints)
    - `_typography.scss` - Styles typographiques + responsive
    - `_responsive.scss` - **Mixins responsive** (breakpoints, containers, grids)
    - `_material-overrides.scss` - Personnalisation Angular Material
    - `_components.scss` - Composants custom (jauges, tuiles, breadcrumb, etc.)
    - `_tables.scss` - Tableaux d'administration responsive
    - `_sites-common.scss` - Styles partagés des pages sites
    - Filtres : composants `shared/components/filters/` (`_filters.scss` supprimé, #592)
  - **Couleurs**: Conformes Kit UI 11/2025
    - Primary: #025359 (Bleu-vert)
    - Secondary: #FEC180 (Jaune), #F5B399 (Orange saumon), #B74D5D (Terra Cotta), #C0E3CF (Vert pâle)
    - Scores: #FF7579, #FA9965, #F7D35C, #82DB8A, #81C9D8
    - Status: #04854B (Succès), #E12329 (Erreur), #FA9965 (Warning), #81C9D8 (Info)
  - **Font**: Nunito (Google Font)
  - **Accessibilité**: WCAG AA compliant - voir [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) pour les règles détaillées
  - **Responsive**: Mobile, Tablet, Desktop
  - **Icônes**:
    - **Uicons by Flaticon**: CDN intégré (Rounded Regular - `fi-rr-*`)
    - **ScoreIconComponent**: Smileys SVG pour scores (very-bad, bad, neutral, good, very-good, no-data)
    - **ActionIconComponent**: Indicateurs d'actions SVG (planned, planned-realized, planned-partial, realized-unplanned, partial-unplanned)
    - Classes utilitaires: `.icon-xs` à `.icon-xxl`, `.icon-primary`, `.icon-btn`, `.icon-circle`
  - **À compléter**:
    - Zebra striping pour tableaux
    - Badge compteur filtres actifs
    - Composant input +/- (fréquence)

### Règles d'utilisation du Design System (IMPORTANT)

**Ces règles doivent être suivies automatiquement pour tout code Angular/SCSS :**

#### Boutons Angular Material
- **Bouton primaire (action principale)**: `mat-flat-button color="primary"`
  - Fond: `$primary-color` (#025359)
  - Texte: blanc
  - Exemple: `<button mat-flat-button color="primary">Créer</button>`

- **Bouton secondaire (action alternative)**: `mat-stroked-button`
  - Bordure: `$primary-color` (#025359)
  - Texte: `$primary-color` (#025359)
  - Au hover: fond `$primary-color`, texte blanc
  - Exemple: `<button mat-stroked-button>Annuler</button>`

- **Bouton tertiaire (action discrète)**: `mat-button`
  - Texte: `$primary-color` (#025359)
  - Sans bordure ni fond
  - Exemple: `<button mat-button>En savoir plus</button>`

- **Tailles**: Ajouter `.btn-sm` ou `.btn-lg` pour les variantes

#### Couleurs à utiliser
| Usage | Variable SCSS | Hex | Ne pas utiliser |
|-------|---------------|-----|-----------------|
| Actions, titres, liens | `$primary-color` | #025359 | Bleu Material (#3f51b5), autres bleus |
| Accent décoratif | `$secondary-yellow` | #FEC180 | - |
| Warnings visuels | `$secondary-orange-salmon` | #F5B399 | - |
| Erreurs bloquantes | `$error-color` | #E12329 | - |
| Succès | `$success-color` | #04854B | - |
| Texte principal | `$black` | #343433 | #000000 |
| Texte secondaire | `$gray-dark` | #746F6E | - |

#### Modales (MatDialog)
- **Largeur standard**: `width: '1300px', maxWidth: '95vw', maxHeight: '90vh'`
- **Éviter**: `width: '600px'` (trop étroit pour les layouts complexes)

#### Configuration du thème Material (CRITIQUE)
Le thème Angular Material est configuré dans `src/styles.scss`:
- **Palette de base**: `mat.$cyan-palette` (la plus proche de #025359)
- **Tokens CSS personnalisés**: Définis dans `:root` pour forcer #025359
- **NE JAMAIS** utiliser `mat.$blue-palette` ou d'autres palettes bleues
- Les tokens spécifiques aux composants (boutons, checkboxes, etc.) sont définis dans `styles.scss` et `_material-overrides.scss`

**Si les boutons/checkboxes affichent une couleur bleue au lieu de #025359:**
1. Vérifier que le thème utilise `mat.$cyan-palette` (pas `mat.$blue-palette`)
2. Vérifier les tokens CSS dans `:root` de `styles.scss`
3. Les overrides sont dans `_material-overrides.scss`

#### Dans les fichiers SCSS de composants
- Toujours importer: `@import 'variables';`
- Utiliser les variables SCSS, jamais les valeurs hex directement
- **Les couleurs sont gérées globalement** - éviter les overrides `!important` dans les composants
- Si absolument nécessaire, utiliser les tokens CSS Material:
```scss
.my-component {
  --mat-button-filled-container-color: #{$primary-color};
  --mat-checkbox-selected-icon-color: #{$primary-color};
}
```

### Composants Angular Réutilisables

Les composants standalone sont dans `frontend/src/app/shared/components/`.

#### `NavigationTileComponent`
**Sélecteur**: `app-navigation-tile`
**Fichiers**: `navigation-tile/`
**Description**: Tuile de navigation avec image de fond, forme de coin arrondi et icône.

```html
<app-navigation-tile
  title="Mes plans de gestion"
  uicon="fi-rr-document"
  link="/plans"
  color="primary"
></app-navigation-tile>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `title` | `string` | `''` | Titre affiché en bas de la tuile |
| `uicon` | `string` | `'fi-rr-folder'` | Icône Flaticon (`fi-rr-*`) ou custom (`custom:icon-name`) |
| `link` | `string` | `'/'` | Route de navigation |
| `color` | `'primary' \| 'salmon' \| 'terra-cotta' \| 'yellow'` | `'primary'` | Couleur de la tuile |

**Assets requis** (dans `assets/images/`):
- `tile-backgrounds/bg-{color}.png` - Fond coloré avec vagues
- `corner-shapes/corner-{color}.png` - Forme de coin avec icône
- `icons/{icon-name}.svg` - Icônes custom (si `uicon` commence par `custom:`)

#### `EllipseIconButtonComponent`
**Sélecteur**: `app-ellipse-icon-button`
**Fichiers**: `ellipse-icon-button/`
**Description**: Bouton ellipse avec icône, configurable en couleur et taille.

```html
<!-- Ellipse primaire avec icône blanche -->
<app-ellipse-icon-button icon="fi-rr-document"></app-ellipse-icon-button>

<!-- Ellipse blanche avec icône primaire, grande -->
<app-ellipse-icon-button
  icon="fi-rr-search"
  ellipseColor="white"
  iconColor="primary"
  size="lg"
></app-ellipse-icon-button>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `icon` | `string` | `'fi-rr-document'` | Classe d'icône Flaticon |
| `ellipseColor` | `EllipseColor` | `'primary'` | Couleur de fond (`primary`, `salmon`, `terra-cotta`, `yellow`, `pale-green`, `white`, `beige`, `gray`, `gray-light`) |
| `iconColor` | `'white' \| 'primary'` | `'white'` | Couleur de l'icône |
| `size` | `'xs' \| 'sm' \| 'md' \| 'lg' \| 'xl'` | `'md'` | Taille de l'ellipse |
| `showBorder` | `boolean` | `true` | Afficher la bordure blanche |
| `showShadow` | `boolean` | `true` | Afficher l'ombre |

#### `ScoreIconComponent`
**Sélecteur**: `app-score-icon`
**Fichiers**: `icons/score-icon.component.*`
**Description**: Icône smiley SVG pour afficher les scores/évaluations.

```html
<app-score-icon level="good" [size]="24"></app-score-icon>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `level` | `'very-bad' \| 'bad' \| 'neutral' \| 'good' \| 'very-good' \| 'no-data'` | `'neutral'` | Niveau de score |
| `size` | `number` | `20` | Taille en pixels |

**Couleurs associées**:
- `very-bad`: #FF7579 (rouge)
- `bad`: #FA9965 (orange)
- `neutral`: #F7D35C (jaune)
- `good`: #82DB8A (vert)
- `very-good`: #81C9D8 (bleu)
- `no-data`: #DADADA (gris)

#### `ActionIconComponent`
**Sélecteur**: `app-action-icon`
**Fichiers**: `icons/action-icon.component.*`
**Description**: Indicateur SVG pour le statut des actions dans les plans de gestion.

```html
<app-action-icon status="planned-realized" [size]="28"></app-action-icon>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `status` | `ActionStatus` | `'planned'` | Statut de l'action |
| `size` | `number` | `28` | Taille en pixels |

**Statuts disponibles**:
- `planned`: Cercle pointillé (action prévue)
- `planned-realized`: Cercle plein + ✓ (prévue et réalisée)
- `planned-partial`: Demi-cercle + ✓ (prévue et partiellement réalisée)
- `realized-unplanned`: Cercle + ✗ (réalisée non prévue)
- `partial-unplanned`: Demi-cercle + ✗ (partiellement réalisée non prévue)

#### `TagComponent` (#296)
**Sélecteur**: `app-tag`
**Fichiers**: `tag/`
**Description**: Tag unifié (pill, sans bordure, padding compact). Remplace `.status-*`, `.score-*`, et les `<mat-chip>` pour les statuts. Issue #296.

```html
<!-- Statut simple -->
<app-tag variant="success" label="Validé"></app-tag>

<!-- Avec icône -->
<app-tag variant="warning" label="En attente" icon="fi-rr-clock"></app-tag>

<!-- Cliquable -->
<app-tag variant="draft" label="Brouillon" [clickable]="true" (click)="onEdit()"></app-tag>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `variant` | `TagVariant` | `'neutral'` | Voir liste ci-dessous |
| `label` | `string` | `''` | Texte du tag |
| `icon` | `string?` | — | Classe Flaticon optionnelle (ex: `'fi-rr-check'`) |
| `size` | `'sm' \| 'md'` | `'md'` | Taille (sm pour tableaux denses) |
| `clickable` | `boolean` | `false` | Active curseur pointer + effet hover |

**Variantes disponibles** (palette pastel Figma « 🧩 Tags » — **texte toujours noir `#343433`**) :

| Variante | Fond | Variable SCSS | Usage |
|----------|------|---------------|-------|
| `success` | #CFF1D3 (vert) | `$tag-green` | Validé, Approuvé, Actif |
| `error` | #FFC7C9 (rouge) | `$tag-red` | Rejeté, Annulé, Expiré, Inactif, Erreur |
| `info` / `primary` | #C1E5EC (cyan) | `$tag-cyan` | Modifié, Utilisateur |
| `warning` / `draft` | #FFE6CC (orange) | `$tag-orange` | Brouillon, En attente, Référent |
| `neutral` | #F9CFBE (saumon) | `$tag-salmon` | Libellé neutre **sans icône** |
| `muted` | #E4E4E4 (gris) | `$tag-gray` | Archivé |
| `score-*` | palette scores | `$score-*` | Scores / priorités |

**Règles** :
- **Texte toujours noir** : les fonds sont pastel pour rester AA avec `$black`. Ne jamais réutiliser `$success-color` / `$error-color` (couleurs pleines, texte blanc) pour un tag.
- **Icône uniquement sur les statuts principaux** où couleur + icône font sens. Sinon → `neutral` sans icône, « afin de ne pas multiplier les icônes et les couleurs » (annotation Figma).
- **Source de vérité des couleurs + icônes** : `shared/utils/tag-icons.ts` (`PLAN_STATUS_TAG`, `VALIDATION_STATUS_TAG`, `USER_ROLE_TAG`, `USER_STATUS_TAG`, `LOG_LEVEL_TAG` + helpers `getPlanStatusTag()`…). Ne pas redéfinir un mapping statut→couleur dans un composant : importer depuis ce fichier.
- **Deux catégories sans tag du tout** (annotation Figma « ne pas utiliser de composant tag/chips, mettre simplement le libellé en texte normal ») : le **type d'aire protégée** (RNN, RNR, PNR, ENS…) et la **référence d'un site / d'un organisme** (code INPN).
- Vérifier qu'une icône existe bien dans le set Uicons Rounded Regular **2.6.0** (chargé par `index.html`) avant de l'utiliser : le nom de la maquette ne correspond pas toujours à un glyphe réel (ex. `fi-rr-file-check` n'existe pas → `fi-rr-memo-circle-check`).
- Pas de bordure par défaut ; pas de hover si `clickable=false`
- Combinaisons WCAG AA respectées — voir [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md)

#### `EuFundingNoticeComponent`
**Sélecteur**: `app-eu-funding-notice` — **Fichiers**: `eu-funding-notice/`
Bloc marque officiel UE + LIFE BIODIV'FRANCE (`assets/images/bloc-marque-ue-life-biodiv.jpg`, ne pas recomposer les logos) + mention UE **obligatoire** (clé `euFunding.disclaimer`) dans un encart délimité. Obligation contractuelle du financement LIFE : toute modification du texte ou du visuel doit être validée par la coordination communication du LIFE BIODIV'FRANCE. Affiché en pied de page de l'accueil.

#### `HeaderComponent`
**Sélecteur**: `app-header`
**Fichiers**: `header/`
**Description**: Barre de navigation principale de l'application.

```html
<app-header></app-header>
```

### Kit UI Components (issues #298-#304)

Composants issus de la revue design 05/2026, à utiliser à la place des composants Material équivalents pour respecter le kit UI.

#### `SearchBarComponent` (#298)
**Sélecteur**: `app-search-bar` — **Fichiers**: `search-bar/`

Barre de recherche unifiée avec 2 variantes. Texte d'aide AVANT le champ (accessibilité).

```html
<!-- Auto-filtre (défaut) -->
<app-search-bar [(value)]="query" placeholder="Rechercher un site..."></app-search-bar>

<!-- Manuel avec bouton -->
<app-search-bar
  mode="manual"
  helpText="Entrez au moins 2 caractères"
  placeholder="Rechercher un plan..."
  (search)="onSearch($event)">
</app-search-bar>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `mode` | `'auto' \| 'manual'` | `'auto'` | `auto` filtre instantané, `manual` avec bouton |
| `value` | `string` | `''` | Two-way binding |
| `placeholder` | `string` | `''` | Placeholder du champ |
| `helpText` | `string?` | — | Texte d'aide AVANT le champ |
| `ariaLabel` | `string` | `'Rechercher'` | Label lecteur d'écran |
| `disabled` | `boolean` | `false` | — |

Outputs : `valueChange`, `search` (manuel), `cleared`.

#### `CheckboxComponent` (#299)
**Sélecteur**: `app-checkbox` — **Fichiers**: `checkbox/`

Checkbox custom (carré arrondi, **sans cercle Material**). Compatible Reactive Forms.

```html
<app-checkbox [(checked)]="agreed" label="J'accepte"></app-checkbox>
<app-checkbox [(checked)]="copy" label="Sites associés" mention="Copie les associations site-plan"></app-checkbox>
<app-checkbox formControlName="active" label="Site actif"></app-checkbox>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `checked` | `boolean` | `false` | Two-way binding |
| `label` | `string` | `''` | Label principal |
| `mention` | `string?` | — | Texte mention sous le label |
| `disabled` | `boolean` | `false` | — |

#### `FormFieldComponent` (#300)
**Sélecteur**: `app-form-field` — **Fichiers**: `form-field/`

Wrapper pour champs compacts : label **au-dessus** du champ, asterisque rouge si requis, état erreur. Plus dense que Material.

```html
<app-form-field label="Nom du site" [required]="true">
  <input type="text" formControlName="name" />
</app-form-field>

<app-form-field
  label="Surface (ha)"
  helpText="Saisissez un nombre entier"
  suffix="ha"
  [error]="form.controls.surface.touched && form.controls.surface.errors?.['min'] ? 'La surface doit être ≥ 0' : null">
  <input type="number" formControlName="surface" />
</app-form-field>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `label` | `string` | `''` | Label au-dessus du champ |
| `required` | `boolean` | `false` | Ajoute astérisque rouge — toujours `[required]="true"` : l'attribut nu vaut `""` et casse le build de production (AOT strict), sans que Jest ni `tsc` le voient |
| `helpText` | `string?` | — | Aide ENTRE label et champ |
| `error` | `string \| null` | — | Message d'erreur (active l'état erreur) |
| `suffix` | `string?` | — | Suffixe (ex: 'ha', '€') |

Le `<input>`/`<select>`/`<textarea>` est projeté dans le composant — utiliser `formControlName` ou `ngModel` directement sur l'élément projeté.

#### `StepperComponent` (#301)
**Sélecteur**: `app-stepper` — **Fichiers**: `stepper/`

Stepper pour processus multi-étapes (import en masse, etc.).

```html
<app-stepper
  [steps]="[
    { id: 1, label: 'Fichier', completed: true },
    { id: 2, label: 'Correspondance', completed: true },
    { id: 3, label: 'Vérification' },
    { id: 4, label: 'Résultats' }
  ]"
  [currentStep]="3"
  (stepClick)="goToStep($event)">
</app-stepper>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `steps` | `StepperStep[]` | `[]` | `{ id, label, completed? }` |
| `currentStep` | `string \| number` | `1` | Étape active (ID ou index 1-based) |
| `allowGoBack` | `boolean` | `true` | Étapes complétées cliquables |

#### `EntityTileComponent` (#302)
**Sélecteur**: `app-entity-tile` — **Fichiers**: `entity-tile/`

Tuile compacte pour site / utilisateur / organisme (vue d'ensemble plan, modales).

```html
<app-entity-tile
  icon="fi-rr-marker"
  name="Réserve Naturelle du Lac de Remoray"
  subtitle="Réserves Naturelles de France">
  <button tileAction class="link-default">Demander l'accès</button>
</app-entity-tile>

<app-entity-tile icon="fi-rr-user" name="Marie Dupont" subtitle="marie@test.fr" [clickable]="true" (tileClick)="open()">
  <app-tag tileAction variant="warning" label="Référent" />
</app-entity-tile>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `icon` | `string` | `'fi-rr-document'` | Classe Flaticon |
| `name` | `string` | `''` | Nom principal (bold) |
| `subtitle` | `string?` | — | Sous-info (gris foncé) |
| `clickable` | `boolean` | `false` | Active hover + cursor + tileClick |

Action à droite via `<element tileAction>` (slot).

#### `AccordionComponent` (#303)
**Sélecteur**: `app-accordion` — **Fichiers**: `accordion/`

Accordéon générique avec chevron haut/bas conforme #297. 4 variantes (default, enjeu, fcr, subtle), 3 tailles (sm, md, lg).

```html
<app-accordion title="Détails du protocole">
  <p>Contenu déplié...</p>
</app-accordion>

<app-accordion variant="enjeu" title="Enjeu 3 : Préservation" [(expanded)]="isOpen">
  <i accordionIcon class="fi fi-rr-mountains"></i>
  <button accordionActions class="icon-btn-flat" (click)="onEdit($event)">
    <i class="fi fi-rr-pencil"></i>
  </button>
  <p>Détails…</p>
</app-accordion>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `title` | `string` | `''` | Titre header |
| `variant` | `'default' \| 'enjeu' \| 'fcr' \| 'subtle'` | `'default'` | Style visuel |
| `size` | `'sm' \| 'md' \| 'lg'` | `'md'` | Espacement |
| `expanded` | `boolean` | `false` | État (two-way binding via expandedChange) |
| `disabled` | `boolean` | `false` | — |

Slots : `[accordionIcon]` (icône à gauche du titre), `[accordionActions]` (boutons à droite, à côté du chevron), corps par défaut.

#### `AnchorNavComponent` (#304)
**Sélecteur**: `app-anchor-nav` — **Fichiers**: `anchor-nav/`

Navigation interne par ancres : boutons tertiaires bleu-vert séparés par `/`. Scroll smooth automatique vers la section.

```html
<app-anchor-nav
  [items]="[
    { id: 'overview', label: 'Vue d\'ensemble' },
    { id: 'info', label: 'Informations' },
    { id: 'organismes', label: 'Organismes' },
    { id: 'users', label: 'Utilisateurs' },
    { id: 'plans', label: 'Plans de gestion' }
  ]"
  [activeId]="currentSection">
</app-anchor-nav>
```

| Input | Type | Défaut | Description |
|-------|------|--------|-------------|
| `items` | `AnchorNavItem[]` | `[]` | `{ id, label, icon? }` |
| `activeId` | `string?` | — | ID de l'item actif (mise en évidence) |
| `scrollOnClick` | `boolean` | `true` | Scroll smooth automatique vers `#id` |

Les sections cibles doivent avoir un `id` correspondant (ex: `<section id="overview">...`).

### Bibliothèque de graphiques (`shared/components/charts/`)

Composants graphiques **standalone, data-driven, sans dépendance externe** (SVG maison), issus de la page Figma « Graphiques » (kit UI). Palette du design system uniquement. Importer via le barrel `shared/components/charts`. Utilisés par la page **Bilan de la gestion** (`features/plans/suivis/plan-bilan.component`).

| Composant | Sélecteur | Rôle |
|-----------|-----------|------|
| `ChartCardComponent` | `app-chart-card` | Tuile graphique (titre capitales + sous-titre + slot `[cardActions]`). `[accent]="true"` = fond vert pâle. |
| `ChartLegendComponent` | `app-chart-legend` | Légende (pastille aplat/motif + libellé + valeur). `[inline]` pour disposition horizontale. |
| `DonutChartComponent` | `app-donut-chart` | Donut évidé : `[slices]` (`DonutSlice[]`), infobulle au survol, légende, motifs hachurés. |
| `BarChartComponent` | `app-bar-chart` | Barres `mode="simple\|stacked\|grouped"`, grille Y « propre », motifs par segment. |
| `LineChartComponent` | `app-line-chart` | Courbes + bande de confiance (min–max pointillé + écart-type ombré). |
| `RadarChartComponent` | `app-radar-chart` | Radar avec fond dégradé arc-en-ciel, grille graduée, points colorés par score. |

**Motifs (hachures / croix / points)** : chaque `DonutSlice`/`BarSegment` accepte `pattern?: 'solid'\|'hatch'\|'cross'\|'dots'` (aplat blanc + traits de la couleur). `ChartDefsComponent` (`<svg:g ccdChartDefs [defs]="…">`) génère les `<pattern>` uniques par instance via `PatternRegistry`.

**Helpers** (`chart.types.ts`) : `SCORE_PALETTE` (0..5), `scoreColor(v)` (couleur du score le plus proche), `nextChartUid()`.

**Planification annuelle ajustée (#794)** : le prévu du Bilan (budget, jours, croisé prévu × réalisé, niveau global) est celui de la planification ajustée.

**Séries par année du Bilan** : les graphiques « évolution » sont alimentés par `GET /api/plans/realisations/bilan-series/{plan_id}/` (`RealisationService.bilanSeries()`), aligné sur `years` (plan.annee_debut..annee_fin), filtrable par `?enjeu_id=` :
- `indicateurs_evolution` : `mean`/`min`/`max`/`std` des scores d'indicateurs par année (dernière mesure de chaque métrique dans l'année) → `LineChartComponent` + bande de confiance
- `rh_par_annee` : `previsionnel`/`realise` (jours) par année → `BarChartComponent` mode `grouped` (cohérent avec les totaux RH de `/bilan/`)
- `actions_par_annee.niveaux` : counts par niveau × année → `BarChartComponent` mode `stacked`
Ces tuiles ne s'affichent qu'en portée **Global / Mi-parcours** (masquées en Annuel).

**Filtres du Bilan (#753)** — partagés par `/bilan/`, `/bilan-indicateurs/` et `/bilan-series/`, règles dans `apps/plans/bilan_filtres.py` (ne pas les réécrire dans une vue) : `?enjeu_id=1,2` (choix multiple ; une action ou un indicateur se rattache à ses enjeux par les **deux branches**, NE → OLT et RA → OO → enjeu / FCR ; `by_enjeu` ne garde que les enjeux choisis), `?organisme_id=` (actions ventilées à l'organisme — budget, ou temps de travail par ligne / poste — et budget / RH de **leur seule part**, lus dans les cellules des exports `build_action_finance()`), `?types=ETAT,PRESSION` (onglet Indicateurs : état et pression par défaut, les indicateurs de réponse restent hors du Bilan). `/bilan/` renvoie aussi `enjeux` (liste stable du plan, `code` « Enjeu n » / « FCR n » via `_manual_rank_map()`, comme l'arborescence) et `organismes` : les options des filtres ne dépendent pas du résultat filtré. Les graphiques désignent les enjeux par ce `code`, le nom en infobulle (`title` de `BarDatum` / `RadarAxis`).

**Totaux du Bilan (#865)** : budget et temps de travail de `/bilan/` et `rh_par_annee` de `/bilan-series/` se lisent dans les cellules des exports (`bf.budget_rh()` / `bf.rh_par_annee()` → `build_action_finance()`), filtrés ou non — jamais de calcul propre dans la vue (il comptait zéro pour les modes « + type de poste » et la programmation globale). Le prévu ne compte que les années suivies (+ la période des actions globales hors vue annuelle). Verrouillé par `tests/integration/test_api_bilan_totaux.py` (6 modes du jeu d'essai = mêmes totaux, réalisé = export budget suivi).

## Documentation utilisateur, administrateur et API (`documentation/`)

Site statique **MkDocs Material** dans [`documentation/`](documentation/README.md), habillé à la charte (`docs/stylesheets/cicada.css`, valeurs de `_variables.scss`). Trois onglets : **Guide utilisateur** (la notice d'utilisation, reprise à l'identique de la notice PDF — texte, tableaux, encadrés, 64 figures en WebP 300 dpi dans `docs/assets/figures/`), **Administration technique** (guides d'exploitation : installation, infrastructure, releases, référentiels, emails, connexion GeoNature, Matomo, hub, champs additionnels — `documentation/docs/administration/`, source unique depuis #743 ; `docs/` garde un renvoi et les guides développeur), **API** (pages rédigées + référence générée).

- **Servie par chaque instance sous `/aide/`** : construite dans le stage `docs` de `frontend/Dockerfile` et copiée dans `htdocs/aide/` de l'Apache du conteneur frontend. Aucun réglage de vhost : le `ProxyPass /` existant suffit. Le routage Angular exclut `/aide/` (`httpd.conf` + `.htaccess`). Lien « Aide » dans l'en-tête (`header.help`).
- ⚠ **Le contexte de build de l'image frontend est la racine du dépôt** (`context: .`, `file: frontend/Dockerfile`), pour embarquer `documentation/`. Les exclusions sont dans `frontend/Dockerfile.dockerignore` (BuildKit), pas dans le `.dockerignore` racine.
- **Dev** : `docker compose up docs` (http://localhost:8001, rechargement à chaud), ou `cd documentation && mkdocs serve`. Le dev server Angular proxifie `/aide` vers ce service.
- **CI** : job `docs-build` (`mkdocs build --strict`) — un lien ou une ancre cassés font échouer le build, comme dans l'image.
- **Swagger en iframe (#744)** : `swagger-ui-tag` affiche Swagger UI dans une iframe ; l'Apache du conteneur frontend pose donc `X-Frame-Options: SAMEORIGIN` sous `/aide/` (et `DENY` partout ailleurs, via `SetEnvIf`, un `Header` dans `<Directory …/aide>` ne l'emportant pas). Vérifié en CI par `scripts/check-doc-frame-headers.sh <site construit>`.
- **Référence de l'API** : `drf-spectacular` est branché (`/api/schema/`, `/api/docs/`, **ouverts sans connexion** depuis #750 — le navigateur n'envoie jamais le JWT à cette page ; les appels restent protégés, jeton via « Authorize »). Le site se construit sans Django : le schéma est **committé** dans `documentation/docs/api/openapi.json` et **découpé par domaine** dans `documentation/docs/api/openapi/<domaine>.json` (`documentation/tools/split_openapi.py`, découpage par préfixe d'URL ; un chemin hors domaine est signalé). Chaque page de `docs/api/` (plans, arborescence, actions-suivi, …) = texte d'usage + `<swagger-ui src="openapi/<domaine>.json"/>`. **Après tout changement d'endpoint, relancer `scripts/export-openapi.sh`** et committer les JSON. Toute vue DRF doit être décrite par un serializer ou un `@extend_schema` : une vue « unable to guess serializer » est **absente** du schéma.
- **Ajouter une page** : fichier Markdown dans le dossier de la notice concernée + entrée dans `nav:` de `mkdocs.yml`. Figures : `<figure markdown="span">` + `<figcaption>` ; encadrés « 💡 » : `!!! tip "Titre"`. Garder la numérotation des sections et des figures de la notice (les renvois « § x.y » sont des liens).

## Common Development Commands

### Project Setup (Current Implementation)

```bash
# 1. Copier le fichier d'environnement (optionnel, des valeurs par défaut existent)
cp .env.example .env

# 2. Lancer tous les services
docker compose up -d

# 3. (Optionnel) Créer les données de test
docker compose exec web python manage.py seed_testdata
```

> **Multi-instances / exploration fédérée (#636)** : pour faire tourner deux instances CICADA et le hub côte à côte, ne pas lancer `docker compose` à la main — utiliser `scripts/federation.sh up`. Voir la section « Exploration fédérée » plus bas et [docs/MULTI_INSTANCE_LOCAL.md](docs/MULTI_INSTANCE_LOCAL.md). ⚠️ Lancer `docker-compose.hub.yml` sans son nom de projet détruit le conteneur de la base de l'instance principale.

**Ce qui est lancé automatiquement :**
- PostgreSQL avec PostGIS + création des schémas (dont `taxonomie` et `ref_habitats`)
- Redis (cache + broker Celery)
- Django : migrations, import nomenclatures, **import HabRef**, **import TaxRef**, création superuser, collectstatic, runserver
- Frontend Angular : npm install + serveur de développement
- Celery worker + beat (tâches asynchrones)
- Mailpit (capture des emails en dev)

**Pour accélérer le démarrage en dev/tests**, ajouter `TAXREF_IMPORT_OPTS=--lite` dans `.env` (~8k taxons au lieu de ~700k). Voir [documentation/docs/administration/referentiels.md](documentation/docs/administration/referentiels.md).

**⚠️ Conflit de ports :** Si un service tourne déjà sur votre machine, modifiez le port externe correspondant dans `.env` :
```bash
# Serveur web (Apache, Nginx) déjà sur le port 80
FRONTEND_PORT=8080

# Port 8000 déjà utilisé
DJANGO_PORT=8001

# PostgreSQL local déjà sur 5432
POSTGRES_EXTERNAL_PORT=5433

# Redis local déjà sur 6379
REDIS_EXTERNAL_PORT=6380
```
Ces variables ne changent que le port exposé sur la machine hôte. Les conteneurs Docker communiquent entre eux sur les ports internes par défaut.

### Development

```bash
# Backend (via Docker)
docker compose exec web python manage.py runserver

# Database migrations
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate

# Create superuser
docker compose exec web python create_superuser.py

# Create test data (Django management command)
docker compose exec web python manage.py seed_testdata          # Create all test data
docker compose exec web python manage.py seed_testdata --reset  # Remove test data
docker compose exec web python manage.py seed_testdata --dry-run # Preview changes
docker compose exec web python manage.py seed_testdata --only=users,plans  # Selective seeding

# Import/Update nomenclatures (reference data - lancé automatiquement au démarrage)
docker compose exec web python manage.py import_nomenclatures                 # Import (skip si déjà fait)
docker compose exec web python manage.py import_nomenclatures --force         # Upsert (ajouter + mettre à jour)
docker compose exec web python manage.py import_nomenclatures --force --prune # Upsert + supprimer les obsolètes

# Import référentiels INPN (voir documentation/docs/administration/referentiels.md pour le détail)
docker compose exec web python manage.py import_habref                 # HabRef (auto au démarrage)
docker compose exec web python manage.py import_taxref                 # TaxRef v18 complet (~700k taxons)
docker compose exec web python manage.py import_taxref --lite          # TaxRef allégé (~8k taxons, pour dev/tests)
docker compose exec web python manage.py import_taxref --taxref-version 17    # Version spécifique
docker compose exec web python manage.py import_taxref --force         # Forcer le rechargement
docker compose exec web python manage.py refresh_taxref_views          # Rafraîchir vues matérialisées

# Test nomenclatures import
docker compose exec web python test_nomenclatures.py

# Access Django shell
docker compose exec web python manage.py shell
```

### Logging

```bash
# Logs en temps réel (filtrés sur les requêtes et erreurs)
docker compose logs -f web | grep -E "(Request|AUDIT|ERROR)"

# Tous les logs en temps réel
docker compose logs -f web
```

**Configuration des logs** (variables d'environnement) :
- `LOG_LEVEL` : Niveau de log (DEBUG, INFO, WARNING, ERROR) - défaut: INFO
- `LOG_DIR` : Répertoire des logs - défaut: /app/logs
- `LOG_SQL` : Activer les logs SQL (true/false) - défaut: false

**Fichiers de logs** (production uniquement) :
- `django.log` : Logs généraux
- `error.log` : Erreurs uniquement
- `audit.log` : Actions utilisateur (POST/PUT/DELETE)

Ces fichiers sont écrits par plusieurs processus (gunicorn, Celery) : la rotation se fait sur l'hôte (`/etc/logrotate.d/cicada`, `copytruncate`), les handlers sont des `WatchedFileHandler` (#846 — chaque `RotatingFileHandler` faisait sa propre rotation). Journaux Docker bornés par l'ancre `x-journaux` des compose livrés (5 × 10 Mo), worker Celery borné (`CELERY_CONCURRENCY`, défaut 2 ; 100 tâches / 1 Go par processus), `stop_grace_period` 60 s (worker) / 30 s (web, base) — vérifié par `packaging/tests/test_compose_paquet.py`.

Les erreurs (`apps`, `django.request`, `celery`) vont **aussi** en base (`ErrorLog`, handler `db_errors`), lue par la page *Administration › Logs d'erreur* — y compris en production (#848 : `production.py` remplaçait les listes de handlers et la page restait vide). Le fil d'écriture du handler renaît dans chaque processus (workers Celery en prefork).

**Correlation ID** : Chaque requête HTTP reçoit un UUID unique (`X-Correlation-ID`) propagé dans tous les logs pour faciliter le debugging.

### ⚠️ Architecture Seeders (Pour Développeurs)

> **Attention** : Cette section concerne l'architecture interne du système de données de test. Réservé aux développeurs.

La commande `seed_testdata` utilise une architecture modulaire avec des seeders indépendants :

```
backend/apps/core/management/commands/
├── seed_testdata.py              # Orchestrateur (~300 lignes)
└── seeders/
    ├── __init__.py               # Registry + validation des dépendances
    ├── base.py                   # Classe abstraite BaseSeeder
    ├── context.py                # SeederContext (partage de données)
    ├── signals.py                # Gestion centralisée des signaux (28)
    ├── modules_seeder.py         # 4 modules
    ├── groups_seeder.py          # 4 groupes Django
    ├── organismes_seeder.py      # 26 organismes (dont réseau CEN + bureau d'études #718)
    ├── sites_seeder.py           # 7 sites avec géométries PostGIS
    ├── users_seeder.py           # 17 utilisateurs (dont rédacteur externe #718)
    ├── plans_seeder.py           # 9 plans de gestion + chaînes de versions
    ├── suivi_versions_seeder.py  # 2 chaînes v1 → v2 au même rang : le suivi suit (#803)
    ├── plans_complets_seeder.py  # plans réalistes : financeurs, types complémentaires, planification ajustée, appariements
├── ventilation_plans_seeder.py  # 6 plans « Ventilation — … » (1 par mode) + 6 jumeaux validés (#720)
    ├── pending_users_seeder.py   # 3 PendingUser
    ├── validation_requests_seeder.py  # 32 demandes de validation
    ├── notifications_seeder.py   # 21+ notifications
    ├── error_logs_seeder.py      # 8 logs d'erreur
    └── activity_logs_seeder.py   # 25+ logs d'activité
```

**Composants clés :**

| Composant | Description |
|-----------|-------------|
| `BaseSeeder` | Classe abstraite avec `seed()`, `reset()`, `get_dry_run_summary()` |
| `SeederContext` | Partage de données entre seeders (`set()`, `get()`, `require()`) |
| `signals_disabled()` | Context manager pour désactiver les 28 signaux pendant le seeding |
| `SEEDER_CLASSES` | Liste ordonnée par dépendances (tri topologique) |

**Graphe de dépendances :**
```
modules, groups, organismes (indépendants)
    │  (Note: les nomenclatures sont importées séparément via `python manage.py import_nomenclatures`)
    │
    ├── sites (deps: organismes)
    ├── users (deps: organismes, sites, groups)
    ├── pending_users (deps: organismes)
    ├── plans (deps: users, sites)
    ├── validation_requests (deps: users, sites, plans, organismes)
    ├── notifications (deps: users, sites, plans, organismes, validation_requests)
    ├── error_logs (deps: users)
    └── activity_logs (deps: users, sites, plans, organismes, validation_requests)
```

**Option `--only` :** Permet un seeding sélectif avec résolution automatique des dépendances.
```bash
# Crée uniquement users et plans (+ leurs dépendances automatiquement)
docker compose exec web python manage.py seed_testdata --only=users,plans
```

**Base neuve (CI)** : les signaux étant coupés, `seed_testdata` reconstruit lui-même l'index de recherche dès que `plans` est seedé (sinon l'exploration ne trouve rien), et crée la configuration de l'instance **avant** de dater l'acceptation des CGU des comptes de test (créée après, elle daterait ses CGU d'après eux et la fenêtre d'acceptation couvrirait chaque page E2E). Verrouillé par `tests/apps/core/test_seed_cgu.py`.

**Ajouter un nouveau seeder :**
1. Créer `seeders/mon_seeder.py` héritant de `BaseSeeder`
2. Définir `name` et `dependencies`
3. Implémenter `seed()`, `reset()`, `get_dry_run_summary()`
4. Ajouter la classe dans `SEEDER_CLASSES` de `__init__.py`

### Testing

> **Documentation complète** : Voir [`docs/TESTING.md`](docs/TESTING.md) pour le guide détaillé des tests.

#### Résumé de la couverture

| Stack | Framework | Où |
|-------|-----------|----|
| Backend | pytest + pytest-django + Factory Boy | `backend/tests/` |
| Frontend (unitaires) | Jest + jest-preset-angular | `frontend/src/**/*.spec.ts` |
| Frontend (E2E) | Playwright | `frontend/e2e/tests/` |
| Hub d'exploration fédérée | pytest + pytest-django | `hub/tests/` |
| Paquet Debian | pytest | `packaging/tests/` |

Ne pas écrire de nombre de tests dans la documentation : il périme en quelques semaines. Ordre de grandeur au 27/11/2026 : 3 700 backend, 3 200 frontend, 500 E2E, 140 hub.

Le hub ayant son propre projet, sa suite se lance à part :

```bash
docker compose -f docker-compose.hub.yml --env-file .env.hub exec hub pytest
# ou, avec les deux suites de la fédération d'un coup :
scripts/federation.sh test
```

#### Filet « perte de données » (`backend/tests/integrite/`)

Plan complet (`construire_plan_complet()`) + inventaire de toutes les lignes métier (`inventaire()` / `ecarts()`) : l'aller-retour `GET` → `PATCH`/`PUT` d'une ressource ne doit rien perdre, une année ou un organisme qui porte un suivi ne quitte pas la programmation (400), une erreur en fin d'enregistrement ne laisse rien à moitié supprimé (serializers d'écriture en `@transaction.atomic`), un `PUT` qui omet une liste imbriquée ne la vide pas (`SansValeurParDefautEnMiseAJourMixin`, `apps/core/serializer_mixins.py`). Le **canari** (`test_canari.py`) sème des valeurs repères dans chaque champ sensible et vérifie qu'aucune ne sort vers l'exploration d'un autre organisme ni vers le hub — il voit une clé nouvelle que personne n'a pensé à ajouter à `CLES_SENSIBLES` (cas de `operation_annee_globale`, #735) ; le hub élague aussi lui-même ces données à l'ingestion (`CLES_DE_GESTION`, `hub/apps/index/federation.py`). Toute nouvelle suppression en cascade (`cascades_relues.txt`) ou migration sans retour (`migrations_irreversibles.txt`) doit être relue et ajoutée à sa liste. **La programmation d'une action se met à jour en place** (`OperationCreateSerializer._maj_operation_annees`) : ne jamais revenir à « supprimer puis recréer » les `OperationAnnee`, le suivi part en cascade. `seed_testdata` refuse les réglages de production (`--instance-de-production` pour une instance de démonstration). Voir `docs/TESTING.md`.

#### Backend (pytest)

```bash
# Via Docker (recommandé)
docker compose exec web pytest tests/

# Avec couverture HTML
docker compose exec web pytest tests/ --cov=apps --cov-report=html

# Tests unitaires uniquement
docker compose exec web pytest tests/ -m unit

# Tests d'intégration uniquement
docker compose exec web pytest tests/ -m integration

# Un fichier spécifique
docker compose exec web pytest tests/integration/test_api_users.py -v

# Un test spécifique
docker compose exec web pytest tests/integration/test_api_users.py::TestUsersListEndpoint -v
```

**Structure des tests backend :**
```
backend/tests/
├── factories/           # Factory Boy (UserFactory, PlanGestionFactory, ActivityLogFactory, etc.)
├── apps/               # Tests unitaires
│   ├── users/          # test_models.py, test_permissions.py, test_middleware.py
│   ├── plans/          # test_views.py, test_filters.py
│   ├── core/           # test_activity.py (model, service, API, signals)
│   └── notifications/  # test_email_integration.py (tests envoi email réel)
└── integration/        # Tests API
    ├── test_api_auth.py
    ├── test_api_users.py
    ├── test_api_org_sites.py
    ├── test_api_plans.py
    └── test_site_duplicates.py  # Détection doublons INPN et noms similaires
```

#### Tests d'intégration email (Mailpit)

> **Documentation complète** : Voir [`documentation/docs/administration/email.md`](documentation/docs/administration/email.md)

En développement, **Mailpit** capture tous les emails (interface web : http://localhost:8025).

```bash
# Démarrer les services (inclut Mailpit)
docker compose up -d

# Lancer les tests d'intégration email (utilisent Mailpit automatiquement)
docker compose exec web pytest tests/apps/notifications/test_email_integration.py -m email_integration -v

# Tester manuellement l'envoi d'un email
docker compose exec web python manage.py shell -c "
from django.core.mail import send_mail
send_mail('Test', 'Message de test', 'noreply@cicada.fr', ['test@example.com'])
print('Email envoyé! Voir http://localhost:8025')
"
```

**Tests disponibles :**
- `TestNotificationEmailIntegration` : welcome, validation_request, account_deactivated, site_association
- `TestRegistrationEmailIntegration` : pending, approved, rejected
- `TestFullWorkflowEmailIntegration` : workflow complet inscription, accès site
- `TestEmailTemplatesIntegration` : test des 15 types de notifications

#### Frontend (Jest)

```bash
cd frontend

# Tous les tests
npm test

# Mode watch (développement)
npm run test:watch

# Avec couverture
npm run test:coverage
```

**Exemples de suites frontend :**
- `auth.service.spec.ts` - Login, logout, tokens, rôles, impersonation
- `auth.guard.spec.ts` - authGuard, roleGuard, adminGuard, guestGuard
- `auth.interceptor.spec.ts` - Injection token, refresh 401
- `deactivate-user-modal.component.spec.ts` - Modal de désactivation utilisateur
- `score-icon.component.spec.ts` - Composant ScoreIcon
- `action-icon.component.spec.ts` - Composant ActionIcon
- `navigation-tile.component.spec.ts` - Composant NavigationTile

#### Frontend E2E (Playwright)

```bash
cd frontend

# Tous les tests E2E (headless)
npm run e2e

# Interface visuelle Playwright
npm run e2e:ui

# Tests visibles dans le navigateur
npm run e2e:headed

# Mode debug
npm run e2e:debug
```

**Prérequis** : Stack Docker en cours (`docker compose up -d`) + données de test (`seed_testdata`).

**Principaux fichiers E2E (liste non exhaustive) :**

*Authentication & Access :*
- `auth/login.spec.ts` - Login valide/invalide, champs vides, returnUrl
- `auth/logout.spec.ts` - Déconnexion, suppression tokens
- `auth/register.spec.ts` - Inscription, validation, email doublon
- `access/role-access.spec.ts` - Contrôle d'accès par rôle, redirection referent/user
- `access/data-scope.spec.ts` - Scope données par organisme, isolation users/sites

*Admin :*
- `admin/users-list.spec.ts` - Liste utilisateurs, recherche, filtres
- `admin/users-actions.spec.ts` - Activation/désactivation, assign site
- `admin/users-sites.spec.ts` - Associations sites/plans
- `admin/sites-list.spec.ts` - Liste sites, recherche, filtres
- `admin/sites-crud.spec.ts` - Création site, validation formulaire
- `admin/sites-orgs.spec.ts` - Liens organismes/sites
- `admin/validations.spec.ts` - Liste, filtres, approbation
- `admin/validation-workflow.spec.ts` - Workflow multi-utilisateurs : demande → vue admin → approbation/rejet → vérification
- `admin/organismes.spec.ts` - Grille, détail, recherche
- `admin/dashboard.spec.ts` - Statistiques, accès

*Enjeux & Arborescence :*
- `features/enjeux.spec.ts` - Navigation, détail, CRUD facteurs/pressions, onglets OLT/Opérations, CRUD OLT/NE
- `features/enjeu-forms.spec.ts` - Formulaires enjeu/FCR : création, édition, validation, champs conditionnels
- `features/enjeux-roles-access.spec.ts` - Accès par rôle : super admin, admin_og, referent, user, isolation cross-org
- `features/enjeux-olt-hierarchy.spec.ts` - Hiérarchie OLT : état actuel → OLT → NE, affichage, CRUD imbriqué
- `features/enjeux-operations-hierarchy.spec.ts` - Hiérarchie opérations : métriques, opérations, CRUD, liens
- `features/enjeux-cascade-delete.spec.ts` - Suppression en cascade : enjeu, facteur, pression avec confirmation

*Plans :*
- `features/plan-create.spec.ts` - Création plan : formulaire, sélection sites, rédacteurs, permissions
- `features/plan-views.spec.ts` - Vues plan : tableau de bord, timeline, bilan, suivi actions
- `features/plans-list.spec.ts` - Liste plans, recherche, filtres, tri

*Opérations & Suivis :*
- `features/operations.spec.ts` - CRUD opérations, lien métriques, filtres, tri
- `features/inventaires.spec.ts` - CRUD suivis/inventaires, formulaires, listes
- `features/planification-annuelle.spec.ts` - Planification annuelle ajustée (#794) : tableau de l'année, ajustement (revue), aperçu du report, détail par type de coût sans changer le total, Budget du suivi des actions, « Reportée » proposé à la saisie, consultation seule

*Autres Features :*
- `features/profile.spec.ts` - Page profil, infos utilisateur, RGPD, mes demandes
- `features/activity.spec.ts` - Timeline activité, onglets par rôle, filtres, pagination
- `features/bulk-import.spec.ts` - Import en masse sites, stepper, upload, mapping
- `features/impersonation.spec.ts` - Impersonation admin, bannière, navigation
- `features/duplicate-detection.spec.ts` - Détection doublons INPN et noms similaires
- `features/notifications.spec.ts` - Liste notifications, marquer lu, état vide

*Navigation :*
- `navigation/navigation.spec.ts` - Header, sidebar, liens

**Helpers E2E :**
- `helpers/plan.helper.ts` - Helpers API authentifiés (findPlan, findFirstEnjeu, apiGet/Post/Patch/Delete)
- `pages/*.page.ts` - Page objects (EnjeuxPage, AdminUsersPage, PlanCreatePage, etc.)
- `fixtures/auth.fixture.ts` - Fixtures Playwright avec sessions pré-authentifiées par rôle

#### CI/CD

Le workflow `Tests` s'exécute sur chaque **pull request** vers `main` ou `develop` (sauf si elle ne touche que des `.md`, `docs/`, `KitUI/`…), à la demande (`workflow_dispatch`), et **avant la publication d'un tag** `v*` (appelé par `docker-publish.yml` : les images ne partent que s'il est vert). Un commit poussé directement sur `develop` ne déclenche aucune CI.
Configuration : `.github/workflows/tests.yml`

#### Tests de packaging (avant release, local uniquement)

Des tests spécifiques valident l'installation et la mise à jour du package Debian `.deb`. Ils ne sont **pas en CI** car ils nécessitent un hyperviseur (Multipass/VM) incompatible avec GitHub Actions.

```bash
cd packaging

# Tests rapides en conteneurs Docker (fichiers, services, interface web)
./test-install-quick.sh     # ~30s  - fichiers installés
./test-install.sh           # ~5min - fichiers + services systemd
./test-install-web.sh       # ~5min - interface web Flask

# Test complet en VM Multipass (upgrade v1→v2, systemd réel, Docker réel)
./test-upgrade-vm.sh --from 0.1.12 --to 0.1.13   # ~15min première fois, ~3min ensuite
./test-upgrade-vm.sh --cleanup                     # Supprimer la VM
```

**Quand les lancer** : avant de publier un nouveau package `.deb` (release). Voir [`packaging/TESTING.md`](packaging/TESTING.md).

### Frontend Development

```bash
# Install dependencies
cd frontend && npm install

# Development server
npm start  # http://localhost:4200

# Build for production
npm run build:prod

# Generate component
ng generate component components/my-component

# Generate service
ng generate service services/my-service
```

### Code Quality

```bash
# Backend
black backend/  # Format code
isort backend/  # Sort imports
flake8 backend/  # Lint code

# Frontend : pas de linter configuré ; contrôle de types
npx tsc --noEmit
```

## High-Level Architecture

### Frontend Architecture

The Angular application follows a modular structure:

- **core module**: Singleton services (auth, API client, interceptors)
- **shared module**: Reusable components, pipes, directives, design system components
- **features**: composants standalone par domaine (`features/plans`, `features/admin`…), chargés à la demande par les routes (`loadComponent` / `loadChildren`)
- **State management**: RxJS-based with services as stores
- **Design System**: Voir section "Technology Stack > Frontend" et [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md)

#### Composants SCSS disponibles

**`_variables.scss`** - Tokens de design
- Couleurs: `$primary-color`, `$secondary-yellow`, `$secondary-orange-salmon`, `$secondary-terra-cotta`, `$secondary-pale-green`
- Scores: `$score-very-bad`, `$score-bad`, `$score-neutral`, `$score-good`, `$score-very-good`
- Status: `$success-color`, `$error-color`, `$warning-color`, `$info-color`
- Neutres: `$black`, `$gray-dark`, `$gray`, `$gray-light`, `$gray-lighter`, `$beige`, `$white`
- Spacing: `$spacing-xxs` (4px) → `$spacing-xxl` (48px)
- Border radius: `$border-radius-sm` (4px), `$border-radius-pill` (24px), `$border-radius-round` (50%)

**`_typography.scss`** - Classes typographiques
- Headings: `h1`-`h4`, `.h1`-`.h4`
- Texte: `.subtitle`, `.text-regular`, `.text-bold`, `.text-small`, `.text-mention`
- Liens: `.link-default`, `.link-survol`, `.link-inactif`
- Listes: `.list-custom` (puces personnalisées)
- Couleurs: `.text-primary`, `.text-success`, `.text-error`, `.text-muted`, etc.

**`_material-overrides.scss`** - Angular Material personnalisé
- Boutons: `.btn-sm`, `.btn-lg` (tailles)
- Chips/Tags: `.status-success`, `.status-valide`, `.status-error`, `.status-warning`, `.status-info`, `.status-neutre`
- Chips scores: `.score-very-bad`, `.score-bad`, `.score-neutral`, `.score-good`, `.score-very-good`
- Chips priorité: `.priority-1`, `.priority-2`, `.priority-3`
- Accordéons: `.border-primary`, `.border-secondary`, `.border-success`, `.border-error`

**`_components.scss`** - Composants custom (non Material)
- Jauges: `.gauge`, `.gauge-not-started`, `.gauge-mid-progress`, `.gauge-completed`, `.gauge-exceeded`
- Actions: `.action-indicator`, `.action-planned`, `.action-planned-realized`, `.action-planned-partial`, `.action-realized-unplanned`, `.action-partial-unplanned`
- Scores emoji: `.score-emoji` avec variantes
- Tuiles: `.tile`, `.tile-image`, `.tile-content`, `.tile-title`
- Info blocks: `.info-block`, `.info-block-success`, `.info-block-warning`, `.info-block-error`
- Breadcrumb: `.breadcrumb`, `.breadcrumb-home`, `.breadcrumb-item`
- Barre action: `.action-bar`, `.action-bar.with-sidebar`
- Menu latéral: `.sidebar-menu`, `.sidebar-menu-item`, `.sidebar-menu-item.active`, `.sidebar-menu-item.submenu`
- Listes: `.list-bullets`, `.documents-list`
- Pagination: `.pagination-custom`, `.pagination-custom-btn`
- Contrôles: `.segmented-control`

**Filtres** : composants `shared/components/filters/` (`filter-dropdown`, `filter-option-list`) ; l'ancien `_filters.scss` a été supprimé (#592).

**`styles.scss`** - Utilitaires globaux
- Spacing: `.m-{size}`, `.p-{size}`, `.mx-{size}`, `.my-{size}`, `.px-{size}`, `.py-{size}`
- Formulaires: `.form-row-aligned` — champs `app-form-field` côte à côte, label / aide / champ / erreurs alignés d'une colonne à l'autre (subgrid, #527)
- Display: `.d-none`, `.d-flex`, `.d-block`, `.d-grid`
- Flex: `.flex-row`, `.flex-column`, `.justify-content-*`, `.align-items-*`
- Background: `.bg-primary`, `.bg-success`, `.bg-error`, `.bg-score-*`
- Border: `.rounded`, `.rounded-sm`, `.rounded-lg`, `.rounded-circle`
- Shadow: `.shadow-sm`, `.shadow`, `.shadow-lg`

### Django Apps Structure

The backend follows a modular architecture with distinct Django apps:

- **authentication**: JWT auth with djangorestframework-simplejwt, login/logout/refresh endpoints, public registration
  - **Connexion GeoNature/UsersHub** (`AUTH_PROVIDER=geonature`, #689/#691/#764) : CICADA lit la base UsersHub en lecture seule, comme pypnusershub le fait pour GeoNature (`providers/usershub_base.py` : identifiant, bcrypt/md5, profil sur `GEONATURE_AUTH_CODE_APPLICATION` direct ou via groupe, fiche d'organisme) ; seule façon de vérifier un compte. **L'ancienne vérification par l'API GeoNature (`GEONATURE_AUTH_SOURCE=api`, `GEONATURE_AUTH_URL`, `GEONATURE_AUTH_ID_APPLICATION`) est retirée** : GeoNature n'y contrôlait que le droit sur lui-même, jamais sur CICADA (et rien du tout avec pypnusershub ≤ 3.2) ; une instance mise à jour sans base configurée lève `authentication.W004` (qui signale un `GEONATURE_AUTH_URL` resté dans le `.env`) et répond 503. Compte PostgreSQL limité aux colonnes utiles, créé sur le serveur de la base par `cicada-usershub-lecture` (`packaging/debian/usr/bin/`, SQL inclus, `pg_hba.conf` en `hostssl` pour un client distant, `--docker-local` ; servi par l'installateur sous `/usershub-lecture.sh` ; un test du paquet vérifie que chaque colonne lue par le backend est accordée). Base distante : `USERSHUB_DB_SSLMODE=require` (W005 sinon). `python manage.py verifier_usershub` liste, avant la mise en service, les comptes actifs qui seraient refusés ; scénario de banc `usershub-base`. Compte et organisme CICADA : `compte_pour()` / `organisme_pour()` (`providers/usershub.py`). Tests : `tests/integration/test_api_connexion_usershub_base.py` (vrai schéma UsersHub créé dans la base de test, `USERSHUB_DB_SCHEMA`), `test_api_connexion_geonature.py` (mode, compte, organisme). **Réglable depuis l'interface (#769)** : *Administration › Paramètres › Connexion* (`ConnexionGeoNatureComponent`, `ConnexionGeoNatureService`) — singleton `ConnexionGeoNature` (`ccd_commons.t_connexion_geonature`, mot de passe chiffré Fernet/`SECRET_KEY`, jamais renvoyé) ; **toute lecture passe par `apps/authentication/reglages.py` (`actuels()`, une requête, sans redémarrage)** — ne plus lire `settings.USERSHUB_DB_*` / `GEONATURE_AUTH_*` / `AUTH_PROVIDER` directement. Précédence : le **mode** de l'écran prime sur `AUTH_PROVIDER` (l'installeur écrit toujours `local`) ; les autres champs viennent du `.env` s'ils y sont renseignés (≠ défaut → verrouillés, 409 `valeur_environnement`). API super admin `GET`/`PATCH /api/auth/connexion-geonature/`, `POST …/tester/` (cause lisible : `diagnostiquer()` + bilan `bilan_des_comptes()`, partagé avec `verifier_usershub`), `…/activer/` (refus `test_echoue` / `enfermement` si le super admin qui active ne pourrait pas entrer / `confirmation_requise`), `…/desactiver/` ; journal `ActivityLog` `entity_type='instance'`, visibilité `system`. Secours : `manage.py connexion_locale`. La création du compte de lecture reste un geste root sur le serveur de la base (commande générée à l'écran). Voir `documentation/docs/administration/connexion-geonature.md`.
  - **Fournisseurs d'identité OpenID Connect (#690, Keycloak RNF, Entra ID…)** : réglés dans *Paramètres › Connexion* (`FournisseursIdentiteComponent`, `FournisseurDialogComponent`, `FournisseursIdentiteService`), modèle `FournisseurIdentite` (`ccd_commons.t_fournisseurs_identite`, secret Fernet jamais renvoyé, `role_requis`, `nouveaux_comptes` refuser/creer, `deconnexion_fournisseur`, `actif`) ; **plusieurs à la fois**, un bouton « Se connecter avec … » chacun, compatibles avec les modes local et GeoNature. Règles dans `apps/authentication/providers/oidc.py` (sans authlib : `requests` + PyJWT) : code + PKCE S256, `state`/`nonce`/vérificateur dans un cookie signé lié au navigateur, id_token validé (JWKS, `iss`, `aud`, `exp`, nonce), rôles lus dans id_token + jeton d'accès + userinfo (`realm_access`, `resource_access.<client>`, `roles`, `groups`). Rattachement `compte_pour()` : lien `CompteFournisseur` (`cor_compte_fournisseur`, `sub`) d'abord, sinon email **non déclaré non vérifié**, sinon création (simple utilisateur sans organisme) si autorisé ; désactivé / anonymisé / en attente refusés ; droits CICADA jamais touchés ; `anonymize()` efface les liens. La session CICADA passe par un **ticket** signé à usage unique (60 s, lié au navigateur par un 2e cookie), échangé par `/auth/retour` (`SsoRetourComponent`) — jamais de JWT dans une adresse. Déconnexion : `end_session_endpoint` (`auth_sso_logout` en localStorage). `ConnexionGeoNature.formulaire_mot_de_passe` masque le formulaire (et ferme login, mot de passe oublié, inscription locale, changement de mot de passe) ; refusé (409 `enfermement`) sans fournisseur actif ou si le super admin n'y est pas relié ; secours `connexion_locale`. `GET /api/auth/mode/` ajoute `mot_de_passe` et `fournisseurs`. Erreurs du retour → `/auth/login?sso_erreur=<code>` (`SSO_ERREURS`, `auth.login.sso.erreurs.*`). Tests : `tests/integration/test_connexion_oidc.py` (fournisseur simulé, vraie clé RSA). Doc : `documentation/docs/administration/fournisseurs-identite.md`.
- **users**: User management, organizations (bib_organismes), role-based permissions system
  - **Dernière activité (#771)** : `Role.derniere_activite`, posée par l'authentification de l'API (`apps/authentication/activite.py` — `JWTAuthentificationActivite`, classe par défaut de DRF) à chaque requête authentifiée, au plus une écriture par quart d'heure, jamais en impersonation. La liste des utilisateurs l'affiche (« Dernière activité », repli sur `last_login`) : la session JWT se rafraîchit seule, `last_login` ne bouge plus. L'extension `JWTAuthentificationActiviteScheme` garde le schéma OpenAPI `jwtAuth`.
- **plans**: Management plans CRUD, multi-site support, file attachments *(API REST complète)*
- **notifications**: Validation requests system, email notifications, Celery async tasks
- **taxonomy**: Référentiel taxonomique TaxRef (INPN) — schemas `taxonomie`, autocomplete trigramme, import via COPY
- **habitats**: Référentiel des habitats HabRef (INPN) — schema `ref_habitats`, autocomplete, correspondances
- **campanule**: Catalogue des protocoles CAMPanule (INPN/PatriNat) — schema `ref_campanule`, protocoles/méthodes/techniques, autocomplete. **Côté UI on parle de « protocole standardisé » (plus de « Campanule »).** Inclut aussi les 5 protocoles standardisés **MhéO** (#565, zones humides) chargés dans les mêmes tables via `data_mheo.py` (codes `>= 900000`, cf. `MHEO_BASE`), et les 3 protocoles **RNF** (#781 : Diagnostic d'ancrage territorial, Natur'Adapt diagnostic et plan d'adaptation) via `data_rnf.py` (codes `> 900100`, `RNF_BASE`) — le top-up de `import_campanule` se déclenche dès qu'un protocole attendu manque ou que sa fiche a changé (`_mheo_installed()` compare chaque champ). Hors INPN : pas de `url_perm` (libellé « Lien permanent INPN »), références dans `docs_web`/`prot_biblio_rel` (`references` du détail, affichées sous les liens), informations pratiques dans `infos_complementaires`
- **geo**: Découpage administratif (régions/départements) — schema `ref_geo`, structure GeoNature (`bib_areas_types` + `l_areas`), rattachement des sites calculé par intersection PostGIS (`cor_site_area`). Voir [documentation/docs/administration/referentiels.md](documentation/docs/administration/referentiels.md#découpage-administratif-ref_geo)
- **search**: Index de recherche du contenu des plans — schema `ccd_search`, table dénormalisée + `tsvector`/`pg_trgm`. Alimente l'**exploration des données**. Voir [docs/RECHERCHE.md](docs/RECHERCHE.md). Porte aussi la **publication vers le hub fédéré** (`push.py`, `relay.py`, commande `push_federation`) — voir « Exploration fédérée » ci-dessous
- **geology** : référentiel INPG des sites géologiques (schéma `ref_inpg`)
- **system** : version, mise à jour, sauvegardes et supervision des tâches de fond (page *Administration › Mise à jour*)
- **API publique** (servie par `plans`, pas d'app dédiée) :
  - **API publique des métadonnées des plans (#645)** : `/api/public/plans/` — ouverte (sans authentification), en lecture seule, destinée à une application tierce de gestion documentaire (DOCenCEN côté CEN). Servie par **l'instance** et non par le hub (#636), qui ne stocke ni rédacteurs ni dates de validation. Coupée par défaut : interrupteur `SiteConfiguration.api_publique_plans` dans `/administration/parametres`. Chaque plan porte un identifiant stable `PlanGestion.uuid_plan` et une référence `cicada:<instance>:<uuid>` (ni `id_pg` ni `slug` ne conviennent : séquence locale pour l'un, suit le nom pour l'autre). **Métadonnées uniquement** — le contenu, le budget, les RH et le suivi n'y passent jamais ; les brouillons non plus. Voir [documentation/docs/api/api-publique-plans.md](documentation/docs/api/api-publique-plans.md).
- **core**: Shared utilities, base models (nomenclatures), common middleware
  - See [documentation/docs/administration/referentiels.md](documentation/docs/administration/referentiels.md) for reference data management (nomenclatures, TaxRef, HabRef, CAMPanule)
  - **CGU de l'instance (#746)** : `SiteConfiguration.cgu_texte` (Markdown, texte par défaut dans `apps/core/cgu.py` — dont la diffusion publique des données des plans) + `cgu_version` (date, renouvelée à chaque modification du texte par `SiteConfigurationUpdateSerializer.update`). `Role.cgu_acceptees_le` ; `Role.doit_accepter_cgu()` → `cgu_a_accepter` dans `/api/auth/me/` et la réponse de connexion. Acceptation : `POST /api/auth/cgu/accepter/` (`{version}`, 409 si le texte a changé, 403 en impersonation). Front : `CguGateComponent` (`shared/components/cgu-gate/`) monté dans `app.component.html` — **pas une MatDialog**, `AppComponent` fermant les modales à chaque navigation ; rendu Markdown échappé par `renderMarkdown()` (`shared/utils/markdown.utils.ts`, sans dépendance) ; page publique `/cgu`. Le blocage est côté interface, l'API n'est pas verrouillée.
  - **Champs additionnels (#126)** : champs qu'une instance ajoute elle-même au formulaire du plan (identifiant dans sa GED, programme de financement…) — l'ancien « ID Doc'Gestion FCEN » (`PlanGestion.id_docgestion_fcen` + `SiteConfiguration.enable_docgestion_fcen`, #458) en est devenu un, repris avec ses valeurs par la migration `plans.0154` (seulement sur une instance qui s'en servait ; colonnes retirées par `plans.0155` / `core.0022`). **Définition** : `ChampAdditionnel` (`ccd_commons.t_champs_additionnels` ; `code` unique par `emplacement`, types texte / texte long / nombre / date / oui-non / liste / lien, `obligatoire`, `ordre`, `actif`, `repris_nouvelle_version`, `api_publique`, `modifiable_plan_valide`). **Valeurs** : `PlanGestion.champs_additionnels` (JSON `{code: valeur}`, une liste stocke le **code** du choix). **Toute règle passe par `apps/core/champs_additionnels.py`** — `valider()` (contrôle **serveur** : type, obligatoire, liste ; clé inconnue ignorée ; valeurs d'un champ désactivé conservées), `presenter()` (affichage), `reprendre()` (nouvelle version : `PlanDuplicationService.build_version_plan`), `publiques()` (API publique). `code` et `type_champ` ne changent plus après la création ; un champ qui porte des valeurs se désactive, il ne se supprime pas (409 `porte_des_valeurs`) ; un choix de liste utilisé ne se retire pas. Sur le plan : toujours contrôlés à la création, en modification seulement si `champs_additionnels` est envoyé (`valider_champs_additionnels()`, `apps/plans/serializers.py`) ; plan validé : `PATCH /api/plans/plans/{id}/champs-additionnels/` pour les seuls champs `modifiable_plan_valide` (409 `plan_verrouille` sinon). **Jamais vers l'exploration ni le hub** (`CLES_SENSIBLES`) ; l'API publique sert les champs `api_publique` dans `champs_additionnels` et garde la clé `id_docgestion_fcen` (#645). API : `/api/champs-additionnels/` (lecture des champs actifs : tout connecté ; `?tous=true` et écriture : super admin). Front : onglet « Champs additionnels » des paramètres (`ChampsAdditionnelsAdminComponent`, `ChampDialogComponent`), `app-champs-additionnels-form` (`shared/components/champs-additionnels-form/` — le parent lit `valide()` / `valeursSaisies()`), `ChampsPlanDialogComponent` (lien « Renseigner » de l'en-tête d'un plan validé), `ChampsAdditionnelsService` (définitions gardées en mémoire, `oublier()`). Doc : notice `documentation/docs/admin-instance/champs-additionnels.md` (§ 6.8), page technique `documentation/docs/administration/champs-additionnels.md`. `emplacement` ne vaut que `plan` aujourd'hui ; prévu pour les documents joints. Tests : `tests/integration/test_champs_additionnels.py` (migration rejouée sur le schéma d'avant, reconstitué dans la transaction du test).
  - **Taille maximale d'un document (#745)** : `SiteConfiguration.taille_max_document_mo` (20 Mo par défaut, 1–1024), contrôlée par `SiteConfiguration.verifier_taille_document()` dans les serializers des documents du plan et d'un enjeu, et en amont dans la modale « Ajouter un document ».
  - **Mesure d'audience Matomo (#670)** : réglée **par instance** dans `/administration/parametres` (`SiteConfiguration.matomo_enabled` / `matomo_url` / `matomo_site_id`, désactivée par défaut, aucune variable d'environnement). Frontend : `MatomoService` (traceur **sans cookie**, page vue à chaque `NavigationEnd`, jamais de `setUserId`) et `matomoInterceptor`, qui déduit les événements métier des réponses HTTP réussies (`matomoTrackingFor()` : exports, création/statut/versions de plan, validations, recherche d'exploration). Voir [documentation/docs/administration/mesure-audience.md](documentation/docs/administration/mesure-audience.md).

### Exploration fédérée — le hub multi-instances (#636)

CICADA est déployé en **plusieurs instances** (RNF, un CEN, une DREAL…), chacune avec sa propre base. L'exploration des données doit pourtant être transverse. Un **hub** — projet Django distinct, dans [`hub/`](hub/README.md), **back API seul sans interface** — agrège l'index de toutes les instances et sert la recherche.

> **Documentation complète** : [docs/MULTI_INSTANCE_LOCAL.md](docs/MULTI_INSTANCE_LOCAL.md) (topologie, banc d'essai, limites) et [hub/README.md](hub/README.md) (API du hub), et [documentation/docs/administration/hub.md](documentation/docs/administration/hub.md) (mise en production du hub : image, compose, vhost Apache, enrôlement d'une instance).

```
   CICADA RNF  ──① dépôt de l'état complet──►  ┌───────┐
               ◄──② recherche + fiche────────  │  HUB  │
   CICADA CEN  ──①──────────────────────────►  │ (API) │
               ◄──②────────────────────────    └───────┘
```

**C'est l'instance qui va vers le hub**, jamais l'inverse : une instance derrière un pare-feu ou sans adresse publique peut publier, pas être interrogée. Le **navigateur ne parle jamais au hub** — l'exploration appelle le backend de son instance, qui relaie (jeton côté serveur, pas de CORS, bascule invisible pour le frontend).

#### Le blocage central : rien n'est identifiant entre instances

`id_pg`, `id_objet`, `id_site`, `id_organisme`, `id_area`, le `slug` d'un plan et même `uuid_organisme` sont des séquences (ou des `uuid4()`) tirées **localement**. Le plan n° 42 de RNF n'a aucun rapport avec le plan n° 42 du CEN. D'où :

| Facette | Clé stable ? | Traitement |
|---|---|---|
| Type d'aire protégée, statut | mnémonique / chaîne | transmis tels quels ✅ |
| Zone géographique | `area_code` (INSEE) | publiée en **codes**, re-résolue au hub ✅ |
| Sites | `id_inpn`, national mais *nullable* | publiés en **codes INPN**, stockés tels quels ⚠️ |
| Organismes | **aucune** | **nom seulement**, pour l'affichage ⚠️ |

- `instance_id` entre dans **toutes** les clés d'unicité, des deux côtés.
- Un plan se désigne par **`instance:slug`**, jamais par son seul slug ni par un identifiant : deux instances produisent couramment le même slug pour des plans différents.
- La colonne de filtrage par organisme reste **vide** : recopier un identifiant local ferait matcher le mauvais organisme (corruption silencieuse), là où un tableau vide produit une absence visible. Le filtre est écrit et testé dans cet état — le jour où l'identité nationale sera tranchée, seule l'ingestion sera à toucher.

#### Ce que le hub stocke — et ce qu'il ignore

Il ne connaît **aucun modèle métier** de CICADA (ni `PlanGestion`, ni `Enjeu`, ni `Operation`). Deux tables seulement :

| Table | Contenu |
|---|---|
| `ccd_search.t_plan_indexe` | une ligne par plan publié : bandeau, facettes, et sa **fiche rendue** en JSONB |
| `ccd_search.t_recherche_contenu` | une ligne par objet explorable, FK vers son plan |

- **La fiche est un instantané publié, pas un modèle répliqué.** `FichePubliqueSerializer` produit déjà un arbre JSON autonome : l'instance l'envoie tel quel, le hub le range sans l'inspecter. C'est ce qui permet de servir la fiche d'un plan distant sans recopier la moitié d'`apps.plans`. Contrepartie assumée : elle vieillit jusqu'à la publication suivante.
- **Le plan est une table, pas une colonne JSON** (contrairement à `plan_denorm` côté CICADA) : à ~1,3 M de documents visés, recopier le bandeau sur chaque ligne coûterait des centaines de Mo et rendrait la correction d'un libellé proportionnelle au nombre d'objets.
- Le hub importe `ref_geo` et les nomenclatures depuis **les fichiers source de CICADA montés en lecture seule** : les documents voyagent en codes, deux fichiers divergents produiraient des zones introuvables en silence.

#### Provenance : chaque résultat dit d'où il vient

Une recherche transverse mélange, dans une même liste triée par pertinence, des plans de plusieurs structures. Tant que rien ne le dit, la liste se lit comme un résultat local : deux plans homonymes de deux structures deviennent indiscernables, et un plan distant passe pour l'un des siens. C'est le seul endroit de la fédération où une donnée juste peut être comprise de travers **sans qu'aucune erreur ne soit visible**.

- **Toute réponse de lecture porte `instance_id` et `instance_libelle`** — l'identifiant technique trace, le nom s'affiche. « rnf » ne dit rien à un gestionnaire. La fiche y ajoute `url_instance` et `date_publication` : elle est un instantané déposé, pas une lecture en direct, et son âge doit se voir.
- **Le nom est résolu en cascade** (`hub/apps/index/identites.py`) : registre (`enroler_instance --libelle`) → ce que l'instance a **déclaré** en ouvrant son dernier lot (`libelle` / `url_publique` de `POST /lots/`, envoyés depuis `CICADA_INSTANCE_LABEL` / `CICADA_PUBLIC_URL`) → l'identifiant lui-même. Jamais vide.
- **Déclarer un nom n'enrôle pas.** Créer une ligne de registre à la publication ferait basculer l'instance du côté « enrôlée », et `identifier_porteur` refuserait alors son propre jeton d'environnement — la publication suivante échouerait. D'où le stockage sur le **lot** (`LotPublication.libelle_declare`) et non sur `Instance`.
- **Filtrer par structure** : `?instances=rnf,cen` sur les deux modes. Honoré aussi par l'index **local** (`instance_exclue()` dans `apps/search/filters.py`) — une URL de recherche est faite pour être partagée, et un lien produit sur l'exploration nationale peut être ouvert sur une instance qui explore en local ; l'ignorer rendrait ses plans sous un filtre qui demandait ceux d'une autre.
- **`GET /api/exploration/instances/`** — les structures qui alimentent la recherche (libellé, URL, volumes, dernière publication). Servi par le hub quand le relais est actif, par l'instance sinon (une seule structure, la sienne) : **même forme de réponse des deux côtés**, comme le reste de l'exploration. Bornée à celles **présentes dans l'index** — une instance enrôlée mais muette ne filtre rien et promettrait des résultats inexistants. Alimente le filtre « Structure d'origine » (toujours affiché, en lecture seule avec une seule structure — #692) et la portée chiffrée annoncée avant la recherche.
- **En local comme en fédéré (#692)** : l'exploration locale renvoie la même provenance que le hub — `instance_libelle` (= `CICADA_INSTANCE_LABEL`, à défaut `CICADA_INSTANCE_ID`, jamais vide) et `url_instance` (= `CICADA_PUBLIC_URL`) sur la tuile plan, sur le contenu et le bandeau de son plan, et sur la fiche (`date_publication: null` : lecture en direct, pas un instantané). Source unique : `identite_locale()` (`apps/search/serializers.py`). L'utilisateur ne sait pas toujours dans quel mode il cherche, et une URL partagée s'ouvre d'une instance à l'autre : l'ancienne règle « pas de pastille en local » est abandonnée.
- **Côté interface** : pastille partagée `app-provenance-tag` (`shared/components/provenance-tag/`, `data-testid="exploration-source"`, infobulle identifiant + date de publication) sur **chaque** tuile de plan et **chaque** ligne de contenu ; en tête de la fiche, bandeau de provenance (lien vers la structure d'origine pour un instantané du hub seulement) et fil d'Ariane « Exploration › Structure › Plan ». Le filtre « Structure d'origine » est **toujours** affiché — en lecture seule avec une seule structure — et le bandeau de portée comme l'état vide **nomment** les structures (`nomsStructures()`, `exploration.model.ts`). Champs de provenance obligatoires dans `exploration.model.ts` / `exploration-fiche.model.ts`.

⚠️ Les tuiles du mode « plan » sont suivies par **`referencePlan(plan)` et non `id_pg`** : cet identifiant est une séquence locale, deux structures ont couramment un plan n° 42, et Angular n'en rendrait qu'une.

#### Publication : l'état fait foi, en trois temps

`POST /api/federation/lots/` → `.../plans/` (N pages) → `.../bascule/`

À la bascule, le hub **purge les plans de cette instance absents du lot**. C'est ce qui rend la dépublication fiable sans message de retrait. Mais purger suppose d'avoir tout reçu — d'où le lot : une coupure en milieu d'envoi ne détruit rien, le lot expire. **En cas d'échec la commande abandonne le lot plutôt que de le basculer** : entre « incomplet » et « périmé », c'est périmé qui est récupérable.

Deux bornes de sécurité, chacune couverte par un test : **l'instance émettrice est déduite du jeton**, jamais du corps de la requête, et **la purge est bornée à l'instance du lot**. Sans elles, un jeton valide suffirait à purger l'index d'un autre organisme.

#### Consentement au partage — la contrepartie

Publier le contenu de ses plans est un **engagement de la structure**, pas un réglage technique. D'où :

| Partage | Publication | Exploration |
|---|---|---|
| Activé | structure des plans validés | **nationale** (toutes structures) |
| Refusé | rien ne sort | **locale** (ses plans seulement) |
| Décoché après publication | plans **retirés du hub immédiatement** | **locale** — le hub refuse d'office le jeton de lecture |
| Recoché | **republication en arrière-plan** (`publier_apres_consentement`) | nationale dès le dépôt reçu |

- **Réglage** : `SiteConfiguration.federation_partage`, **faux par défaut** — une mise à jour ne doit jamais décider à la place de la structure. Modifiable par un super admin dans `/administration/parametres`, sans redéploiement : revenir sur un engagement ne doit pas dépendre de qui tient les serveurs.
- **Ce qui sort** : enjeux, facteurs, pressions, objectifs, indicateurs, actions avec période, suivi et protocoles, et l'**adresse** des documents du plan et des enjeux (#747 — le hub ne copie pas les fichiers : `url` = `CICADA_PUBLIC_URL` + `/api/public/documents/<uuid_public>/`, servi par l'instance d'origine **sans connexion** tant que `federation_partage` est coché, aux seuls connectés de l'instance sinon ; `uuid_public` tiré au sort sur `CorPgFichier` / `CorEnjeuFichier`, jamais la clé en base ; `apps/search/documents.py`). **Ce qui ne sort jamais** : budget et financement, RH (postes, fonctions, temps), mesures et réalisations, auteurs et dates. La liste est exhaustive dans `serializers_fiche.py` et verrouillée par `TestFichePubliqueCloisonnement`.
- **Réciprocité appliquée par le hub**, pas par l'instance : jeton de lecture propre à chaque instance, refusé tant qu'elle n'a rien publié (`PeutLire` interroge les `PlanIndexe` déposés). Une instance peut couper son relais, mais quiconque l'administre peut le rallumer — une réciprocité qui ne tient qu'à la bonne volonté du lecteur n'est pas une règle. **Qui ne partage plus n'a plus accès** (décision produit 09/10/2026) : décocher retire les plans du hub, et c'est le hub qui refuse alors la lecture. *Effet de bord assumé : une instance sans aucun plan validé ne peut pas lire, faute d'avoir de quoi verser.*
- **Retrait** : **décocher la case = retrait immédiat du hub** (fenêtre de confirmation côté interface). Service unique `raccordement.retirer_du_hub()` — un lot vide ouvert puis basculé, le hub purge tout ce qui n'a pas été revu — appelé par la transition True→False de `federation_partage` (`SiteConfigurationView.patch` → `consentement_modifie()`) **et** par la commande `retrait_federation --confirmer` (outil d'exploitant, qui ne touche pas au consentement). La publication refuse toujours un lot vide (un index momentanément vide effacerait tout par accident) ; la distinction n'est pas entre autorisé et interdit mais entre **accidentel** et **voulu**. Retrait consigné dans `PublicationHub` (résultat `retrait`).
  - **Hub injoignable** (ou réponse inattendue : redirection, page de maintenance, JSON sans lot, erreur imprévue — #852) : la case reste décochée (le consentement retiré est honoré), `RaccordementHub.retrait_en_attente` est levé, la tâche horaire `relancer_retrait_hub` réessaie jusqu'au succès (origine `relance`), et le diagnostic affiche `retrait_en_attente`.
  - **Recocher** : `publier_apres_consentement.delay()` après commit (ignore `CICADA_HUB_PUSH_AUTO` : suite immédiate d'une décision, pas une automatisation) ; un retrait en attente devient sans objet.
  - **Demander l'adhésion = consentir** : `demander_adhesion()` coche `federation_partage` ; le formulaire le dit (ce qui est / n'est jamais partagé) et la page relit les paramètres après envoi.
- **Message à l'écran** : la page d'exploration annonce sa portée (`exploration.portee.*`) **avant** la recherche. Sans lui, une exploration limitée à son organisme se lit comme une panne, et l'utilisateur en conclut que les autres structures n'ont pas de plans.

#### Réglages CICADA

| Variable | Rôle |
|---|---|
| `CICADA_INSTANCE_ID` | identité de l'instance. **Doit être non vide** — une identité vide s'écrit dans chaque ligne d'index et plus aucune publication ne les retrouve |
| `CICADA_PUBLIC_URL` | URL publique, transmise avec chaque plan |
| `CICADA_HUB_URL` / `CICADA_HUB_PUSH_TOKEN` / `CICADA_HUB_READ_TOKEN` | adresse et jetons du hub |
| `CICADA_EXPLORATION_SOURCE` | `local` (défaut) ou `hub`. Vide par défaut = comportement inchangé. **Le réglage de l'interface prime** (#695 — `RaccordementHub.exploration_source`, l'installeur écrivant toujours la variable) |
| `CICADA_HUB_PUSH_AUTO` | publication automatique chaque nuit, à l'heure propre à l'instance (#701, défaut `true`). Réglage distinct de l'URL du hub : une instance peut vouloir *lire* l'exploration nationale sans publier autrement qu'à la main |

**Identité saisie dans l'interface** : une instance installée sans la case « exploration fédérée » n'a pas d'identité dans son `.env` (elle se dit `local`) et ne pouvait rejoindre le hub qu'en éditant ce fichier. Identifiant, nom et adresse publique se saisissent dans *Administration › Paramètres › Exploration fédérée* (`IdentiteDialogComponent`, `PATCH /api/federation/raccordement/identite/`, `raccordement.definir_identite()`), gardés sur `RaccordementHub` (`instance_id`, `instance_libelle`, `url_publique`). **Toute lecture passe par `apps/search/identite.py`** (`actuelle()`, `instance_id()`, `libelle()`, `url_publique()`) — ne plus lire `settings.CICADA_INSTANCE_ID` / `CICADA_INSTANCE_LABEL` / `CICADA_PUBLIC_URL` ailleurs. Champ par champ, **le `.env` prime** (409 `valeur_environnement`) ; la valeur de la base est gardée 10 s par processus, ce qui écrit sous l'identité (index, publication) la relit (`frais=True`). Changer d'identifiant **ré-estampille l'index** (`UPDATE` de `instance_id`, même transaction — ni purge ni reconstruction, l'identité n'est figée nulle part ailleurs dans l'index) ; il est figé dès qu'une adhésion est demandée (409 `identite_verrouillee`) ; un identifiant déjà enrôlé par une autre structure est refusé à la demande (409 `identifiant_pris`, clé `erreur` renvoyée par l'API de suivi). ⚠ Il entre dans la référence publique des plans (`cicada:<instance>:<uuid>`, #645). Créneau de nuit d'une instance sans identité d'environnement : dérivé de sa `SECRET_KEY` (`graine_creneau()`, `config/creneau.py`) — les réglages ne lisent pas la base. **À l'acceptation de l'adhésion** : première publication lancée aussitôt (`partage_accorde()`), et l'exploration passe au hub **à la première publication réussie** (`RaccordementHub.relais_a_ouvrir` → `publication_reussie()`, appelé par `push_federation`) si personne n'a choisi la source dans l'interface — l'installeur écrit `CICADA_EXPLORATION_SOURCE=local` pour une instance installée sans fédération, elle publiait sinon sans jamais lire. Tests : `tests/apps/search/test_identite_instance.py`.

#### Registre des instances (côté hub)

Qui publie et qui lit vit dans une table (`ccd_search.t_instance`), pas dans un fichier d'environnement — enrôler
imposait sinon un redémarrage du hub, révoquer ne laissait aucune trace, et les secrets voyageaient en clair dans
les fichiers de déploiement. Seule l'**empreinte SHA-256** du jeton est conservée (un hachage lent protégerait
d'une attaque par dictionnaire qui n'a pas de sens contre un secret de 256 bits tiré au sort, et se paierait à
chaque page d'un dépôt qui en compte des centaines).

```bash
python manage.py enroler_instance rnf --libelle "…"   # délivre les 2 jetons, affichés une seule fois
python manage.py enroler_instance rnf --renouveler depot | --desactiver | --reactiver
python manage.py enroler_instance --lister
```

`HUB_FEDERATION_TOKENS` / `HUB_READ_TOKENS` restent acceptés en **amorce**, mais **uniquement pour une instance
absente du registre** : dès qu'elle y figure, un jeton d'environnement portant son nom est refusé — sans cette
règle, une révocation en base serait annulée par une variable oubliée. `GET /api/federation/instances/`
(jeton de dépôt **ou** de lecture) rend l'état de la fédération — enrôlement, activité, dernière publication
réussie, volumes — sans jamais rendre un jeton ni une empreinte. Une instance qui publie encore par
l'environnement y apparaît en `enrolee: false`.

**Désactiver ≠ dépublier** : suspendre les jetons n'efface rien, l'index déjà déposé reste servi. Le retrait est
une décision de l'instance (décocher le partage, ou `retrait_federation --confirmer`).

**Saisie depuis l'interface (#695)** : `Administration > Paramètres > Raccordement manuel` (super admin) pose l'URL du hub, les jetons délivrés par `enroler_instance` (chiffrés en base, **jamais relus**, `RaccordementHub.jetons_saisis`) et le relais — `PATCH /api/federation/raccordement/configuration/` (`raccordement.configurer()`). Lus en base à chaque appel : un jeton renouvelé est pris en compte sans redémarrage, Celery compris. Pour l'URL et les jetons, **le `.env` garde la main** s'il est renseigné (champ verrouillé, refus 409 `valeur_environnement`) ; l'état expose l'origine de chaque valeur (`configuration.origines`) et l'écran explique comment migrer (vider la variable, `up -d`).

Passer à `hub` fait relayer l'exploration. **Pas de repli** sur l'index local si le hub est injoignable → **502 explicite** : servir les résultats d'une seule instance sous une interface qui promet une recherche transverse ferait conclure que les plans des autres organismes n'existent pas.

**Bascule hub ↔ local (#703)** : réglée en base, lue à chaque appel — aucune donnée de l'ancien mode n'est servie après la bascule, et basculer ne touche ni au consentement (`federation_partage`) ni à la publication. En local, une référence `instance:slug` (lien partagé depuis l'exploration nationale) ouvre le plan si l'instance est la sienne, sinon répond **404 `autre_structure`** — jamais l'homonyme local ; la fiche affiche alors un message dédié (`exploration.fiche.autreStructure`). Côté interface, la liste des structures (`ExplorationService.instances()`, mise en cache) est oubliée (`oublierInstances()`) dès que le raccordement est modifié ou que le partage change. Tests : `tests/apps/search/test_bascule_exploration.py`, `e2e/tests/features/exploration-provenance.spec.ts`.

#### Commandes

```bash
# Banc d'essai complet (RNF + CEN + hub) — voir docs/MULTI_INSTANCE_LOCAL.md
scripts/federation.sh up --open   # démarre les 3 briques, attend, ouvre les onglets
scripts/federation.sh open        # 1 fenêtre, 3 onglets (RNF, CEN, sonde du hub)
scripts/federation.sh push        # les instances déposent leur index sur le hub
scripts/federation.sh status      # qui tourne, sous quelle identité, en quel mode
scripts/federation.sh check       # la recherche est-elle bien transverse ?
scripts/federation.sh mode hub cen   # bascule l'exploration d'une instance
scripts/federation.sh reindex        # rebuild_search_index --purge
scripts/federation.sh test           # suites unitaires (55 hub + 140 CICADA)
scripts/federation.sh test --bench   # 16 cas contre les 3 briques lancées
scripts/federation.sh test --e2e     # 7 cas Playwright sur l'instance relayée

# Directement
docker exec cicada_web python manage.py push_federation [--dry-run] [--sans-fiche] [--page-size N]
```

**Publication planifiée** : `apps.search.tasks.publier_vers_le_hub`, entrée `push-federation` de `CELERY_BEAT_SCHEDULE`, chaque nuit à une **heure propre à l'instance** entre 1h00 et 5h00 (`config/creneau.py` : `creneau_publication(CICADA_INSTANCE_ID)`, hachage SHA-256 stable — #701 ; toutes à 2h30, elles saturaient le hub ensemble). ⚠️ Le créneau est calculé par **beat** au chargement des réglages : `CICADA_INSTANCE_ID` doit être transmis au conteneur `celery-beat` (#847, vérifié par `packaging/tests/test_compose_paquet.py`). Elle est planifiée sur **toutes** les instances et ne fait rien tant que trois conditions distinctes ne sont pas réunies — hub et jeton de dépôt configurés, `CICADA_HUB_PUSH_AUTO` vrai, et `SiteConfiguration.federation_partage` activé par la structure. Un dépôt étant l'**état complet** et non un différentiel, une nuit sautée ne perd rien.

**Régulation et relance (#701)** : le hub refuse d'ouvrir un lot au-delà de `HUB_LOTS_CONCURRENTS_MAX` dépôts en cours (**429** + `Retry-After`) ; un lot ouvert depuis plus de `HUB_LOT_DUREE_MAX_MINUTES` est tenu pour expiré. Côté instance, `push_federation` lève `HubIndisponible` (429, 5xx, réseau — pas un 4xx de refus) et la tâche se relance (`RELANCES_MAX` = 6, délai `Retry-After` sinon `delai_relance()` : 5 min → 1 h ; **#847** : `delai_avant_relance()` plafonne à 50 min — sous la visibilité du broker Redis, sinon la tâche est redistribuée et s'exécute deux fois — et ajoute un aléa de 10 % pour que les instances renvoyées par un même 429 ne reviennent pas ensemble ; une redirection ou une réponse illisible du hub compte comme une indisponibilité), chaque tentative consignée en `PublicationHub` origine `relance`. Supervision : diagnostic `publication_en_retard` (> 48 h sans succès, `raccordement._diagnostic`) et `en_retard` dans `GET /api/federation/instances/` du hub.

**Mise en production du hub** : [documentation/docs/administration/hub.md](documentation/docs/administration/hub.md) — image `ghcr.io/rnf-si/cicada-hub`, `docker-compose.hub.prod.yml`, vhost Apache, enrôlement d'une instance.

**Tests de banc** (`tests/federation/bench.py`, hors CI — ils demandent trois stacks Docker) : ils s'exécutent contre les briques **réellement lancées**, parce que tous les bugs de la fédération étaient des bugs de **couture** qu'aucune suite unitaire n'a vus. Trois familles :

| Famille | Ce qu'elle protège |
|---|---|
| **Contrat** | la charge utile de CICADA passe la validation du hub — chaque projet ne testait que sa propre lecture du contrat |
| **Scénarios** | aller-retour, isolation entre instances, dépublication, idempotence, garde-fou d'identité |
| **Parité** | ⚠️ `filters.py` existe **en deux exemplaires** (un par projet) : 14 requêtes doivent rendre le même résultat servies en local ou par le hub. Sans ce test, les deux implémentations divergent en silence |

La parité est vérifiée par mutation : casser un filtre du hub la fait échouer en nommant les requêtes divergentes.

**E2E Playwright** (`frontend/e2e/tests/federation/`, opt-in via `E2E_FEDERATION=1`) : le seul niveau qui couvre ce que l'utilisateur voit. Il vise l'instance **relayée**, donc une autre origine — d'où une session dédiée (`auth-federation.setup.ts`) et des projets Playwright séparés. Il s'exécute dans le conteneur frontend du CEN (Chromium système, l'image étant Alpine). Il a trouvé deux bugs qu'aucun test d'API ne pouvait voir :

- **le lien de fiche perdait l'instance d'origine** — les tuiles liaient par slug nu, or deux instances ont couramment le même slug : cliquer un résultat distant ouvrait l'homonyme local, sans rien signaler. D'où `referencePlan()` (`exploration.model.ts`), qui utilise `reference` (« rnf:camargue ») quand elle existe et retombe sur le slug sinon ;
- **le hub enveloppait la fiche** dans `{fiche: …}` là où une instance la sert à plat, cassant la promesse « même forme de réponse ». Le test de banc le masquait en déballant lui-même.

**Trois pièges, traités par le script — à connaître si on sort des rails :**

1. `docker-compose.hub.yml` **doit** garder `name: cicada_hub`. Sans nom de projet, Compose le déduit du dossier (« cicada ») et le service `db` du hub **détruit puis recrée le conteneur de la base de l'instance principale**.
2. Une base ayant vu la branche avant renumérotation porte `0004_federation_instance_id` et bloque au démarrage sur `column instance_id already exists` → renommer l'enregistrement en `0005_federation_instance_id` dans `utilisateurs.django_migrations`.
3. Changer l'identité d'une instance **périme tout son index** → `rebuild_search_index --purge`. `push_federation` refuse de publier s'il ne trouve aucun document sous l'identité courante, en nommant celle qu'il a trouvée.

#### Questions ouvertes (#636)

Authentification définitive (jetons propres à chaque instance, tenus dans le registre du hub ; la bascule vers OAuth2/OIDC dépend de #514) · identité nationale des organismes (décision MOA : SIRET ? annuaire RNF ?) · dédoublonnage inter-instances · gouvernance : qui consent à publier, et à quelle maille ?

### Database Schema Design

The application uses PostgreSQL with PostGIS and follows a multi-schema approach compatible with GeoNature and ODASE.
The application is named **Cicada** (`ccd_` prefix for custom schemas).

1. **utilisateurs schema** (GeoNature compatible): User management
   - `t_roles`: User accounts with email as unique identifier
   - `bib_organismes`: Management organizations
   - `cor_role_ep`: User-Site relationships with permissions
   - Django auth tables (auth_group, auth_permission, etc.)

2. **referentiels schema** (ODASE compatible): Protected areas
   - `t_espace_protege`: Protected areas with PostGIS geometries
   - `cor_ep_og`: Organization-Site relationships

3. **ref_nomenclatures schema** (GeoNature compatible): Reference data
   - `bib_nomenclatures_types`: Nomenclature type definitions
   - `t_nomenclatures`: Reference lists and categories

4. **ref_geo schema** (GeoNature compatible, adapté) : régions et départements — voir le point 12

5. **general schema** (ODASE compatible): Management plans
   - `t_plan_gestion`: Management plans
     - `plan_parent_id` FK self → chaîne de versions (plan initial → évaluation → plan révisé)
     - `id_type_document` FK nomenclature → type de document (PLAN_INITIAL, EVAL_MI_PARCOURS, PLAN_REVISE)
   - `cor_ep_pg`: Many-to-many between plans and sites
   - `t_plan_gestion_referents`: Plan referents relationships

6. **fichiers schema** (ODASE compatible): File attachments
   - `t_fichiers`: File attachments for management plans

7. **ccd_commons schema** (Cicada): Common utilities
   - `t_modules`: Application modules
   - `t_impersonation_log`: Admin impersonation audit

8. **ccd_notifications schema** (Cicada): Notifications system
   - `t_notifications`: User notifications
   - `t_validation_requests`: Validation workflow
   - `t_pending_users`: Registration requests

9. **taxonomie schema** (GeoNature compatible): Taxonomic reference (TaxRef)
   - `taxref`: Main taxonomy table (~700k taxa, PK: cd_nom)
   - `bib_taxref_rangs`: Taxonomic ranks
   - `bib_taxref_habitats`: Habitat types
   - `bib_taxref_statuts`: Taxonomic statuses
   - `t_meta_taxref`: Referential versioning
   - `vm_taxref_list_forautocomplete`: Materialized view with trigram index

10. **ref_habitats schema** (GeoNature compatible): Habitat reference (HabRef)
    - `habref`: Main habitat table (PK: cd_hab)
    - `typoref`: Habitat typologies (EUNIS, Corine Biotope, etc.)
    - `habref_corresp_hab`: Cross-typology correspondences
    - `habref_corresp_taxon`: Habitat-taxon correspondences
    - `autocomplete_habitat`: Denormalized table with trigram index

11. **ref_campanule schema** (Cicada/INPN): Catalogue des protocoles CAMPanule
    - `protocoles`: Protocoles de collecte (~224, PK: cd_protocole)
    - `methodes`: Méthodes de collecte (~15, PK: cd_methode)
    - `techniques`: Techniques de collecte (~178, PK: cd_technique)
    - `attributs`: Vocabulaire contrôlé (domaine, objectif, cible, matériel)
    - `prot_echantillonnage`: Plans d'échantillonnage
    - `docs_web`: Références bibliographiques
    - `prot_*_rel`, `meth_*_rel`, `tech_*_rel`: Tables de correspondance N-N
    - `autocomplete_protocole`: Table dénormalisée avec index trigramme

12. **ref_geo schema** (GeoNature compatible): Découpage administratif
    - `bib_areas_types`: Types de zones (`REG`, `DEP`)
    - `l_areas`: 109 départements + 26 régions (géométrie 4326, `id_area_parent` = région du département)
    - `cor_site_area`: Rattachement site ↔ zone, calculé par intersection PostGIS (`source` : `intersect` / `nearest` / `manual`)

13. **ccd_search schema** (Cicada): Index de recherche de l'exploration des données
    - `t_recherche_contenu`: une ligne par objet explorable (enjeu, facteur, pression, objectif LT/OP, indicateur, action) d'un plan **validé/modifié/archivé**, avec facettes dénormalisées et deux `tsvector` **générés** (`search_titre` pour le mode « titres uniquement », `search_full` pour le mode élargi)

**Database Configuration**:
```python
# search_path configured in settings/base.py
OPTIONS = {
    'options': '-c search_path=utilisateurs,referentiels,ref_nomenclatures,ref_geo,general,fichiers,ccd_commons,ccd_notifications,ccd_search,taxonomie,ref_habitats,ref_inpg,ref_campanule,public'
}
```

## Key Implementation Patterns

### Authentication & Permissions

- **User Roles**: Super Admin > Rédacteur Principal > Admin Organisme > Utilisateur
- **Rédacteur Principal** : Rôle intermédiaire entre super_admin et admin_og. Accès global en lecture/écriture à tous les plans, enjeux, opérations, indicateurs, fichiers, **sites et organismes** (cross-organisme). Peut lier directement un site à un plan (sans validation). **Peut gérer le cycle de vie des plans** (valider/archiver/évaluation), au même titre que l'admin organisme, le super admin et le référent du plan (#346). Seul le super_admin peut attribuer ce rôle (endpoints `set-redacteur-principal` / `remove-redacteur-principal`). Méthodes : `user.is_redacteur_principal()`, `user.can_manage_plan_lifecycle()`. Frontend : `authService.isRedacteurPrincipal()`, `authService.hasGlobalAccess()`, `canEditPlan` et `canManageLifecycle` dans plan-detail. Page admin dédiée : `/administration/redacteurs-principaux`.
  - **Pattern backend (IMPORTANT)** : `is_admin_organisme()` retourne `True` pour le RP. Dans tout `get_queryset()`, toujours vérifier `is_redacteur_principal()` **AVANT** `is_admin_organisme()` pour éviter un scoping incorrect à l'organisme. Pattern : `if user.is_super_admin() or user.is_redacteur_principal(): return queryset_global`.
  - **Pattern frontend (IMPORTANT)** : Ne jamais utiliser `!isSuperAdmin() && isAdminOrganisme()` pour scoper par organisme — le RP serait inclus. Utiliser `!hasGlobalAccess() && isAdminOrganisme()` via le signal `authService.hasGlobalAccess` (= `isSuperAdmin() || isRedacteurPrincipal()`).
- **Rédacteur externe** (`role_level='redacteur'`, #700) : compte d'un bureau d'étude (ou autre structure) missionné pour rédiger un PG. **Aucun plan par défaut** — ni par son organisme, ni par un site (`plan_scope_q()` / `PlanGestionViewSet._q_lecture()` ne retiennent que `CorRolePlan` + `referents`). Il trouve le plan via `GET /api/plans/plans/recherche-acces/?q=` (réservé à ce rôle, métadonnées seulement, plans archivés exclus) et demande l'**accès en saisie** (`plan_access` avec `request_as_referent`), validé par les référents du plan / l'admin de l'OG. Une fois référent : saisie, cycle de vie et exports comme tout référent, mais **jamais les suivis** (`suivi_scope_q()` vide → bilan, suivi des actions, tableau de bord, réalisation de la fiche action masqués). Son organisme devient **organisme rédacteur secondaire** du plan dès qu'il y est rattaché (signal sur `CorRolePlan` / `referents`, `apps/plans/redacteurs.py`), jamais organisme gestionnaire (#714). **#739** : `CorRedacteurPlan.principal` distingue le rédacteur principal ; le rattachement d'un rédacteur externe ne le remplace pas (à défaut de principal, l'organisme gestionnaire du site principal le devient). Le formulaire du plan fait foi (`organismes_redacteurs_ids` + `organisme_redacteur_principal_id`, helper `enregistrer_organismes_redacteurs()`) : l'organisme du bureau se modifie ou se retire comme les autres, sans ôter l'accès du rédacteur. `organismes_redacteurs_list` renvoie le principal en tête, avec `principal` / `externe`. Accès jusqu'au retrait du plan (« révoquer » dans « Gérer les utilisateurs » = `remove_member`, le rôle reste). Attribué par un super admin (`set-redacteur` / `remove-redacteur`, bouton dans `/administration/utilisateurs`) **ou par un référent du plan** depuis « Gérer les utilisateurs » (`POST /api/plans/plans/{id}/assign-redacteur-externe/` : rôle + référent, utilisateur simple uniquement, #714). Tag « Rédacteur externe » dans la liste des utilisateurs du plan (`is_redacteur_externe` sur les membres). La recherche de « Gérer les utilisateurs du plan » propose **tous les rédacteurs externes actifs de l'instance**, quel que soit leur organisme (`GET /api/plans/plans/{id}/redacteurs-externes/`, réservé à qui gère le plan — #737) : `/api/users/` borne l'admin organisme à son organisme et le référent à son profil. Frontend : `authService.isRedacteur()`.
- **Référent** (access level, not a role): User is "referent" if assigned as site referent (`CorRoleSite.referent=True`) or plan referent (`PlanGestion.referents`)
  - **Référent du plan = deux écritures tenues ensemble (#789)** : `PlanGestion.referents` et `CorRolePlan(referent=True)` se synchronisent par signaux (`apps/plans/signals.py` : `aligner_membres_sur_referents`, `aligner_referents_sur_membre`, `retirer_referent_avec_membre`) — écrire l'une suffit. Retirer le rôle (`referents.remove`) garde la ligne membre (`referent=False`) ; supprimer la ligne retire le rôle. Ne pas créer une ligne `CorRolePlan` après `referents.add` avec `objects.create` (contrainte d'unicité) : `get_or_create` / `update_or_create`. `remove_member` accepte un utilisateur présent dans l'une ou l'autre. Front : retirer (ou repasser membre) le dernier référent demande confirmation (`retireDernierReferent()`, `link-plan-referent-modal`).
- **Création d'un plan** (`CanCreatePlan`, `apps/plans/permissions.py`) : admin organisme et au-dessus (RP, super admin) sur n'importe quel site ; tout autre utilisateur **rattaché à un site** (`CorRoleSite`, référent ou simple membre) sur ce(s) site(s) uniquement — tous les sites du plan doivent être les siens. Être référent d'un plan n'ouvre pas d'autre site (le créateur devient référent de son plan — **sauf super admin et rédacteur principal**, qui ont déjà tous les droits, #736 ; `id_utilisateur_ajout` et `id_utilisateur_maj` gardent la trace du créateur). Rédacteur externe : jamais.
- **Permissions cycle de vie des plans** : Les actions de changement de statut et création d'évaluation sont réservées aux **référents du plan spécifique** (vérifié via `plan.referents.filter(pk=user.pk)`), aux admin_og, super_admin **et au rédacteur principal** (#346 — `can_manage_plan_lifecycle()` retourne `True` pour le RP). Permission DRF `IsReferent` + vérification objet dans la vue.
- **Permission Model**: Role-based with hierarchical access and Django groups
- **JWT Implementation**: djangorestframework-simplejwt, jeton d'accès **30 min** (renouvelé seul par `auth.interceptor.ts` sur un 401) + rafraîchissement avec rotation et **liste de révocation** (`token_blacklist` : la déconnexion révoque, `CHECK_REVOKE_TOKEN` : changer son mot de passe ferme les autres sessions, rafraîchissement compris). **Durée absolue d'une session** : `JWT_SESSION_DUREE_MAX_JOURS` (7 j), claims `session_debut` et `session_fin` (#856) posés à la connexion par `sessions.ouvrir()` et gardés par la rotation — tout nouvel émetteur de jetons doit l'appeler, un jeton sans ce claim ne se rafraîchit pas (`apps/authentication/sessions.py`, `RafraichissementSerializer` : aussi compte désactivé, mot de passe changé, compte retiré de UsersHub en mode GeoNature). Un compte désactivé (`Role.active = False`) est refusé dès la requête suivante (`apps/authentication/regles.py`, `JWTAuthentificationActivite.get_user`). Limite des essais de connexion par adresse (`NUM_PROXIES` pour la lire derrière les proxys) **et par compte** (`apps/authentication/echecs.py` : 10 échecs d'une adresse sur un compte la ferment pour ce compte ; au-delà de 30 échecs répartis, seules les adresses fautives sont refusées — le titulaire entre toujours d'une adresse sans échec ; la réinitialisation efface les compteurs). Connexions journalisées dans `audit.log` (`journal_connexion.py`), comme toute écriture de l'API (`AuditMiddleware`, après la vue). **Front (#856)** : seul un refus du rafraîchissement (400/401/403, `sessionRefusee()` d'`auth.service.ts`) clôt la session, et renvoie à `/auth/login?returnUrl=…&raison=session-expiree` (message « session expirée ») ; une coupure réseau ou un 5xx ne déconnecte jamais ; `SessionEcheanceService` prévient 10 min avant `session_fin` (`AuthService.finDeSession()`). Impersonation en lecture seule côté serveur (`IMPERSONATION_ECRITURE`, levée en développement), **une heure au plus**, close par `stop` ou la déconnexion (jeton refusé dès lors, `sessions.impersonation_refusee()`), jetons du super admin révoqués au départ et jamais gardés par le navigateur. Mots de passe locaux : 10 caractères et validateurs Django ; lien de réinitialisation valable 1 h
- **Security Middleware**: 3 custom middleware for headers, permissions, and audit
- **API Protection**: All endpoints protected by default except `/api/auth/`
- **Écrire dans un plan = droit sur CE plan** (`user_can_write_plan`, `apps/plans/access.py`) : référents du plan, admin d'un organisme gestionnaire, RP, super admin — jamais « référent de quelque chose ». Appliqué par `IsReferentOrReadOnly` / `PeutEcrireLePlan` à l'objet modifié **et** au plan de chaque clé reçue (`apps/plans/ecriture.py` : `id_pg`, `id_olt`, `pression_ids`, `metrique_id`…), plus le verrou brouillon sur le plan d'arrivée ; données de suivi (mesures, réalisations, vues `ecriture_de_suivi`) : périmètre de saisie des suivis. Champs de cycle de vie du plan en lecture seule (`statut`, `validation_step`…). Matrice de tests : `tests/integrite/test_droits_ecriture.py`
- **Permission check methods**: `user.is_super_admin()`, `user.is_redacteur_principal()`, `user.can_manage_plan_lifecycle()`, `user.is_referent()`, `user.can_manage_site(site)`
- **Administrer un compte** (`/api/users/users/`) : `user.peut_administrer_compte(cible)` — rang strictement supérieur (`Role.rang()` : super admin > RP > admin OG > autres) et même organisme hors super admin ; le rôle ne change jamais par la fiche (gestes dédiés, demande de validation), un admin détache un compte de son organisme sans le rattacher ailleurs ; mot de passe d'autrui : super admin seulement, le sien avec `old_password`. Matrice : `tests/integrite/test_comptes.py`
- **DRF classes**: `IsSuperAdmin`, `IsAdminOrganisme`, `IsReferent`
- **Decorators**: `@require_super_admin`, `@require_admin_organisme`

### Geospatial Handling

- Always use PostGIS for spatial operations
- Store geometries in EPSG:4326 (WGS 84), metropole and overseas alike; maps (Leaflet) display WGS 84 coordinates on Web Mercator tiles — there is no Lambert-93 display
- **The backend never reprojects (#687)**: it labels incoming coordinates as 4326. `verifier_wgs84()` (`apps/users/geo_utils.py`) rejects anything outside ±180 / ±90 — site geometry (`normalize_to_multipolygon`), reference point, action/realisation footprints (`GeoJSONGeometryField`). On the map (`leaflet-map-edit`), a shapefile must come as a `.zip` with its `.prj` (shpjs reprojects from it, UTM overseas included); a bare `.shp` is no longer accepted, a `.zip` without `.prj` and a GeoJSON outside WGS 84 are refused with a dedicated message (`shared/utils/geometry-import.utils.ts`)
- Use GeoJSON format for API responses
- Implement spatial indexes for performance

### Multi-tenancy & Relationships

- Management plans can span multiple protected areas
- Users belong to organizations with scoped permissions
- Suppression logique pour les comptes seulement ; plans, sites et organismes se suppriment physiquement — d'où les garde-fous : version validée non supprimable (sauf super admin), site lié à un plan validé ou partagé non supprimable, organisme portant du budget protégé (`PROTECT`), financeur / poste portant du suivi non supprimables (409)
- Audit trail for all plan modifications

## Critical Implementation Notes

1. **Database Migrations**: Always create reversible migrations
2. **API Design**: RESTful with consistent naming, pagination for lists > 20 items
3. **Frontend State**: Services as stores pattern, avoid NgRx for V0
4. **Testing**: Voir section "Testing" pour les détails. CI/CD via GitHub Actions.
5. **Security**: Input validation, output escaping, rate limiting
6. **Performance**: Redis caching for frequent queries, lazy loading for Angular modules
7. **Déploiement production** : Voir [documentation/docs/administration/releases.md](documentation/docs/administration/releases.md) pour la procédure complète (tag, build .deb, publication APT, déploiement serveur, pièges courants). Voir [documentation/docs/administration/installation.md](documentation/docs/administration/installation.md) pour l'installation initiale et l'import des référentiels (TaxRef, HabRef, nomenclatures) sur base PostgreSQL externe.
8. **Mise à jour sûre des instances (#796)** : le bouton « Mettre à jour », `apt install` et `dpkg -i` suivent **un seul déroulé**, `cicada-update deploy` lancé par le `postinst` (module `packaging/debian/usr/share/cicada/maintenance/cicada_maintenance.py`) : contrôle de l'espace disque → images (rien n'a changé si elles manquent) → arrêt → **sauvegarde vérifiée** → `CICADA_VERSION` → démarrage de web puis vérification des dépendants **qui tournaient avant** (relevés par `services_stables()` ; un service déjà en échec — constaté : worker Celery en boucle — est signalé en `avertissement`, il ne fait pas défaire ; web : un redémarrage = échec, compté depuis le lancement car Docker garde le compteur d'un conteneur relancé ; dépendants : doivent tourner 30 s sans redémarrer, dans les 4 min — celery-beat redémarre parfois au lancement) → sinon **retour automatique** (base restaurée, version et fichiers compose de départ — copiés par le `preinst` dans `/var/lib/cicada/maintenance/compose/<version>/`). Étape notée dans `maintenance/tentative.json` : une mise à jour interrompue est reprise au démarrage (`cicada-reprise.service`). Résultat pour la page *Administration › Mise à jour* : `update_result.json` (`statut` `reussie` / `annulee` / `echec_retour_fait` / `echec_sans_retour`, `cause`, `commande`) et `backups.json` (`last_backup` de `GET /api/system/version/` ; **#845** : `derniere_tentative` écrite à chaque sauvegarde, réussie ou non, et `backup_alert` — `echec` ou `ancienne` au-delà de 48 h, `alerte_sauvegarde()` d'`apps/system/api_views.py` — affichée par la page ; espace contrôlé avant d'écrire, `controler_espace_sauvegarde()` ; dossiers sans manifeste de plus de 24 h purgés, `purger_sauvegardes_interrompues()`). **#844** : `taches_alerte` (`apps/system/supervision.py`) — tâche `system.battement` toutes les 5 min (beat → worker, note son passage dans `LOG_DIR/battement-taches`) + `ping` du worker : `worker` (pas de réponse) ou `beat` (battement > 15 min), affichée par la page ; `healthcheck` sur chaque service du compose du paquet (vérifié par `packaging/tests/test_compose_paquet.py`). Commandes serveur, sans l'application : `cicada-update` (status, install, retry, rollback, resume), `cicada-backup` (sauvegarde quotidienne `cicada-backup.timer`, `--liste`, `--verifier`), `cicada-restore`. **Retour à une version plus ancienne (#800)** : `cicada-restore NOM --avec-sa-version` (`Instance.revenir_a()`) — la version d'une sauvegarde **avec sa base** (une ancienne version ne lit pas une base migrée depuis ; défaire les migrations perdrait des données), même filet que la mise à jour (images avant l'arrêt, sauvegarde de l'état actuel, retour automatique), défaisable par `rollback`. Chaque sauvegarde garde les fichiers compose de sa version (`compose/`, `source_compose()`) ; `.env` actuel conservé. Un `rollback` demandé s'écrit `retour_demande` dans `update_result.json` (succès, pas un échec pour la page) et sort en 0. La base est sauvegardée / restaurée par **`cicada-db`** (`backend/docker/cicada_db.py`, `/usr/local/bin/cicada-db` de l'image, **sans Django**) dans un conteneur ponctuel de `web` : la base que l'application utilise, Docker ou PostgreSQL existant. Restauration **tout ou rien** (une transaction, compte de l'application sans super-utilisateur, nombre de lignes de chaque table contrôlé avant le COMMIT). Le heartbeat annonce la version **en service** (`.env`), plus celle du paquet. Transition : la 1re mise à jour est pilotée par l'**ancien** `cicada-updater`, qui relancerait `up -d` après apt — le `postinst` sort donc en erreur après un échec dans ce cas seulement (`CICADA_UPDATER_V2` absent). Tests : `packaging/tests/test_maintenance.py` (serveur simulé, un test par cas d'échec), `backend/tests/apps/system/test_cicada_db.py` (vrai PostgreSQL, client 17 requis), banc `upgrade-rollback` / `upgrade-rollback-external`. Doc : `documentation/docs/administration/installation.md` §§ 6–7.
9. **Infrastructure (qui parle à qui)** : [documentation/docs/administration/infrastructure.md](documentation/docs/administration/infrastructure.md) — schéma des liens entre instance, serveur de bases, serveur de suivi (dépôt APT + API de suivi), hub et GHCR, cycle d'une release, commandes de vérification. Reproduite en local par `packaging/vm-bench/` (scénario `a-z`, `labo.sh`) : y rejouer toute modification d'un de ces liens avant la production.

## Django Administration Interface

### Access
- **URL**: http://localhost:8000/admin/
- **Login**: `admin` / `admin` (superuser)

### Features Implemented

#### Models Management
- **Users (Role)**: Complete user management with custom forms
  - Email-based authentication
  - Organization assignment
  - Staff/superuser permissions
  - User-Site relationships inline

- **Organizations (BibOrganismes)**: 
  - CRUD operations for managing organizations
  - Hierarchical structure support (parent organizations)
  - Contact information management

- **Sites**:
  - Geospatial support with interactive maps (PostGIS)
  - Site classification (RNN, RNR, PNR, ENS, etc.)
  - Surface area and geographic coordinates
  - Organization-Site relationships inline
  - **Contrainte unicité INPN** : Le champ `id_inpn` est unique en base de données
  - **Détection de doublons** lors de la création :
    - Si le code INPN saisi existe déjà → **alerte bloquante** avec message "Ce code INPN est déjà utilisé par un site existant"
    - Si le nom est similaire à un site existant → **suggestions non bloquantes** de sites similaires
    - L'utilisateur peut demander l'accès au site existant ou lier son organisme

- **Nomenclatures**: 
  - Reference data management
  - Hierarchical nomenclatures support
  - Type-based classification

#### Advanced Features
- **Autocomplete fields** for Foreign Keys
- **Inline editing** for relationships
- **Geographic interface** with maps for site geometry
- **Search and filtering** optimized for each model
- **Custom forms** for user creation/modification

### Test Data Available (via `python manage.py seed_testdata`)

Run `docker compose exec web python manage.py seed_testdata` to create:

- **6 Organizations**: RNF, CEN AURA, DREAL Nouvelle-Aquitaine, Parc Ecrins, OFB, **Écotone Conseil (bureau d'études)** — organisme indépendant sans site, porteur du rédacteur externe (#718)
- **7 Sites**: Camargue, Aiguilles Rouges, Grand-Voyeux, Vercors, Marais de Brouage, Scandola, Lac de Remoray
- **10 Users** actifs with different roles:
  | Email | Role | Organization | Sites | Notes |
  |-------|------|--------------|-------|-------|
  | admin@test.fr | Super Admin | RNF | Referent: Camargue | |
  | admin.rnf@test.fr | Admin Organisme | RNF | Referent: Camargue, Aiguilles Rouges | |
  | admin.cen@test.fr | Admin Organisme | CEN AURA | Referent: Grand-Voyeux, Vercors | |
  | referent.camargue@test.fr | Utilisateur | RNF | Referent: Camargue | |
  | referent.vercors@test.fr | Utilisateur | CEN AURA | Referent: Vercors | |
  | user.rnf@test.fr | Utilisateur | RNF | Membre: Camargue, Aiguilles Rouges | Voit automatiquement les plans liés |
  | user.cen@test.fr | Utilisateur | CEN AURA | Membre: Grand-Voyeux, Vercors | Voit automatiquement les plans liés |
  | **test@example.com** | Utilisateur | RNF | Referent: Camargue | **Email pour tests SMTP** ; seul compte qui n'a **pas accepté les CGU** (#746 — la fenêtre d'acceptation s'ouvre à sa connexion ; tous les autres comptes seedés les ont acceptées) |
  | redacteur.principal@test.fr | Rédacteur principal | RNF | — | Accès global aux plans |
  | **redacteur.externe@test.fr** | **Rédacteur externe** (#700) | Écotone Conseil (bureau d'études) | — | Référent du seul plan *Lac de Remoray (rédaction externalisée)* (brouillon, son bureau y est organisme rédacteur **secondaire** sous le gestionnaire du site #714/#739, Suivis masqués) + demande d'**accès en saisie en attente** sur *Grand-Voyeux 2022-2032* (à valider par admin.cen@test.fr) — #718 |

  **Password for all test users**: `Test123!`
- **Plans de Gestion (≥14)**: divers statuts (draft, valide, modifie, archive, avis_csrpn, comite_consultatif) avec associations sites/référents. Les chaînes Aiguilles Rouges et Vercors-Écrins exposent le statut `modifie` (plan révisé). Le plan *Grand-Voyeux 2022-2032* est seedé en `avis_csrpn` (workflow non-RNN) et le plan *Aiguilles Rouges 2027-2037* en `comite_consultatif` (workflow RNN, étape arrêté à venir) pour tester #277. Chaînes d'extension (#250 — prolongation = nouvelle version : v1 archivée → v2 étendue `modifie`), **années ancrées sur l'année courante Y** (`periodes_extension()` dans `plans_seeder.py`, noms sans années pour que le seed reste idempotent) : *Scandola* (Y-10 → Y-1, étendu +2 ans : toujours **en cours**, cumul max), *Grand-Voyeux RNR* (Y-11 → Y-2, étendu +1 an : échu l'an dernier, **reconductible**, #281), *Marais de Brouage ENS* (Y-12 → Y-3, étendu +2 ans : échu l'an dernier, #281). Leurs actions sont programmées jusqu'à l'échéance effective (#672). Verrouillé par `tests/apps/core/test_seed_chaines_prolongation.py` (2026 → 2040). *Vercors 2014-2024* (validé + en_revision, `next_rang_plan` pointant sur *Vercors 2026-2036* draft, #278). Panel évaluation mi-parcours (#276, 6 variantes) : *Camargue eval 2005* (archive historique), *Camargue eval 2025* (draft), *Vercors-Écrins eval 2026* (draft), *Lac de Remoray eval 2022* (avis_csrpn), *Vercors eval 2020* (comite_consultatif), *Aiguilles Rouges eval 2023* (modifie + is_mi_parcours=True).
  - Chaînes de versions : plan archivé → plan actif (via `plan_parent`)
  - 1 plan d'évaluation mi-parcours (brouillon, version 1.2, lié au plan Aiguilles Rouges)
- **Plans « Ventilation — … » (6)** : un plan de gestion **par mode de ventilation budgétaire** (`Operation.ventilation_mode`), pour la recette de la programmation — *aucune ventilation*, *par organisme*, *par type de budget*, *par organisme et type de budget*, *par type de budget et type de poste*, *par organisme, type de budget et type de poste*. Seeder : `seeders/ventilation_plans_seeder.py` (`--only=ventilation_plans`).
  - Tous en **brouillon** (donc éditables), sur le site Camargue (2 organismes gestionnaires : RNF + OFB), années `année courante −2 → +2` (2 années de suivi réalisé, l'année en cours, 2 années de prévisionnel pur).
  - Contenu **identique** dans les 6 plans (1 enjeu → OLT → NE → indicateur → métrique, 3 actions CS/IP/PA, 5 postes dont bénévoles et prestataire, mêmes jours et mêmes composants de coût) : **seul le stockage de la donnée budgétaire change**. Les totaux affichés doivent donc être les mêmes d'un plan à l'autre (139 800 € prévus, 269 j dont 94 j de bénévolat) — toute différence est un bug de la vue. **Exception (#759)** : en « aucune ventilation », le temps se réduit à un seul « Temps de travail total » par année (`apps/plans/rh_total.py`, `rhTotalUnique()` côté front, migration 0137) — ces deux plans affichent les mêmes 269 j, mais sans distinction agent / bénévolat.
  - Les modes « + type de poste » ne stockent **pas** `budget_fonctionnement` / `budget_investissement` (dérivés de leurs composants, cf. #624/#602) ; le coût salarial se recalcule via jours × `Poste.cout_jour`.
  - **Réglages du tableau budgétaire (#600)** : dès que le mode intègre le type de budget (les 4 derniers), deux cases s'affichent au-dessus du tableau de programmation — `Operation.declinaison_par_type_cout` (détail coût salarial / stage / prestataire / autres, **cochée par défaut** ; décochée → seules les enveloppes fonctionnement et investissement sont saisies à la main) et `Operation.cout_salarial_auto` (**cochée par défaut** = jours × coût jour ; décochée → coût salarial saisi, stocké dans `cout_salarial` / `cout_salarial_invest` sur l'année ou l'organisme). ⚠️ **#773 : le temps de travail par poste a sa propre case** « Déclinaison par type de poste » (`Operation.declinaison_par_poste`, au-dessus du tableau du temps de travail de la fiche action ; forcée dans les modes « + type de poste », au choix ailleurs, reprise par `ventilation-defaults`) — la déclinaison par type de coût ne l'impose plus (elle le faisait depuis #735 retour 21/10 ; migration 0140 : case posée pour les actions existantes à coûts détaillés). Règle : `tempsParPoste()` / `rhModeFor(mode, parPoste)` côté front, `temps_par_poste()` côté modèle et export. La 2e case n'est proposée que si les coûts sont détaillés **et** le temps décliné par poste (`salaryOptionAvailable(decl, parPoste)`) ; coûts détaillés sans poste → coût salarial toujours saisi (`salaryIsComputed(decl, parPoste, auto)`, `auto_salary` de l'export) ; les actions sans détail des coûts restent en « calculé », leur enveloppe contenant déjà tout. Le classeur d'import d'actions a sa colonne « déclinaison par type de poste » (#786) ; vide (classeur plus ancien), elle est cochée dès que les coûts sont détaillés. Migration 0134 : les actions existantes hors modes « + type de poste » avec coûts détaillés ont été figées en `cout_salarial_auto=False` (et `cout_salarial_auto_realise=False` si le seul suivi était détaillé) — leur salarial, jusque-là saisi, ne bascule pas en calcul. Les temps saisis par organisme avant le passage aux coûts détaillés restent affichés (sous leur organisme) dans le tableau par poste. Règle centralisée dans `shared/utils/operation-budget.ts` (`salaryOptionAvailable()` / `salaryIsComputed()`), utilisée par la fiche action ET le suivi. **Le suivi a ses propres réglages (#741)** — `OperationRealisationGlobale.declinaison_par_type_cout_realise` / `cout_salarial_auto_realise` (null = ceux de la programmation ; effectifs via `Operation.get_declinaison_par_type_cout_realise()` / `get_cout_salarial_auto_realise()`, exposés sur l'action ; `POST /api/plans/realisations/suivi-reglages/{operation_id}/`, donnée de suivi modifiable plan validé, refus 400 de décocher la déclinaison quand la programmation est détaillée). Front : `realHasCostDetail()` / `salaryIsComputedReal()` (`operation-budget.ts`), cases « Déclinaison par type de coût » / « Saisie automatique du coût salarial » au-dessus du budget de la saisie du suivi ; **#760** : 3e réglage `declinaison_par_poste_realise` (temps réalisé par poste ; `Operation.get_declinaison_par_poste_realise()`, forcé si `Operation.temps_par_poste()`, décoché sinon — refus 400 de le décocher ; une ligne de temps sans poste est refusée à l'upsert), case « Déclinaison par type de poste » au-dessus du temps de travail réalisé (`declinaisonPosteRealise()` pilote `computeRhMode()` du suivi), exports de suivi : `PlanFinance.par_poste_suivi` ; **#761** : une action sans réglage posé (`reglages_suivi_definis`) ni suivi saisi se voit proposer les deux déclinaisons du **1er suivi saisi du plan** (`GET /api/plans/operations/suivi-defaults/{plan_id}/`, pendant de `ventilation-defaults` #641 qui reprend, lui, la dernière action ; `proposerReglagesDuPlan()` / `persisterReglagesProposes()` dans la saisie du suivi — enregistrées au 1er enregistrement ou au 1er changement de case) ; prévu non détaillé → seules ses lignes de totaux restent (`tr.prev-detail` masquées). Exports : `real_detail` / `auto_salary_real` dans `services_export_finance.py`. **Par défaut, la case de la programmation vaut pour le réalisé (#722)** : cochée, le coût salarial réalisé = jours réalisés × coût jour ; décochée, il se **saisit au suivi** (`cout_salarial_realise` / `cout_salarial_invest_realise` sur `RealisationOperationAnnee` et `RealisationOperationAnneeOrganisme`) — fiche globale, Suivi des actions et exports lisent ce montant. Le layout de saisie (fiche action **et** suivi) découle donc du mode **et** de la 1re case, plus du seul « type de poste ». Source de vérité des totaux : `shared/utils/operation-budget.ts` (front) et `services_export_finance.py` (back). Dans le jeu d'essai, les modes sans « type de poste » ont `declinaison_par_type_cout=False` (ils stockent des enveloppes), et le seul plan **« par organisme, type de budget et type de poste »** a `cout_salarial_auto=False` : il stocke un coût salarial « saisi » — prévu **et réalisé** (#722) — égal au calcul automatique (jours × coût jour), de sorte que les totaux des 6 plans restent identiques tout en couvrant ce réglage. C'est aussi le support de recette de la reprise du paramétrage d'une action à l'autre (#641).
  - `RealisationsSeeder` **ignore** ces actions (préfixe de code `CAM-VENT-`) : leur suivi est posé par le seeder lui-même, cohérent avec chaque mode.
  - **Programmation globale (#735)** : `Operation.programmation_globale` — budget et temps de travail saisis **une fois pour la période** de l'action, sur une ligne `OperationAnnee` **sans année** (une seule par action, contrainte `uniq_operation_annee_globale`), exposée en `operation_annee_globale`. ⚠️ Le gestionnaire par défaut `OperationAnnee.objects` (donc `operation.operation_annees` et ses prefetch) **exclut** cette ligne : toute lecture « par année » l'ignore sans rien faire ; pour la lire, `OperationAnnee.tous` ou `operation.annee_globale` (copie de plan / d'action : passer par `tous`). Les années gardent leur programmation et leurs organismes (sans montant — le réalisé par organisme s'y rattache) ; le réalisé reste annuel et se compare au **total prévu** (pas de prévu annuel affiché). Front : `prevAnnees(op)` (`operation-budget.ts`) rend les lignes porteuses du prévu ; le formulaire range la colonne « Période » à l'index 0 de ses structures (`budgetAnnees()`), avec cumul (annuel → global) ou vidage (global → annuel) confirmés. Exports : colonne « Période (global) » (`GLOBAL_YEAR = None`, `with_global_year()` / `year_label()` dans `services_export_finance.py`) avant le TOTAL. Les actions existantes restent annuelles. Le classeur des actions (import / export « Actions, format réimportable », #786) la porte : lignes « Période » dans `Budgets` / `RH`. Jeu d'essai : plans *Ventilation globale — par organisme, type de budget et type de poste* (brouillon, actions `CAM-VENT-GLOB-ORGTYPEPOSTE-*`) et *Ventilation globale validée — …* (validé, suivi saisi, `CAM-VENT-VAL-GLOB-…`), mêmes totaux que les autres (139 800 €).
  - **Déclinaison par type de coût dans tous les modes (#735)** : la case s'ouvre aussi à « aucune » et « par organisme » ; le détail (salarial saisi, stage, prestataire, autres) y est rangé côté fonctionnement, **sans investissement** (`showInvest()`), dans les layouts `by_type_poste` / `by_org_type_poste`. Les actions existantes de ces modes ont été migrées à `False` (0131). Le coût salarial se calcule dès que les coûts sont détaillés et la case « automatique » cochée (`derivesSalary()` / `auto_salary`, #735 retour 21/10).
  - **Aucune distinction fonctionnement / investissement sans type de budget (#735, retour 21/10)** : en « aucune » / « par organisme », ni le budget ni le temps de travail ne sont catégorisés — saisie (`showInvest()` / `showRhCategorie()`), fiche action (`showTypeBudget()` ; `yearBudgetPrev/Real` rendent `fonctionnement: null`), suivi (colonne catégorie du temps réalisé masquée), fiches action Excel/Word, exports budget/RH (calés sur la ventilation **la plus détaillée** des actions du plan : `PlanFinance.is_org_ventilated` / `has_type_budget` / `has_cost_detail` / `par_poste`) et tuile Budget du Bilan (`budget.par_type`).
  - **Jumeaux validés « Ventilation validée — … » (6, #720)** : même contenu, statut **`valide`** (programmation figée, verrou #248, saisie du suivi ouverte), actions codées `CAM-VENT-VAL-*`. Le suivi y est **en cours de saisie** : année courante −2 complète, année −1 saisie pour CS et IP mais **pas pour l'animation (PA)**, année en cours entamée sur la **seule action CS**. Support de recette du passage fiche action → saisie du suivi ; verrouillé par l'E2E `suivi-saisie.spec.ts` (« #720 — ventilation maximale », totaux prévu/réalisé par organisme sur le plan *par organisme, type de budget et type de poste*). **Planification annuelle ajustée (#794)** de l'année en cours, même scénario dans les 6 : CS1 revue (+10 % sur coûts et temps — 7 600 → 8 360 €, mois sept.-oct.), IP1 reportée en année + 1 (suite décalée), PA1 « à revoir » (`_ajuster_planification()`, verrouillé par `test_seed_coherence_ventilation.py`). CS1 y porte aussi des **réglages propres à l'année** (retour 13/11, `_REGLAGES_CS1_ANNEE`, totaux inchangés) : coûts détaillés par type de coût (*aucune ventilation*, *par organisme*), temps par poste (*par type de budget*), coût salarial saisi (*par type de budget et type de poste*) ; les deux autres plans gardent ceux de l'action.
  - **Suivi et protocoles (#642)** : l'action CS de chaque plan porte un `SuiviInventaire` (statut, objectif, cible, fréquence, outils) et **2 protocoles** — un standardisé (CAMPanule) et un libre non respecté avec justification. Sans eux, la section « Protocole & objectifs » de la fiche action et son export Excel seraient vides.
  - **Plans composites (#763)** — réglages mélangés dans un même plan, libellé de chaque action = ce qui la distingue (totaux non comparables aux autres plans) :
    - *Ventilation composite — programmation* (brouillon, actions `CAM-VENT-COMPO-P1…P9`) : les 6 modes, coûts détaillés ou non (dont « aucune ventilation » et « par organisme » détaillés), coût salarial calculé ou saisi, programmation annuelle et globale (P5, P7), et P9 « aucune ventilation » à coûts détaillés **sans déclinaison par type de poste** (#773 : un seul temps de travail total, coût salarial saisi).
    - *Ventilation composite — suivi* (validé, `CAM-VENT-COMPO-VAL-S1…S4`) : réglages du suivi ≠ programmation — S1 temps réalisé par poste sans déclinaison programmée (#760), S2 coûts détaillés au seul suivi (#741), S3 coût salarial réalisé saisi (#722), S4 sans réglage ni suivi (se voit proposer ceux de S1, 1er suivi du plan — #761). Années : −2 complète, −1 partielle (S1, S2), année en cours entamée (S1).
  - **Emprise réalisée (#727)** : chaque suivi saisi des plans « Ventilation … » porte une `geom_realisee` qui recouvre en partie l'emprise prévue, décalée vers l'est et dimensionnée selon le taux de réalisation de l'année (`make_realised_geom()`, `seeders/_geo_helpers.py`) — la carte de la fiche de suivi montre ainsi prévu et réalisé. Leur métrique d'état (*Surface en bon état (ha)*) porte une grille de scores (≥ 120 ha = très bon) : les mesures 112 / 116 / 119 ha tombent en « Moyen » puis « Bon » (#727).
  - **Cohérence du jeu d'essai (#763)** : `tests/apps/core/test_seed_coherence_ventilation.py` relance le seed complet deux fois (idempotence) et passe chaque action au crible des règles actuelles (#759 temps total unique, temps par poste ↔ `temps_par_poste()`, pas d'investissement sans type de budget, coûts détaillés ↔ composants, salarial stocké seulement s'il est saisi, #760 temps réalisé, programmation globale, suivi sur une action CS du même type d'action #715). Règles communes aux seeders génériques : `seeders/_coherence.py` (`couts_detailles()`, `MONTANTS_VIDES`, `aligner_suivis_sur_actions()`). Un nouveau seeder d'actions doit passer ce test.
- **Suivi entre versions au même rang (#803)** — seeder `suivi_versions` (`--only=suivi_versions`), à partir de *Ventilation validée — par organisme, type de budget et type de poste* (contenu, suivi, ajustements recopiés ; actions `CAM-VENT-SVA-…` / `CAM-VENT-SVB-…`). Dans chaque v2 : **PA1 supprimée** (son suivi N-1, saisi sur la v1, y reste), **IP1 renommée** (« … — libellé revu dans la v2 », son suivi suit), **CS1 sans l'année N-2** dans sa programmation (l'année suivie est gardée sans prévu), **« Action ajoutée dans la v2 »** (sans suivi).
  - *Suivi entre versions — à valider (v1)* (validé, suivi saisi) → *(v2)* (brouillon) : valider la v2 fait passer le suivi.
  - *Suivi entre versions — déjà basculé (v1)* (archivé, bandeau « Le suivi se poursuit… ») → *(v2)* (modifié, porte le suivi) ; l'année N-1 de CS1 avait été ressaisie dans la v2 (« Ressaisi dans la v2 avant sa validation ») : elle prime, celle de la v1 y reste.
  - Verrouillé par `tests/apps/core/test_seed_coherence_ventilation.py`.
- **Plans réalistes au niveau des derniers chantiers** — seeder `plans_complets` (`--only=plans_complets`), sur Camargue, Aiguilles Rouges, Vercors-Écrins, Lacs et zones humides, Scandola, Remoray et Brouage, sans toucher à leur programmation :
  - **Financeurs (#790)** : montant prévu par financeur sur chaque action (réparti sur `budget_prevu()`, 60 / 40 ou 50 / 30 / 20), réalisé annuel au prorata du niveau. Cas de recette : *AR-PR01* (montants = 80 % du budget → alerte `ecart_budget`), mécénat à catégorie libre (*Fondation Nature & Découvertes*, CAM-SE02 / REM-TU06 / VER-CC01), financeur non prévu au suivi N-1 (*Commune des Saintes-Maries-de-la-Mer*, CAM-IP02), **Brouage sans montants** (facultatifs).
  - **Types complémentaires (#792)** : une action sur deux hors CS (surveillance → sensibilisation, entretien → animation, restauration → entretien + animation).
  - **Planification ajustée (#794)** de l'année en cours : *Camargue* — CAM-SE01 revue sans changement, CAM-SE02 revue à −15 % (mois d'automne, financeurs de l'année), CAM-GE01 non prévue, CAM-IP01 **reportée en totalité** (suite décalée, dernière année abandonnée), CAM-IP02 / CAM-TRANS01 à revoir ; *Aiguilles Rouges* — AR-CS01 revue ajustée, AR-CC01 **report partiel** ; *Vercors-Écrins* — VER-CS01 reportée, VER-PR01 revue. Une année reportée ne garde que le niveau « Reporté », une année non prévue aucun réalisé.
  - **Appariements (#770)** : référentiel propre de RNF et du CEN AURA vers Gestref, proposé à l'import des actions de leurs plans.
  - Les autres seeders suivent : **dernière activité** variée des comptes (#771, `DERNIERE_ACTIVITE_HEURES` ; `test@example.com` jamais connecté), notifications `plan_csrpn_transition`, `user_first_login`, `referentiel_actions(_suivi)`, journal de l'instance (`entity_type='instance'` : connexion GeoNature, paramètres, partage hub, simulation de passage), journal idempotent.
  - Verrouillé par `tests/apps/core/test_seed_plans_complets.py` (seed relancé deux fois).
- **FCR avec OO non relié (#731)** : dans le brouillon *Plan de gestion 2023-2033 - Lacs et zones humides continentales*, le FCR *Intégration dans les politiques territoriales* a son propre facteur d'influence et sa pression, et deux OO directs : l'un relié à cette pression, l'autre (*Siéger à la commission locale de l'eau du SAGE*) relié à aucune → alerte persistante en « Stratégie opérationnelle » (`fcrOosSansPression()`, `enjeux-list`) tant qu'un OO reste sans pression.
- **Suivi autonome « Suivi des prairies humides » (#715)** : suivi/inventaire sans plan (donc modifiable), type CS5, cible *Habitats et végétations* avec un habitat structuré (EUNIS E3.4), **2 protocoles** dont le premier porte période de suivi + documentation. Support de recette du suivi partagé entre le module Inventaires et la fiche action (rattachement depuis une action CS5). Les suivis autonomes du seeder `enjeux` ne sont plus recréés s'ils existent déjà.
- **Django Groups**: Super Administrateurs, Administrateurs Organisme, Utilisateurs
- **Nomenclatures**: Importées automatiquement au démarrage via `import_nomenclatures` (types de sites, évaluations, rédacteurs, documents plan, suivis, enjeux, etc.)
- **Validation Requests (32)**: Demandes de test avec différents statuts
  - 5 demandes `plan_access` en attente (pour tester la section "Plans en attente")
  - 1 demande `plan_access` **en saisie** (`request_as_referent`) du rédacteur externe sur Grand-Voyeux (fenêtre *Approuver (référent) / (utilisateur)*, #718)
  - Demandes `site_access`, `referent_validation`, `module_access`, etc.

### Authentication System (JWT)

JWT authentication is fully implemented and operational:

**Endpoints:**
- `POST /api/auth/login/` - Login with email/password → JWT tokens
- `POST /api/auth/refresh/` - Refresh access token
- `POST /api/auth/logout/` - Logout (blacklist refresh token)
- `GET /api/auth/me/` - Get current user info
- `GET /api/auth/health/` - Public health check
- `POST /api/auth/register/` - Public user registration (requires admin approval)
- `GET /api/auth/registration-status/` - Check registration request status

**Test credentials:** Voir section "Test Data Available" pour la liste complète des utilisateurs de test.

**Example usage:**
```bash
# Login
curl -X POST http://localhost:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"email": "admin", "password": "admin"}'

# Use token
curl -X GET http://localhost:8000/api/auth/me/ \
  -H "Authorization: Bearer {access_token}"
```

## Django Development Guide

### Understanding Migrations

Django migrations track database schema changes automatically. Voir les commandes dans la section "Development" ci-dessus.

**Migration Structure:**
- Each app has its own `migrations/` folder
- `apps/users/migrations/` → User, Site, Organization models
- `apps/core/migrations/` → Nomenclature models
- Dependencies between apps are managed automatically

**Example Workflow:**
1. Add field to `Site` model in `apps/users/models.py`
2. Run `makemigrations` → creates `0003_site_new_field.py`
3. Run `migrate` → adds column to database
4. Update `admin.py` to show new field (optional)

### Django Admin System

The admin interface is automatically generated from your models with minimal setup:

**Basic Registration:**
```python
# In admin.py - Basic interface
from django.contrib import admin
from .models import Site

admin.site.register(Site)  # Instant CRUD interface!
```

**Advanced Customization:**
```python
# Custom admin with enhanced features
@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ('nom_site', 'surf_off', 'active')  # Columns
    list_filter = ('active', 'marin')                  # Filters
    search_fields = ('nom_site', 'id_local')          # Search
```

### Key Files Structure

**`admin.py`** - Admin interface customization
- Form layouts and validation
- List display configuration
- Search and filtering options
- Inline editing for relationships

**`apps.py`** - App configuration
```python
class UsersConfig(AppConfig):
    name = 'apps.users'           # Python import path
    verbose_name = 'Utilisateurs' # Admin display name
    # Can include initialization logic in ready() method
```

**`models.py`** - Database structure
- Model definitions become database tables
- Field changes trigger migration generation
- Relationships define foreign keys

**`migrations/`** - Database version control
- Auto-generated when models change
- Applied in sequence to update database
- Should never be edited manually

### Development Best Practices

**Model Changes:**
1. Always backup database before major migrations
2. Test migrations on development data first
3. Use `--fake` only when you know what you're doing

**Admin Customization:**
1. Start with basic `admin.site.register(Model)`
2. Add custom `ModelAdmin` class when needed
3. Use `readonly_fields` for calculated fields
4. Leverage `autocomplete_fields` for better UX

**Apps Organization:**
- Keep related models in the same app
- Use `core` app for shared models (like nomenclatures)
- Each app should have a clear, single responsibility

**Permissions Testing:**
- Always run `docker compose exec web python test_permissions.py` after changes
- Test API endpoints with `docker compose exec web python test_permissions_api.py`
- Use `/api/users/permissions/` to debug user permissions
- Validate middleware headers in browser developer tools

**Security Best Practices:**
- All middleware are order-dependent in `settings/base.py`
- Custom permissions inherit from `BasePermission` 
- Decorators provide function-based permission checks
- Object-level permissions via model methods (`can_manage_organisme()`)

**API REST Users:**
- Complete REST API for user management at `/api/users/`
- Full CRUD with pagination, filtering, and search
- Role-based permissions and automatic data filtering
- Référence : OpenAPI, `documentation/docs/api/users.md`

**API REST Organismes and Sites:**
- Complete REST API for organizations and sites management
- GeoJSON support for PostGIS geometries (import/export)
- Nested routes `/organismes/{id}/sites/` and bulk operations
- Advanced geospatial filtering and search capabilities
- Référence : OpenAPI, `documentation/docs/api/organismes-sites.md`

**API REST Plans de Gestion:**
- Complete REST API for management plans at `/api/plans/plans/`
- Full CRUD with multi-site support and file attachments
- 20+ endpoints including GeoJSON, statistics, bulk operations
- Advanced filtering (25+ filters) and search capabilities
- Upload/download system for plan files (documents, maps, reports)
- **Cycle de vie des plans** :
  - `POST /api/plans/plans/{id}/change-status/` - Changement de statut (référent du plan, admin_og+)
    - Body : `{ "new_status": "valide" | "draft" | "archive" | "en_revision" | "avis_csrpn" | "comite_consultatif" | "arrete_pref", "is_mi_parcours"?: boolean, "date_avis_csrpn"?: "YYYY-MM-DD", "date_validation_comite"?: "YYYY-MM-DD", "date_arrete_pref"?: "YYYY-MM-DD", "numero_arrete_pref"?: string }`
    - Transitions : `draft↔valide`, `valide→archive`, `archive→valide`, `valide↔draft`, etc. (cf. `change_status` dans `views.py`). Les attributs orthogonaux `annees_extension` (#250) et `en_revision` (#278) sont gérés par des endpoints dédiés (`extend-duration` / `remove-extension`, `start-revision` / `end-revision`) et ne changent pas le statut.
    - **Routage automatique `draft → valide` (#275 / #276)** : si le plan a un `plan_parent` déjà validé, la cible devient `modifie` (ou `mi_parcours` si `is_mi_parcours=true`). Sinon (plan original, `plan_parent IS NULL`), reste `valide`. Le flag `is_mi_parcours` n'est applicable qu'à cette transition et **rejette** s'il existe déjà un `mi_parcours` dans la chaîne (unicité).
    - **Pop-up d'archivage automatique (#246)** : à la transition vers un statut validé (`valide`/`modifie`/`mi_parcours`), le frontend détecte les plans encore `valide` dans la `version_chain` (lien `plan_parent`) et propose d'archiver le plan précédent. Helper `findPreviousValidatedPlan(currentId, version_chain)` exporté depuis `shared/components/modals/archive-previous-plan-dialog/`. Si confirmé, un second `change-status` (`new_status: 'archive'`) est émis.
    - **Pop-up mi-parcours (#276)** : sur clic « Valider le plan » d'un brouillon enfant d'un plan validé, si **aucun** `mi_parcours` n'existe encore dans la chaîne, on affiche `MiParcoursPromptDialogComponent` (oui / non / annuler). Le choix alimente `is_mi_parcours`. Sinon (mi-parcours déjà présent), validation directe → `modifie`. Helper `shouldPromptMiParcours()` dans `plan-detail.component.ts`.
  - `POST /api/plans/plans/{id}/create-evaluation/` - Création d'une évaluation mi-parcours (référent du plan, admin_og+). Plan source doit être `valide` et de type plan (pas évaluation). Copie sites/référents, version incrémentée. **Copie aussi le contenu et les métadonnées** (#377).
  - `POST /api/plans/plans/{id}/duplicate/` - Duplication d'un plan avec options sélectives
  - **Copie complète d'une nouvelle version (#377)** : `duplicate`, `create-evaluation` et `create-next-rang` clonent **tout le contenu** (enjeux → hiérarchie → indicateurs → métriques + `MetriqueScoreBlock`, **suivis/inventaires**, **opérations** re-reliées aux nouveaux indicateurs/métriques avec années/financements/sites) **et toutes les métadonnées** du plan (dont validations administratives CSRPN), pour que la nouvelle version soit éditable sans impacter les anciennes. Seul le `statut` n'est pas copié (→ `draft`) ; les attributs de cycle de vie (`is_mi_parcours`, `en_revision`, `annees_extension`, `next_rang_plan`) ne sont pas hérités. Données empiriques exclues (mesures, réalisations) : au même rang, elles suivent le plan à la validation (#803, ci-dessous). Chaque action / indicateur / métrique / poste copié pointe sur son original (`origine`, posé par la copie ; `_dup` le remet à `None`, une action copiée dans le même plan part donc sans lien). Service : `PlanDuplicationService` (`creer_version()` — plan, sites, référents, membres et contenu en **tout ou rien** (#830), utilisé par `extend-duration`, `create-next-rang` et `create-evaluation` ; `copy_content()`, `build_version_plan()`, clone générique `_dup`).
  - **Un seul suivi par rang (#803)** : à la validation (`change-status` `draft → valide/modifie`) d'une version, le suivi des versions antérieures **du même rang** y est **déplacé** (pas copié) — réalisations annuelles et par organisme, RH et financeurs réalisés (postes remappés par `origine`, financeurs par nom), emprise, `OperationRealisationGlobale` (niveau global + réglages #741/#760), `AjustementAnnuel` (#794), mesures, `IndicateurMesure` / `IndicateurRealisationGlobale`. Correspondance par la chaîne `origine` ; une action supprimée garde son suivi sur l'ancienne version, une action ajoutée part vide, une année retirée de la programmation est recréée sans prévu (`periodicite=False`) ; une année déjà saisie sur la nouvelle version prime. Les versions antérieures sont marquées `PlanGestion.suivi_poursuivi_dans` (toujours la version qui porte le suivi, un seul saut) : `user_can_access_suivi(lecture=False)` / `assert_suivi_access()` refusent alors toute saisie (super admin compris), le détail expose `suivi_poursuivi_dans`, et les pages Suivis affichent `SuiviPoursuiviBannerComponent` (`features/plans/suivis/suivi-poursuivi-banner/`, lien vers la même page de la version qui porte le suivi). Supprimer la version porteuse rend le suivi à la précédente (`rendre_suivi()`, appelé par `destroy` et `delete-version`). Nouveau rang : rien ne bouge. Règles : `apps/plans/suivi_version.py` (paramétrable par modèles) ; rattrapage des versions existantes par la migration `plans.0153` (appariement code + libellé, `apparier_versions()`, puis `transferer_suivi()`). Tests : `tests/integrite/test_suivi_version.py`.
  - `POST /api/plans/plans/{id}/delete-version/` - Suppression d'une version de la chaîne (#348 ; référent du plan, admin_og+). CASCADE des liens + contenu, re-rattache les enfants au parent, **renumérote les versions du rang**. Exposé via la page « Paramètres du plan de gestion » (sous-entrée dépliable « Vue d'ensemble » de la sidebar, gestionnaires uniquement).
  - `GET /api/plans/plans/for-sites/?site_ids=1,2` - **Plans associés à un/des site(s)**, groupés par site et triés par rang. **Tous les statuts sont renvoyés, brouillons compris** (anti-prolifération : voir tout plan déjà existant sur le site, y compris non validé, pour éviter les doublons). Scopé aux permissions de l'utilisateur (`get_queryset`). Sert à la **création standard d'un PG** (page « Créer un plan ») pour : (1) alerter si un PG du même rang existe déjà sur le site, (2) proposer le rattachement au plan du rang précédent, (3) afficher le détail des PG déjà rattachés.
  - **Rattachement automatique du rang à la création standard (fil entre rangs)** : `POST /api/plans/plans/` accepte un `plan_parent_id` optionnel. `perform_create` ne le pose **qu'après validation serveur** via `PlanGestionViewSet._is_valid_rang_parent(parent, plan)` — **rang strictement inférieur**, **au moins un site en commun** — et si le créateur **peut écrire dans le parent** (`user_can_write_plan`). **Le statut du parent n'est PAS contraint : un parent en brouillon est autorisé** (anti-prolifération — permet de chaîner un nouveau rang à un plan existant non encore validé). Sinon le lien est ignoré (`plan_parent` reste NULL). Permet de conserver la chaîne de versions quand un nouveau rang est créé depuis la page d'accueil (et pas seulement via `create-next-rang`). Le front (page de création) propose une **case « Rattacher ce plan à la suite de … »** cochée par défaut ; le parent suggéré est le plan de rang le plus élevé strictement inférieur au rang saisi (à rang égal : un plan validé est préféré à un brouillon, puis version max) parmi les sites sélectionnés. Décocher la case → plan indépendant.
  - Chaîne de versions via `plan_parent` FK et `id_type_document` (nomenclature). Numérotation `version` en **entiers** (1, 2, 3…) par chaîne — `get_next_version()` calcule `max(versions de la chaîne) + 1` (#279).
  - Le serializer détail expose `version_chain` pour la timeline frontend (inclut `rang` et `type_site_mnemonique` du site principal).
  - **Statuts** :
    - `draft` — brouillon (éditable)
    - `avis_csrpn` — envoyé pour avis CSRPN (workflow #277, lecture seule)
    - `comite_consultatif` — avis CSRPN rendu, en attente de validation comité (workflow #277)
    - `arrete_pref` — validé par comité, en attente d'arrêté préfectoral (RNN uniquement, #277)
    - `valide` — plan original validé
    - `modifie` — plan validé puis modifié au moins une fois au sein du **même rang** (plan_parent validé ET `plan_parent.rang == self.rang`, #275). La première version d'un nouveau rang reste `valide` même si elle succède à un plan archivé/validé du rang précédent.
    - `archive` — terminé
    - **Attributs orthogonaux au statut** (un plan validé peut les cumuler) :
      - **Extension (#250)** : `annees_extension` (0, 1 ou 2). Helper `is_extended()`, badge contextualisé via `getExtensionBadgeKey()`. **Refonte (extension = nouvelle version)** : `POST extend-duration` (`{years: 1|2}`) ne pose plus l'attribut en place mais **crée un brouillon de version étendue** (`creer_version()`, #377 / #830) — même rang que le plan source, `plan_parent` = source, `annees_extension` = cumul (max 2 ans), copie sites/référents/membres/contenu/suivis. Le gestionnaire complète ce brouillon (actions + suivi des années ajoutées) puis le valide (→ `modifie`, même rang) ; la pop-up #246 propose alors d'archiver le plan d'origine. Une 1re extension de 1 an est **reconductible** d'1 an supplémentaire (cumul ≤ 2) depuis la version étendue validée. Conditions : plan source `valide`/`modifie`, pas de brouillon enfant en cours, fenêtre `[échéance effective − 1, +2]`. `peut_etre_etendu` (serializer) reflète ces règles. Endpoint legacy `remove-extension` conservé (efface l'attribut sur le plan courant). Frontend : `ExtendDurationDialogComponent` (choix limité au cumul restant), `applyExtension()` navigue vers le brouillon créé, le pop-up mi-parcours est inhibé sur une version étendue.
      - **En cours de révision (#278)** : champ `en_revision: bool`. Indique qu'un nouveau plan (rang suivant) est en cours d'élaboration. **La révision peut être lancée avant ou après le dépassement de `annee_fin`** — pas de contrainte temporelle. Le plan reste fonctionnellement validé. FK `next_rang_plan` (self-FK, `related_name=previous_rang_plans`) lie explicitement le brouillon du rang suivant. Endpoints : `start-revision` (payload optionnel `next_rang_plan_id`) / `end-revision`. Helper `is_in_revision()`. Modale `StartRevisionDialogComponent` au clic.
      - **Évaluation mi-parcours (#276)** : champ `is_mi_parcours: bool`. Indique qu'une modification est l'évaluation mi-parcours du plan. **Unique par chaîne** (un seul plan dans la chaîne peut porter le drapeau). Le statut de base est alors `modifie`. Au clic « Lancer l'évaluation mi-parcours » (bouton terra cotta dans la barre d'actions du plan-detail, visible quand `statut ∈ {valide, modifie}` et aucune mi-parcours déjà dans la chaîne), une modale `StartMiParcoursDialogComponent` propose 2 modes : (1) **créer** un brouillon de type EVAL_MI_PARCOURS via `create-evaluation` (existant), (2) **lier** à un brouillon existant. À la validation du brouillon, le popup `MiParcoursPromptDialogComponent` (#276) demande confirmation → `change-status` avec `is_mi_parcours=true` pose le drapeau (route `statut=modifie`). Helpers `is_mid_term()`, `chain_has_mi_parcours()`. Badge terra cotta dans l'UI.
      - Ces attributs **ne débloquent PAS l'édition** : seul `statut='draft'` autorise les modifications (#248).
    - Helpers modèle : `is_modification()`, `chain_has_mi_parcours()`, `is_rnn()`, `get_principal_site()`, `is_extended()`, `is_in_revision()`, `is_mid_term()`, constantes `VALIDATED_STATUSES`, `EXTENDABLE_STATUSES`, `CSRPN_WORKFLOW_STATUSES`.
  - **Workflow CSRPN (#277)** :
    - Chemin RNN : `draft → avis_csrpn → comite_consultatif → arrete_pref → valide` (ou `modifie`/`mi_parcours` selon `plan_parent` et flag).
    - Chemin non-RNN : `draft → avis_csrpn → comite_consultatif → valide` direct (l'étape `arrete_pref` est rejetée par le backend).
    - Annulation : tout statut CSRPN peut revenir en `draft`.
    - Champ `date_validation_cspn` renommé en `date_avis_csrpn`. Nouveaux champs `date_validation_comite`, `date_arrete_pref`, `numero_arrete_pref` (renseignés au passage de chaque étape).
    - Backend route automatiquement la transition finale (`comite_consultatif → valide` ou `arrete_pref → valide`) vers `modifie`/`mi_parcours` si le plan a un `plan_parent` validé (#275/#276).
    - Notifications email + in-app (`plan_csrpn_transition`, priorité high) envoyées aux référents du plan à chaque transition CSRPN, excluant le déclencheur.
    - Frontend : modale `CsrpnStepDialogComponent` (3 variantes : `csrpn` / `comite` / `arrete`) pour saisir date(s) et numéro d'arrêté. Boutons cycle de vie dédiés par statut.
  - **Badge d'extension contextualisé (#281)** : helper frontend `getExtensionBadgeKey(mnemonique)` route vers `plans.extension.badge_rnn` (RNN/RNR → « Prolongé »), `plans.extension.badge_pnr` (PNR → « En renouvellement »), `plans.extension.badge_ens` (ENS/ENSD → « Étendu ») ou `plans.extension.badge` par défaut. Affiché à côté du chip de statut quand `annees_extension > 0` (cf. `isPlanExtended()` dans `plan-detail.component.ts`).
  - **Permissions lifecycle** : référent du plan (`PlanGestion.referents`), admin_og, super_admin. Vérification spécifique au plan dans la vue (pas juste le rôle global).
- **Verrouillage des modifications hors brouillon (#248)** :
  - Permission DRF `CanModifyOnlyDraftPlan` (`apps/plans/permissions.py`) appliquée aux ViewSets : `PlanGestionViewSet`, `EnjeuViewSet`, `FacteurInfluenceViewSet`, `PressionViewSet`, `ObjectifLongTermeViewSet`, `NiveauExigenceViewSet`, `ObjectifOperationnelViewSet`, `ResultatAttenduViewSet`, `IndicateurViewSet`, `MetriqueViewSet`, `MesureViewSet`, `OperationViewSet`, `SuiviInventaireViewSet`. (`ResponsabiliteViewSet` exclue : rattachée à un site. `CorPgFichierViewSet` exclue (#713) : les documents du plan — arrêté, avis CSRPN, version signée — s'ajoutent/se retirent quel que soit le statut, par les référents et gestionnaires.)
  - Toute écriture (POST/PUT/PATCH/DELETE) sur le plan ou ses entités enfants → **403** quand `plan.statut != 'draft'`, indépendamment du rôle.
  - **Actions exemptées** : `change_status`, `duplicate`, `create_evaluation`, `assign_site/remove_site/replace_site`, `assign_referent/remove_referent`, `assign_member/remove_member`, et tout endpoint de consultation (GET).
  - **Mécanisme** : méthode `get_plan_de_gestion()` ajoutée sur tous les modèles concernés (`Enjeu`, `FacteurInfluence`, `Pression`, `OLT`, `NE`, `OO`, `RA`, `Indicateur`, `Métrique`, `Mesure`, `Operation`, `SuiviInventaire`, `CorPgFichier`) pour remonter au plan via la chaîne FK. Les ViewSets racines exposent `get_plan_for_payload(data)` pour bloquer les créations en amont.
  - **Frontend** : `canEditPlan()` inclut un check `isPlanDraft()` côté `plan-detail.component.ts` et `enjeux-list.component.ts`. Bannière `.lock-banner` (« Plan verrouillé en lecture seule ») affichée en haut des deux pages dès que `statut !== 'draft'`. L'endpoint `enjeux/by-plan/` retourne `plan_statut` pour alimenter la bannière. Les actions de cycle de vie (`canManageLifecycle()`) restent **inchangées** (accessibles hors brouillon).
  - **Statuts verrouillés en lecture seule** : tous sauf `draft` (`valide`, `modifie`, `mi_parcours`, `archive`, statuts CSRPN). Les attributs orthogonaux `annees_extension` (#250) et `en_revision` (#278) ne débloquent PAS l'édition. Cf. `EDITABLE_STATUSES = {"draft"}` dans `permissions.py`.
  - Pour modifier un plan validé / modifié / mi-parcours : repasser en brouillon (cycle de vie) ou créer une nouvelle version (duplicate / create-evaluation).
- **Suppression qui emporterait du suivi : refusée (#829)** : `SuppressionSansPerteDeSuiviMixin` (`apps/plans/suivi_porte.py`) sur les 10 ViewSets de l'arborescence (enjeu, facteur, pression, OLT, NE, OO, RA, indicateur, métrique, action) et dans les `unlink` qui suppriment le dernier rattachement (facteur, OO). Ce que la suppression emporterait est lu par le `Collector` de Django ; s'il contient du suivi réalisé (réalisations annuelles / par organisme, niveau global forcé, mesures, scores et évaluation forcés d'un indicateur) → **409 `porte_du_suivi`** avec `elements` (`type`, `libelle`, `suivi`, `ou` : l'écran où l'effacer). Le prévu (programmation, `AjustementAnnuel`) part avec l'action. Front : `ouvrirSiSuppressionRefusee(dialog, err)` (`shared/components/modals/suppression-refusee-dialog/`) dans chaque gestionnaire d'erreur de suppression. Tests : `tests/integrite/test_suppression_suivi.py`.
- **Lecture seule pour tout utilisateur lié au plan (#610)** :
  - **Règle** : *voir le plan implique voir son contenu*. Un utilisateur lié à un plan sans être « référent » (membre `CorRolePlan`, utilisateur rattaché à un site du plan, membre d'un organisme gestionnaire d'un site — **#714 : pas d'un organisme rédacteur**, simple mention qui n'ouvre aucun accès) consulte **toute** l'arborescence en lecture seule, que le plan soit en brouillon ou validé.
  - **Permission DRF `IsReferentOrReadOnly`** (`apps/plans/permissions.py`) remplace `IsReferent` au niveau des ViewSets de contenu : les méthodes SAFE sont ouvertes à tout authentifié, les écritures restent réservées aux référents (`Role.is_referent()`) et au brouillon (`CanModifyOnlyDraftPlan`). `IsReferent` reste utilisé tel quel sur les `@action` POST de cycle de vie.
  - **Périmètre de lecture centralisé dans `apps/plans/access.py`** : `plan_scope_q(user)`, `accessible_plan_ids(user)`, `scope_by_plan(queryset, user, paths, extra=None)`, `user_can_access_plan(user, plan)`, constante `INDICATEUR_TO_PG_PATHS` + helper `prefix_paths()`. Tous les `get_queryset()` de l'arborescence (enjeux → RA, indicateurs, métriques, mesures, opérations, réalisations, postes, suivis) passent par `scope_by_plan()` — ne **pas** réécrire un filtrage à la main dans un nouveau ViewSet.
  - **Ne plus utiliser `Q(id_pg__statut='valide')` comme critère de visibilité** : ce filtre historique ouvrait le contenu de tout plan validé à n'importe quel compte authentifié (y compris hors organisme). Il a été supprimé de tous les ViewSets.
  - Frontend inchangé : `canEditPlan()` / `isPlanManager()` masquent déjà les actions d'édition pour un consultant non référent.
- **Lecture d'exploration des écrans réels (#683)** : un plan **validé** s'ouvre à tout utilisateur connecté dans ses écrans réels (page du plan, arborescence, fiche action) depuis l'exploration des données, **sans données sensibles**. Mécanisme : `apps/plans/exploration.py` — `LectureExplorationMixin` sur les ViewSets de structure (`actions_exploration` = `retrieve` + actions « par parent », jamais `list`), périmètre élargi via `scope_by_plan(..., exploration=True)` / `q_exploration()`, réponse **élaguée** de `CLES_SENSIBLES` (mesures, réalisations, budget, RH, financement, personnes ; des documents, l'auteur, le chemin et la date de dépôt — les documents eux-mêmes restent affichés depuis #747 et s'ouvrent par `/api/public/documents/<uuid_public>/`) et marquée `acces_exploration: true` quand le lecteur n'est pas dans le périmètre #610. Front : `accesExploration` masque Suivis/Exports/Paramétrage, Utilisateurs du plan, Programmation/Réalisation de la fiche action ; bannière `plans.lifecycle.explorationBanner.*`. Mot cherché surligné via `?q=` et `SurlignerDirective` (`shared/directives/`). Voir [docs/RECHERCHE.md](docs/RECHERCHE.md).
- **Suivis en lecture seule pour les utilisateurs liés au plan (#740)** : le volet Suivis (bilan, suivi des actions, tableau de bord, saisies) est **consultable** par les membres déclarés du plan (`CorRolePlan`) et les utilisateurs rattachés à un de ses sites ; la **saisie** reste aux référents du plan, référents validés d'un site, admin de l'organisme gestionnaire, RP et super admin ; le rédacteur externe n'y accède jamais (#700). Backend : `suivi_scope_q(user, lecture=False)` / `scope_suivi_by_plan(..., lecture=)` / `assert_suivi_access(user, plan, lecture=)` (`apps/plans/access.py`) — `lecture=True` sur les GET (`by-plan`, `bilan*`, listes des réalisations, `suivi-reglages` en GET), périmètre de saisie inchangé pour toute écriture (un membre référent d'un autre site passe `IsReferentOrReadOnly` mais reste hors périmètre). Le détail du plan expose `peut_voir_suivis`, `peut_saisir_suivis`, `peut_exporter` (`user_can_export_plan()`, règle unique des exports). Front : `canViewSuivis` de la sidebar (entrée `peutVoirSuivis` fournie par plan-detail, sinon relue), `lectureSeule` / `saisieBloquee` dans les saisies (bandeau `plans.suivis.readOnlyBanner`), exports masqués par `peutExporter`.
- **Planification annuelle ajustée (#794 — lots 1 modèle + API, 2 page en lecture, 3 formulaire et report, 4a suivi des actions, 4b saisie du suivi, 4c Bilan et niveau global, 5 exports, 6 E2E)** : la programmation du plan (`OperationAnnee`…) reste la **référence** ; chaque année le gestionnaire revoit chaque action et en ajuste l'année dans une **surcouche** `AjustementAnnuel` (`general.t_ajustements_annuels`, une ligne par action × année, mêmes champs de coût que `OperationAnnee` + `statut` planifiee/non_prevue/reportee, `annee_report`, `report_de`, mois, `commentaire`, `date_revue`) et ses filles `AjustementAnnuelOrganisme` (organisme `PROTECT`), `AjustementAnnuelRH`, `AjustementAnnuelFinanceur` (montant annuel ; le PG n'a qu'un montant global, #790) — `models_planification.py`. **Pas de ligne = le plan**. Règles dans `apps/plans/planification_annuelle.py` (`Planification(plan, operations)` : `pg()`, `effectif()`, `resume()`, `diverge()`, `annee_fixee()`, `reports_entrants()`, `reste_a_faire()`, `apercu_report()` / `reporter()`, `ecrire()`) — ne pas les réécrire ailleurs : **report total** = l'année passe « reportée » et toute la suite est décalée d'autant (ajustée ou non) ; une année avec du réalisé saisi (niveau ≠ `REPORTE`) ne bouge ni ne reçoit ; au-delà de `annee_fin_effective` = abandonné (rendu dans l'aperçu) ; **report partiel** = la cible reçoit en plus prévu − réalisé, rien ne bouge ; réalisation en avance = l'année est simplement planifiée ; `PUT` marque l'action **revue** (même sans changement), une année modifiée par un décalage perd sa revue. Totaux par les helpers des exports (`regles_salaire_prevu()`, `ajouter_temps_prevu()`, `ajouter_couts_organisme_prevu()`, `ajouter_couts_annee_prevu()` de `services_export_finance.py`, aussi utilisés par `build_action_finance`). API (`views_planification_annuelle.py`) : `GET /api/plans/planification-annuelle/plan/{id}/?annee=` (tableau, `revues`/`total`), `GET|PUT|DELETE …/operation/{id}/{annee}/`, `POST …/operation/{id}/{annee}/report/` (`partiel`, `apercu`) ; droits du suivi (#740, jamais le rédacteur externe), écriture sur plan validé seulement (409 `plan_non_valide`). Jamais vers l'exploration ni le hub (canari), pas copié dans une nouvelle version : au même rang, déplacé avec le reste du suivi à sa validation (#803) ; poste / financeur portant un ajustement non supprimables (409). Front (lot 2) : page « **Ajustement planification annuelle** » (`/plans/:slug/planification-annuelle?annee=`, `PlanPlanificationAnnuelleComponent` dans `features/plans/suivis/planification-annuelle/`, entrée du menu Suivis `activePage='planification-annuelle'`) — année, « X / Y actions revues » + jauge, filtres (statut, à revoir, divergent, recherche), tableau statut / mois / plan de gestion / ajusté (écart) / revue, total (hors actions globales côté plan) ; `PlanificationAnnuelleService`, modèle `planification-annuelle.model.ts`, couleurs `PLANIFICATION_STATUT_TAG` (`tag-icons.ts`), clés `plans.suivis.planificationAnnuelle.*`. Formulaire (lot 3) : `/plans/:slug/planification-annuelle/:operation_id/:annee` (`AjustementAnnuelComponent`, `ajustement/`), disposition par `dispositionAjustement()` (`ajustement-layout.ts` — budget par organisme ou sur l'année, fonctionnement / investissement, coûts détaillés, salarial calculé (`salaireCalcule()`) ou saisi, temps par poste / organisme / total, à partir de `hasTypeBudget` / `rhModeFor` / `salaryIsComputed` d'`operation-budget.ts`), total en direct par `yearBudgetPrev()` (`totauxSaisis()`), valeur du plan à côté de chaque champ, « Enregistrer et passer à la suivante » (ordre du tableau), « Revenir au plan de gestion », report par `ReportAjustementDialogComponent` (`report-dialog/` : année, total / reste à faire, aperçu puis confirmation ; désactivé tant que la saisie n'est pas enregistrée). Le détail de l'API porte `choix` (organismes, postes avec coût jour, financeurs nommés). Suivi (lot 4a) : `GET /api/plans/planification-annuelle/plan/{id}/ajustements/` (toutes les années ajustées, lignes de temps avec `poste_cout_jour` / `poste_id_organisme`) et `operationAjustee(op, ranger(ajustements))` (`shared/utils/planification-effective.ts`, pendant front de `Planification.effectif()`) : copie de l'action dont les années portent le prévu ajusté (`ajustee: true`), le réalisé restant celui des années du plan (organisme retiré mais suivi : ligne gardée sans prévu). Suivi des actions : `FlatOperation.operation` = action ajustée (icônes, planification mensuelle, réalisé), `FlatOperation.pg` = plan ; onglets Budget / RH à trois colonnes par période (Prévu PG / Prévu ajusté / Réalisé, gabarit `cellulesAgg`, export du tableau idem) ; page globale d'une action : prévu ajusté, plan au survol. Jeu d'essai : voir « Ventilation validée ». Saisie du suivi (lot 4b) : `operation` = action ajustée, `operationPg` = plan, remplies une fois l'action ET les ajustements reçus (`afficherQuandPret()`) ; encadré de l'année (`infoAjustementAnnee()`, plan au survol) ; « Reportée » ajouté aux niveaux proposés pour une année reportée et pré-sélectionné tant que rien n'est saisi (`proposerNiveauReporte()`) ; réalisé par organisme sans ligne au plan : upsert `realisations-organismes/upsert/` par `id_operation` + `annee` + `id_organisme` (ligne et année créées sans prévu, comme #418), enchaîné après l'année. Bilan et niveau global (lot 4c) : `ajustements_par_annee(op_ids)`, `est_planifiee(oa, ajust)`, `prevu_de(oa, ajust)` (`planification_annuelle.py`, un `AjustementAnnuel` a les champs d'une année du plan) ; `/bilan/` et `/bilan-series/` comptent prévu et statuts prévu × réalisé sur la planification ajustée (une action globale ajustée perd son prévu « sur la période ») ; `Operation.compute_niveau_realisation_global(annees, ajustements=)` sur les années planifiées après ajustement (années ajustées sans ligne au plan comptées sur toute la période) ; `build_action_finance(op, …, ajustements=)` remplace le prévu des années ajustées (réalisé inchangé) — filtre organismes du Bilan, et base des exports du lot 5. Exports (lot 5) : classeur « Planification annuelle » d'une année (`services_export_planification_annuelle.py`, `GET /api/plans/plans/{id}/export-planification-annuelle-xlsx/?annee=`, page Exports + bouton de la page de l'ajustement) — onglets Budget (plan / ajusté / écart, + par organisme), RH, Financeurs, Calendrier (● ajusté, ○ plan seul) ; suivi budgétaire et RH : trois colonnes par année dans les onglets par organisme et TOTAL (`_ActionMatrix(…, ajuste=True)` : Prévu PG / Prévu ajusté / Réalisé, `_ajustees(pf)`) ; fiche de suivi : temps et budget en trois colonnes (`_cmp3`, D:E / F:G / H:I) et ligne « Planification ajustée ». E2E : `features/planification-annuelle.spec.ts`. **Retour 13/11** : réglages de saisie propres à l'année (`AjustementAnnuel.declinaison_par_type_cout` / `cout_salarial_auto` / `declinaison_par_poste`, null = ceux de l'action, migration 0151) — `reglages_annee()` / `action_reglee()` (`services_export_finance.py`) appliqués au tableau, au Bilan (`_prev_budget` d'un ajustement = `couts()`), à `build_action_finance` (règles de salaire par année ajustée) et aux exports ; les déclinaisons de la fiche action s'imposent (400) ; `convertir()` + `POST …/operation/{id}/{annee}/reglages/` réécrit la saisie en cours, total conservé (enveloppe ↔ autres coûts, salaire calculé → saisi, temps par poste regroupé), aussi au report partiel entre années de réglages différents (`additionner(…, op, postes)`). **Retour 17/11** : passer l'année « par poste » retire le temps saisi sans poste (`convertir(…, a_repartir=False)` ; le report partiel le garde, « à répartir », `a_repartir=True`) ; la colonne « Plan de gestion » du formulaire se lit avec les réglages du plan (`montantPg()` / `dispositionPg`), jamais ceux de l'année. Front : `reglagesDeLAnnee()`, `totauxBudget()` (`ajustement-layout.ts`), `oa.reglages_ajustes` lu par `operation-budget.ts` (`reglesDeLAnnee()`) ; formulaire : cases au-dessus du temps et du budget, lignes de total (et colonne « Total » par organisme), synthèse « Plan de gestion pour N », action revue ouverte en lecture + « Modifier », « Annuler les modifications de N » ; export : onglets « Détail budget N » (`_budget_postes`) et « Détail RH N ». Intégration au suivi (Budget / RH sur 3 colonnes, saisie, planification mensuelle, Bilan), exports.
- **Exports réservés aux référents du plan** :
  - **Règle** : la lecture seule (#610) s'arrête à la consultation dans l'application. Les **exports** (`export-*`) extraient l'intégralité du contenu du plan (documents rédigés, arborescence, fiches action, budget, RH) : ils sont réservés aux **référents du plan** et aux gestionnaires (**admin organisme**, **rédacteur principal**, **super admin**) — même audience que « Paramétrage » et « Suivis ».
  - **Backend** : `PlanGestionViewSet._can_export_plan(user, plan)` (= `can_manage_plan_lifecycle()` ou `plan.referents`) + `_get_plan_for_export()` (403 sinon), appliqué aux 10 actions détail `export-arborescence-xlsx`, `export-arborescence-presentation-xlsx`, `export-fiches-actions-xlsx`, `export-fiches-actions-docx`, `export-rh-previsionnel-xlsx`, `export-rh-suivi-xlsx`, `export-budget-previsionnel-xlsx`, `export-budget-suivi-xlsx`, `export-plan-docx`, `export-actions-xlsx`. Les classeurs **exemples** (`example-*-xlsx`, `detail=False`, indépendants d'un plan) restent ouverts à tout authentifié.
  - **Fiches de suivi des actions (#727)** : `services_export_fiche_suivi.py` → `build_fiche_suivi_workbook(plan, annee, operation_ids=None)` — une fiche (onglet) par action dont le suivi est saisi l'année choisie, rappel de l'indicateur d'état / de pression et de l'OLT / OO en tête (libellés selon la branche, `cadre_labels()` #766), niveau, opérateurs et financeurs **réalisés seuls** (retour 30/10, plus de colonne « Prévu » ; la ligne « Financeurs » nomme les financeurs prévus par l'action puis ceux ajoutés au suivi de l'année, même sans montant, `_financeurs_de_l_annee()` — #790 retours 09/11 et 13/11 ; le texte libre `financeurs_realises` n'est plus saisi au suivi, il n'est lu que pour les suivis antérieurs), prévu / réalisé (temps par poste, budget par poste de dépense — `_budget_postes()` partagé avec l'onglet « Détail par action » des exports de suivi #754, précédé d'une « Synthèse par action » (une ligne par action, `_synthese_sheet()`) —, indicateurs de réponse, grille « résultat de l'indicateur d'état / de pression » (mesure de l'année — à défaut la dernière antérieure, N-1, N-2…, `_mesure_au_plus_tard()` — rangée dans la colonne de son score, `_mesure_to_score()`), carte prévue + réalisée — `_geom_png(prevu, realise=…)` —, commentaires). Endpoints : `GET /api/plans/plans/{id}/export-fiches-suivi-xlsx/?annee=` (page Exports, sélecteur d'année) et `GET /api/plans/operations/{id}/export-fiche-suivi-xlsx/?annee=` (bouton « Exporter la fiche de suivi » de la saisie du suivi, `peut_exporter`), mêmes droits que les autres exports.
  - **Montants par financeur (#790, facultatifs)** : `Financeur` (`general.t_financeurs`, propre au plan : nom + catégorie `CATEGORIE_FINANCE` **ou** `categorie_libre` propre au plan ; même nom + même catégorie = un seul, `Financeur.pour()` ; migration 0145 : regroupement des `FinanceOperation` existantes). `FinanceOperation.id_financeur` + `montant` (prévu **global** sur l'action ; `libelle` / `id_categorie` restent la copie du financeur, lue par exploration / exports). `RealisationFinanceur` (montant **annuel** au suivi, financeur non prévu accepté ; imbriqué `financeurs` dans l'upsert du suivi, replace-all). Bilan : `apps/plans/financeurs.py` (`bilan_financeurs()`, **source unique** pour l'API — `financeurs_bilan` du détail de l'action, élagué en lecture d'exploration — et les exports ; alerte `ecart_budget` si la somme ≠ budget prévu, jamais bloquante). API : `/api/plans/financeurs/` (+ `by-plan/{id}/`), droits des postes. Front : section « Financeurs » de la page « Postes / RH / Financeurs » (`PlanFinanceursComponent`), montants dans le formulaire d'action (datalist des financeurs du plan), tableau bilan de la fiche action, tableau annuel de la saisie du suivi. Exports : fiches action Excel / Word (`financeurs_rows()`), fiche de suivi, onglet « Par financeur » des budgets prévisionnel / suivi, onglet `Financements` du classeur des actions (#786). Copie de plan / d'action : rattachée aux financeurs du plan cible. Fiche publique : jamais (budget et financement ne sortent pas). Jeu d'essai : plans « Ventilation … » (prévu 60 / 40 du budget de l'action, réalisé annuel).
  - **Actions au format réimportable (#786)** : page Exports, « Actions (format réimportable) » = `export-actions-xlsx` (`build_actions_workbook()`), réimportable **sur une autre instance** après l'arborescence, dans un plan sans action (création seule). Reste de la fiche (années et mois, emprises GeoJSON découpées, sites par code INPN, métriques, suivis et protocoles CS, fonctions des postes, réglages #773 / programmation globale #735) et **résolution des références par nom** (indicateur, organisme, poste créé s'il manque) dans `apps/plans/services_import_actions_fiche.py`. Les règles de paramétrage de l'import suivent `operation-budget.ts` : `_salary_option_available(detail, par_poste)`, `_rh_target(mode, par_poste)`. Seule la programmation voyage, pas le réalisé. **Type d'action** écrit `CODE — libellé` (`referentiel_actions.libelle_type_action()`) ; à l'import, un type d'une version antérieure du référentiel (désactivé) est converti selon la table de la version en service — sûre / probable → équivalent, à arbitrer → gardé et « à actualiser » (`ResolveurTypesImport`, `journaliser_import()` l'inscrit dans le passage en service) ; inconnu → erreur (retour 09/11).
  - **Classeur d'arborescence réimportable (#787, format 1.1)** : `services_import.py` exporte et relit le paramétrage des métriques — format, pondération, état de référence, bloc principal (onglet `Metriques`), blocs complémentaires (`Blocs`) et grille de scores (`Grilles`, une ligne par métrique × bloc (0 = principal) × palier). Onglets `optional` : un classeur 1.0 s'importe encore. Seuils contrôlés (avertissement, la grille est reprise telle quelle — des grilles antérieures aux contrôles existent) par `apps/plans/grille_metrique.py` (`erreurs_grille()`), **source unique des règles de la grille**, utilisée aussi par `MetriqueSerializer.validate`. Les mesures ne font pas l'aller-retour.
  - **Export d'UNE fiche action (#642)** : `GET /api/plans/operations/{id}/export-fiche-xlsx/` produit le classeur de cette seule action (`build_fiche_action_workbook(plan, operation_ids=[…])`, rendu identique à l'export du plan). Même règle de droits, revérifiée dans `OperationViewSet.export_fiche_xlsx` (le plan est résolu via `operation.get_plan_de_gestion()`). Côté UI, la barre de la fiche action expose un bouton unique **« Exporter ou imprimer »** → `ExportFicheActionDialogComponent` (format impression/PDF ou Excel ; le choix des sections #532 vit dans cette modale et ne vaut que pour l'impression).
  - **Fiches action au format Word (#662)** : `services_export_fiche_action_word.py` → `build_fiche_action_docx(plan, operation_ids=None)`, **même contenu que la fiche Excel** (cadre, détails/protocoles, emprise, volet financier prévisionnel par organisme selon le mode, programmation annuelle et mensuelle, financeurs, indicateurs de réponse et grilles), une fiche par page en A4 paysage. Les deux formats partent de `actions_a_exporter(plan, operation_ids)` (mêmes actions, même ordre, codes locaux) et réutilisent les fonctions de données de la fiche Excel — ne pas dupliquer un calcul dans le module Word. Endpoints : `GET /api/plans/plans/{id}/export-fiches-actions-docx/` (page Exports du plan, bouton « fiches action (Word) ») et `GET /api/plans/operations/{id}/export-fiche-docx/` (3e format « Word » de la modale « Exporter ou imprimer »), mêmes droits que les autres exports (`OperationViewSet._export_fiche`).
  - **Bouton « Générer » des pages du plan (#795)** : `PlanGenerateMenuComponent` (`features/plans/exports/plan-generate-menu/`) — menu des exports de la page, pris dans le catalogue partagé avec la page Exports (`plan-exports.catalog.ts` : `planExportCatalog()`, `PLAN_EXPORT_GROUPS`, `enregistrerFichier()`), « Imprimer / PDF » (`[imprimer]`, Bilan et Tableau de bord) et « Tous les exports du plan… ». Le bouton déclencheur reste dans la page (`[matMenuTriggerFor]="gen.menu"`), affiché si `peut_exporter`. Les exports d'une année restent sur la page Exports.
  - **Frontend** : `canViewExports()` dans `plan-sidebar` (= `effectiveCanManage()`) masque l'entrée « Exports » ; `PlanExportsComponent.canManage()` affiche `plans.exports.noPermission` et bloque `download()` à la place des boutons.
- Référence : OpenAPI, `documentation/docs/api/plans.md`

**API REST Notifications & Validations:**
- Validation requests API at `/api/validations/`
- Request types: `user_registration`, `site_access`, `plan_access`, `referent_validation`, `plan_site_link`
- Status workflow: `pending` → `approved` / `rejected` / `cancelled` / `expired`
- Endpoints:
  - `GET /api/validations/` - List validation requests (filtered by user role)
  - `GET /api/validations/pending/` - Pending requests for current validator
  - `GET /api/validations/my-requests/` - Current user's own requests
  - `POST /api/validations/{id}/approve/` - Approve a request
  - `POST /api/validations/{id}/reject/` - Reject a request
  - `POST /api/validations/request_plan_site_link/` - Demande de lien plan-site (body: `{plan_id, site_id}`)
  - `GET /api/notifications/` - User notifications
  - `POST /api/notifications/{id}/read/` - Mark notification as read
  - `POST /api/notifications/read-all/` - Mark all as read

**Validation plan-site link** (`plan_site_link`) :
- **Droits** : référent du plan, membre du plan, référent/membre du site, admin_og+
- **Lien direct** (sans validation) : super_admin, admin_og+référent site, référent plan+référent site
- **Validation requise** : dans tous les autres cas
  - Si le demandeur est **référent du plan** → validateurs = référents du site + admin_og du site
  - Sinon (membre du plan, référent/membre du site) → validateurs = référents du plan
- **Approbation** : crée `CorSitePg` + notifie le demandeur + notifie les référents du plan

**Types de notifications disponibles:**
| Type | Description | Déclencheur |
|------|-------------|-------------|
| `welcome` | Bienvenue | Activation du compte après validation |
| `validation_request` | Demande de validation | Nouvelle demande reçue (pour validateurs) |
| `validation_approved` | Validation approuvée | Demande approuvée |
| `validation_rejected` | Validation rejetée | Demande rejetée |
| `user_associated_site` | Associé à un site | Ajout comme membre d'un site |
| `user_associated_plan` | Associé à un plan | Ajout comme référent d'un plan |
| `user_removed_site` | Retiré d'un site | Retrait d'un site |
| `user_removed_plan` | Retiré d'un plan | Retrait d'un plan |
| `account_deactivated` | Compte désactivé | Désactivation par un admin |
| `account_activated` | Compte activé | Réactivation par un admin |
| `user_first_login` | Première connexion d'un utilisateur | 1re connexion (locale ou GeoNature) — in-app aux admin_og de son organisme, à défaut aux super admins (#706) |
| `organisme_changed` | Organisme modifié | Changement d'organisme par un admin |
| `site_orphaned` | Site sans utilisateurs | Plus aucun utilisateur sur le site |
| `organisme_no_admin` | Organisme sans admin | Plus d'administrateur pour l'organisme |
| `system_alert` | Alerte système | Notifications système (maintenance, etc.) |
| `info` | Information | Informations générales |

**Envoi des e-mails (#831)** : toute mise en file d'un e-mail passe par `mettre_en_file_apres_commit(tache, *args)` (`apps/notifications/tasks.py`, `transaction.on_commit`) — jamais `.delay()` directement dans une transaction : le worker ne verrait pas encore la notification. Tâches d'envoi : `OPTIONS_TACHE_EMAIL` (8 relances, `delai_relance_email()` : 1, 5, 15, 30 min puis 50 min, sous la visibilité Redis ; limite 120 s), `EMAIL_TIMEOUT` 15 s (`base.py`). Notification introuvable : relancée 3 fois. Tests : `tests/apps/notifications/test_envoi_apres_commit.py`.

**Signaux de notifications automatiques** (`apps/notifications/signals.py`):
- `notify_user_site_association`: Notifie lors de l'ajout à un site
- `notify_user_removed_from_site`: Notifie lors du retrait d'un site
- `notify_user_deactivation`: Notifie lors de la désactivation
- `notify_user_organisme_changed`: Notifie lors du changement d'organisme
- `notify_plan_referents_new_member`: Notifie les référents d'un plan lors de l'ajout d'un membre/référent

**Notifications liées aux validations plan-site** :
- Lors de l'approbation d'un lien plan-site (`approve_plan_site_link`), les référents du plan sont notifiés que le site a été lié
- Lors d'un lien direct plan-site (sans validation), les référents du plan sont également notifiés

**API REST Activity (Historique d'activité):**
- Unified activity timeline API at `/api/activity/`
- Entity types: `site`, `plan`, `user`, `organisme`, `validation`
- Action types: `create`, `update`, `delete`, `add_member`, `remove_member`, `add_referent`, `remove_referent`, `status_change`, `activate`, `deactivate`, `rgpd_request`, `rgpd_cancelled`, `rgpd_anonymized`, etc.
- Visibility levels: `public`, `admin`, `system`
- Filtering by user role:
  | Rôle | Accès |
  |------|-------|
  | super_admin | Tout (y compris RGPD et système) |
  | admin_og | Activité de son organisme |
  | référent | Activité de ses sites/plans |
  | utilisateur | Ses notifications + sites où il est membre |

- Endpoints:
  - `GET /api/activity/` - List activities (paginated, filtered by role)
  - `GET /api/activity/{id}/` - Single activity detail
  - `GET /api/activity/my_sites/` - Activities for user's sites
  - `GET /api/activity/my_plans/` - Activities for user's plans
  - `GET /api/activity/validations/` - Validation-related activities (admin_og+)
  - `GET /api/activity/rgpd/` - RGPD activities (super_admin only)
  - `GET /api/activity/system/` - System activities (super_admin only)
  - `GET /api/activity/stats/` - Activity statistics
  - `GET /api/activity/tabs_counts/` - Counts per tab/category

- Filters:
  - `entity_type` - Filter by entity type (site, plan, user, etc.)
  - `action` - Filter by action type
  - `site_id` - Filter by related site
  - `plan_id` - Filter by related plan
  - `since` - Filter by date (ISO format)
  - `search` - Text search in description/entity_name

- Backend components:
  - Model: `apps/core/models.py` → `ActivityLog`
  - Service: `apps/core/services.py` → `ActivityService`
  - Signals: `apps/core/activity_signals.py` (auto-logging on model changes)
  - API: `apps/core/views.py` → `ActivityViewSet`

- Tests: `tests/apps/core/test_activity.py`

### Frontend Features

**Page Profil (`/profile`):**
- Informations personnelles de l'utilisateur
- Onglet "Mes demandes" : suivi des demandes de validation en cours
- Accessible à tous les utilisateurs authentifiés

**Administration Validations (`/admin/validations`):**
- Tableau des demandes de validation à traiter
- Filtres par statut et type de demande
- Actions rapides : approuver/rejeter en un clic
- Dialog de détail avec informations complètes
- Accessible aux admin_og et super_admin

**Administration Orphelins (`/administration/orphelins`):**
- Page listant les **sites sans utilisateur** et les **plans sans site** (état persistant, consulté à la demande).
- **Remplace l'ancien audit hebdomadaire par email** : les tâches Celery beat `check_orphaned_sites` / `check_orphaned_plans` (et leurs résumés email `notify_orphaned_sites_summary` / `notify_orphaned_plans_summary`) ont été supprimées. L'état orphelin n'est pas un événement récurrent ; l'envoyer chaque semaine saturait la boîte mail des admins.
- La détection temps réel d'un site qui devient orphelin reste assurée par les signaux Django, mais **in-app uniquement** (`notify_site_orphaned`, `send_email=False`, priorité `medium`). Pas de notification temps réel pour les plans.
- **Scope par rôle** : super_admin / rédacteur général voient tous les sites + tous les plans orphelins ; admin_og voit uniquement les sites orphelins de son organisme (pas les plans, non rattachables à un organisme sans site).
- **Badge de navigation** dans la sidebar admin (compteur sites + plans), rafraîchi via `OrphansService.startAutoRefresh()` (toutes les 5 min) pour admin_og+.
- Backend : `GET /api/admin/orphans/` (liste) et `GET /api/admin/orphans/counts/` (compteur léger pour le badge), permission `IsAdminOrganisme`. Frontend : `OrphansService`, `AdminOrphansComponent`, clés i18n `admin.orphans.*`.

**Inscription Publique (`/auth/register`):**
- Formulaire d'inscription avec sélection d'organisme
- Page d'attente de validation (`/auth/registration-pending`)
- Workflow : inscription → validation admin → activation compte

**Cloche de Notifications:**
- Composant `NotificationBellComponent` dans le header
- Compteur de notifications non lues
- Dialog avec liste des notifications et marquage comme lu
- Lien "Voir tout" vers `/activite`

**Page Activité (`/activite`):**
- Timeline unifiée des activités, notifications et validations
- Onglets dynamiques selon le rôle de l'utilisateur:
  - **Tous les utilisateurs**: "Tout", "Mes sites", "Mes plans", "Mes droits", "Notifications"
  - **Admin organisme+**: + "Validations"
  - **Super admin**: + "RGPD", "Système"
- **Onglet "Mes droits"**: Historique des changements de droits de l'utilisateur (ajout/retrait membre, référent, activation compte, validation demandes)
- Filtres par type d'entité, action, recherche textuelle
- Groupement chronologique ("Aujourd'hui", "Hier", "Cette semaine", etc.)
- Icônes et couleurs par type d'action (création=vert, modification=bleu, suppression=rouge)
- Pagination avec scroll infini
- Liens vers les entités concernées

Fichiers frontend:
- Route: `frontend/src/app/features/activity/activity.routes.ts`
- Composant principal: `frontend/src/app/features/activity/activity.component.ts`
- Service: `frontend/src/app/core/services/activity.service.ts`
- Modèles: `frontend/src/app/core/models/activity.model.ts`
- Traductions: `frontend/src/assets/i18n/fr.json` (clés `activity.*`)

**Cycle de vie des Plans (`/plans/:slug`):**
- **Statuts** : `draft` (brouillon), `valide` (original validé), `modifie` (#275), `archive` (terminé). Trois **attributs orthogonaux** s'ajoutent au statut (un plan validé peut les cumuler) : `annees_extension` (#250), `en_revision` (#278), `is_mi_parcours` (#276 — unique par chaîne). Cf. note interne *Cycle de vie d'un plan de gestion*.
- **Règles de chaîne** :
  - **Un seul brouillon enfant par parent** (`has_draft_child`). Bloque `duplicate`, `create-evaluation`, `create-next-rang` si un brouillon enfant existe déjà.
  - **Parents éligibles à un nouveau brouillon** : `DRAFTABLE_PARENT_STATUSES = {valide, modifie, archive}` — un brouillon ne peut être créé que sur un plan qui a été validé à un moment donné (actif ou archivé).
  - **toDraft uniquement sur la feuille de chaîne** : `valide/modifie → draft` refusé si le plan a au moins un enfant. Pour modifier un plan déjà étendu par des versions, passer par « Créer une nouvelle version » (bouton dédié dans `plan-detail`, ouvre `DuplicatePlanDialogComponent`).
  - **Pas de validation en cascade** : valider un brouillon dont un plan plus ancien de la chaîne est encore en brouillon est **refusé** (400) — le valider d'abord, ou détacher le plan. La cascade validait le plan d'un autre, sans son circuit CSRPN. Se rattacher à un plan (`plan_parent_id`, création ou modification) exige le droit d'écrire dans ce plan (`user_can_write_plan`).
  - **Version scopée au rang** : la `version` repart à `1` à chaque changement de rang (un nouveau rang = un nouveau plan de gestion, pas une nouvelle version du même plan). `get_next_version()` calcule `max(versions du même rang)+1` ; `create-next-rang` utilise `'1'` pour le nouveau plan. Migration `0074_renumber_versions_per_rang` normalise les données existantes.
  - **Timeline cycle de vie groupée par rang** : `PlanVersionTimelineComponent` affiche les versions regroupées par rang (sections), avec en-tête « Rang N précédent / actuel / à venir ». Les rangs précédents/suivants sont visuellement distincts (opacity réduite, séparateur pointillé pour le rang suivant).
- **Droits** : Actions de cycle de vie accessibles uniquement aux **référents du plan**, **admin organisme** et **super admin**. Calculé via `canManageLifecycle` computed dans `plan-detail.component.ts` (vérifie `plan.referents`, `authService.isAdminOrganisme()`, `authService.isSuperAdmin()`).
- **PlanVersionTimelineComponent** : Timeline verticale des versions dans la colonne latérale (section "Cycle de vie")
  - Nœuds cliquables (cercles avec icône type document), connectés par une ligne verticale
  - Nœud courant mis en avant : fond coloré, bordure gauche terra-cotta, badge "actuel"
  - Masqué si `version_chain.length <= 1`
  - **Actions contextuelles** intégrées sous la timeline (si `canManage`) :
    - Brouillon → "Valider le plan"
    - Validé → "Remettre en brouillon" + "Lancer évaluation mi-parcours" (seulement plans, pas évaluations) + "Archiver (rend inactif)"
    - Archivé → "Réactiver (rend actif)"
  - Fichiers : `shared/components/plan-version-timeline/`
- **StatusChangeDialogComponent** : Modale de changement de statut (alternative aux actions timeline, utilisée depuis la liste)
  - Fichiers : `shared/components/modals/status-change-dialog/`
- **DuplicatePlanDialogComponent** : Modale de duplication de plan avec options sélectives
  - Fichiers : `shared/components/modals/duplicate-plan-dialog/`
- **ArchivePreviousPlanDialogComponent (#246)** : Modale d'archivage automatique du plan précédent à la validation d'un nouveau plan dans la même chaîne de versions. Helper `findPreviousValidatedPlan(currentId, version_chain)` exporté.
  - Fichiers : `shared/components/modals/archive-previous-plan-dialog/`
- **Verrouillage hors brouillon (#248)** : `canEditPlan()` côté `plan-detail.component.ts` et `enjeux-list.component.ts` inclut un check `isPlanDraft()`. Bannière `.lock-banner` (style global dans `assets/scss/_components.scss`) affichée en haut des pages quand le plan n'est pas en brouillon. Backend : permission DRF `CanModifyOnlyDraftPlan`.
- Traductions : `frontend/src/assets/i18n/fr.json` (clés `plans.lifecycle.*`, `plans.duplicate.*`, `plans.lifecycle.archivePrevious.*`, `plans.lifecycle.lockedBanner.*`)

**Création d'un plan de gestion (`/plans/nouveau`, `PlanCreateComponent`) — fil entre rangs :**
- À la sélection d'un/des site(s), un `effect()` appelle `adminService.getPlansForSites(siteIds)` (endpoint `for-sites`) et stocke **tous** les PG du site (tous statuts, brouillons compris) dans le signal `existingPlansBySite`.
- **Détail des PG existants** : bloc dépliable listant, par site et par rang, les plans du/des site(s) sélectionné(s) (statut affiché).
- **Alerte même rang (non bloquante)** : computed `sameRangConflicts()` → bandeau `info-block-warning` si un PG validé du rang saisi existe déjà sur le site. La création reste autorisée.
- **Rattachement au rang précédent (chaîne de versions)** : computed `suggestedParent()` (rang le plus élevé < rang saisi ; à rang égal, plan validé préféré à un brouillon ; puis version max, parmi les sites — brouillons inclus). Case `app-checkbox` « Rattacher ce plan à la suite de … » (signal `linkToParentEnabled`, cochée par défaut) ; si cochée, `plan_parent_id` est ajouté au payload `createPlan`. Le backend revalide le parent (cf. `_is_valid_rang_parent`, qui autorise un parent brouillon).
- Le champ `rang` est mirroré dans le signal `rangSignal` (via `valueChanges`) pour alimenter les computeds (`currentRang()` exposé au template).
- Modèles : `SitePlanSummary`, `SitePlansEntry`, `SitePlansResponse` (`core/models/admin.model.ts`). Service : `AdminService.getPlansForSites()`. Traductions : clés `modals.planForm.versionChain.*`.
- Tests : `plan-create.component.spec.ts` (describe « version chain — fil entre rangs ») + `tests/integration/test_api_plans.py` (`TestPlansForSitesEndpoint`, `TestPlansAutoLinkParent`).

**Formulaire d'action / opération (`/plans/:slug/enjeux/operations/...`) :**
- **Gestref V1 (23/11/2026) et versions de départ multiples** : le dossier `gestref_v1` porte la vraie V1 (211 types sur les niveaux 2 et 3, `CP` comprise ; le **niveau 4 n'est pas fait de types** — ses 464 libellés sont la colonne `mots_cles` de `referentiel.csv`, rangés dans `Nomenclature.definition` sous la forme « Comprend : a ; b » (`definition_du_type()`), cherchés par les sélecteurs de types (`searchInDefinition`) et montrés par `precisionsTrouvees()`). La version d'octobre 2026 était une **bêta**, renommée `GESTREF_BETA` sur les instances qui l'avaient appliquée (migrations `plans.0156`, hub `nomenclatures.0004`) ; **sa table Eden 62 → bêta était un essai : ne jamais s'en servir**. `version.json` : `tables` = **une table par version de départ** (`{"EDEN62": "correspondance.csv", "GESTREF_BETA": "correspondance_GESTREF_BETA.csv"}` ; `version_de_depart()` met en vigueur celle de la version en service, `sans_table` s'il n'y en a pas) et `versions_provisoires` = versions dont les conversions automatiques ne sont pas reprises (`_Origines` : un objet converti d'office par le passage vers la bêta, non retouché, repart de son type Eden 62 du journal et suit la table d'Eden ; un type choisi par un référent ou saisi dans la bêta suit la table de la bêta ; `repris_de_l_origine` dans la simulation). ⚠ **Un même code ne désigne pas toujours le même type** (de la bêta à la V1, `CS.1.2` passe de « qualité des eaux » à « dynamiques hydrologiques ») : `_correspondance()` consulte **la table avant** de tenir un code pour repris tel quel, et `_creer_lignes_version()` donne à la version **sa propre ligne** pour tout code que la table en vigueur cite (l'ancienne garde son libellé, désactivée) ; à l'import d'un classeur, code et libellé en désaccord → le libellé est suivi (`ResolveurTypesImport`). La table depuis Eden 62 vient du seul fichier officiel du 23/11/2026. Le moteur générique (`referentiels/moteur.py`) lit `tables` de la même façon ; hub et `equivalences.py` lisent toutes les tables (`correspondance*.csv`). Limite : les équivalences de l'exploration sont par code, sans version — tant qu'une instance publie en bêta, un filtre par type rapproche trop largement les séries renumérotées. Tests : `tests/integration/test_gestref_v1.py`.
- **Référentiel des types d'action versionné (#751)** : Eden 62 → GestRef V1 → versions suivantes. Une version = un dossier `backend/nomenclatures_data/referentiels_types_action/<version>/` (`version.json`, `referentiel.csv`, `correspondance.csv` sûre / probable / à arbitrer) ; **jamais lu au démarrage** — seul `manage.py passage_types_action <version> [--appliquer [--sans-email] | --annuler]` (simulation par défaut) change les données, instance par instance (la prod reste en Eden 62 tant qu'on ne l'y lance pas). **#791 : un seul dossier par référentiel, celui du dernier passage** (une nouvelle version remplace le précédent) ; une instance dont la version en service n'est pas `depuis` passe **sans table** (`definition.sans_table`, posé par `version_de_depart()` / `moteur._depart()` : tout code absent de la nouvelle version — ou cité par la table pour TaxRef/HabRef — est « à actualiser », sans proposition ; `sans_table` dans la simulation et l'état de la page admin) ; seul un passage vers la version déjà en service est refusé ; le hub garde l'historique déjà importé ; Eden 62 à retirer une fois la transition close. Règles dans `apps/plans/referentiel_actions.py` : sûre/probable → nouveau type, **informatif et modifiable** ; ⚠️ **#788 : la catégorie d'action réserve (`CATEGORIE_ACTION_RESERVE`, 9 domaines CT88 SP/CS/EI/IP/CI/MS/PR/PA/CC, ids 1400-1408) est hors du référentiel versionné** — aucun passage, actualisation ni annulation ne la crée, désactive ou modifie ; les catégories d'une version (CS, IP, GE… de GestRef) sont des lignes `GROUPE_TYPE_ACTION` sans nomenclature, lues par `libelles_groupes()` (titres de groupe du sélecteur, CSV, repli du Bilan) ; le formulaire **pré-remplit** la catégorie depuis le type quand l'équivalent est évident (`preremplirCategorieReserve()`), sans écraser un choix manuel ; réparation d'une instance passée avant #788 : **automatique, une seule fois**, migration `plans.0146_reparer_categories_reserve` (`apps/plans/categories_reserve.reparer(modeles=…)` ; la commande `reparer_categories_reserve` sert à simuler) — une mise à jour ne demande jamais de commande ni de SQL manuels ; à arbitrer → **cohabitation** (#776 : l'action garde son ancien type, « à actualiser », équivalents `options` proposés), lien au suivi conservé ; une action qui **devient CS** sans suivi en reçoit un au choix (`suivi` existant ou nouveau, 400 `suivi_requis`) ; « Accepter toutes les propositions » (`POST …/referentiel-actions/accepter-propositions/`, équivalent unique seulement) ; plans validés **et archivés** concernés ; anciens types **désactivés** ; journal `PassageReferentielObjet` (annulation, qui a actualisé) ; une notification `referentiel_actions` par référent et par passage (à défaut admin OG), puis `referentiel_actions_suivi` regroupée quand un autre référent actualise. Nomenclatures créées à partir de l'id **500 000** (`REFERENTIEL_ID_BASE`, ignoré par `--prune`) ; `import_nomenclatures --force` appelle `reappliquer_version_courante()`. API : `GET /api/plans/referentiel-actions/a-actualiser/`, `POST /api/plans/operations/{id}/actualiser-type/` (**permis hors brouillon**, type seul, 409 `type_deja_modifie` si `type_attendu` périmé) ; le PATCH du formulaire accepte `id_type_action_attendu` (400 si périmé) ; la fiche expose `type_action_a_actualiser`. Front : page `/actions-a-actualiser`, `ActualiserTypeDialogComponent`, **bandeau non refermable sur toutes les pages** (`HeaderComponent`, `GET …/a-actualiser/compte/`, signal `ReferentielActionsService.compte` rafraîchi à la connexion et après chaque choix), bandeau sur la page du plan, encadré dans le formulaire et la fiche ; recherche plein texte du sélecteur (`buildNomenclatureGroups` : sans accents, multi-mots, code sans points) ; codes GestRef groupés par catégorie (`get_action_group`). Tests : `tests/integration/test_referentiel_types_action.py`. Doc : administration/referentiels.md, notice référent § 4.8.3.
- **Référentiel de types d'action de la structure (#770)** : colonne « type d'action (référentiel de la structure) » du classeur d'import des actions, utilisée **seulement si la colonne Gestref est vide** ; étape « Correspondance avec Gestref » dans *Paramètres › Import* (`plan-settings`, `appariementsChoisis`, champ multipart `appariements` = JSON `{valeur: id}` de `import-actions/validate/` et `import-actions/`) ; correspondances gardées **par organisme** (gestionnaire du site principal du plan) dans `AppariementTypeAction` (migration 0150) et proposées aux imports suivants. Règles : `apps/plans/appariements_types_action.py` (`Appariements`). Tests : `tests/integration/test_import_actions_appariement.py`, `plan-settings.component.spec.ts`.
- **Types d'action complémentaires (#792)** : `Operation.types_action_complementaires` (M2M par `CorOperationTypeAction`, `general.cor_operation_type_action`, ordonnée ; `op.complementaires()`). Décisions (Sophie 13/11) : le **type principal** (`id_type_action`) reste celui du Bilan, des totaux, du code d'affichage et des exports par catégorie ; les complémentaires s'affichent sur la fiche (formulaire, consultation, fiches Excel / Word via `types_complementaires_txt()`), dans le classeur des actions (colonne « types d'action complémentaires », `;`) et l'index de recherche (`codes_referentiel`) ; **libellé obligatoire** dès qu'il y en a un (`OperationCreateSerializer.validate`, `libelleManquant()` côté front) ; **un seul type CS suffit** à faire porter un suivi (`Operation.type_de_suivi()`, `_type_de_suivi()` du serializer, `typeDeSuivi()` du formulaire — le suivi prend ce type CS ; `devient_cs()` / `actualiser_type()` gardent le suivi d'un complémentaire CS) ; seulement dans la fiche action (un suivi garde un seul type). API : lecture `types_action_complementaires` (`id_nomenclature`, `code`, `label`, `actif`), écriture `types_action_complementaires_ids` (remplace la liste ; absent = inchangé). Passage de référentiel : chaque complémentaire converti séparément (`_convertir_complementaires()` : sûre / probable → équivalent, ancien noté dans `type_avant_passage` / `passage` pour `annuler()` ; à arbitrer → gardé, signalé « ancienne version » dans le formulaire, hors « Actions à actualiser »). Copiés avec l'action (`CorOperationTypeAction.copier()`). Jeu d'essai : actions IP des plans « Ventilation … » (+ PA1). Tests : `tests/integration/test_types_action_complementaires.py`.
- **PressRef, TaxRef, HabRef (#779)** : même moteur, générique — `apps/plans/referentiels/` (`moteur.py` : charger / simuler / appliquer / annuler / actualiser / accepter_propositions, `REFERENTIELS` ; `cibles.py` : pression `id_type_pression`, taxons `CorEnjeuTaxon` / `CorResponsabiliteTaxon`, habitats `CorEnjeuHabitat` / `CorResponsabiliteHabitat` / `SuiviInventaire.habitats`). Versions dans `nomenclatures_data/referentiels_versions/<ref>/<version>/` (README), commande `passage_referentiel <ref> <version>`. Journal commun `PassageReferentielObjet` (`cible`, `objet_id`, `nouveau_code`) ; versions distinguées par `VersionReferentielActions.referentiel` (toute requête des types d'action filtre `referentiel='TYPE_ACTION'`). API : `GET /api/plans/referentiels/a-actualiser/`, `POST …/referentiels/objets/{id}/actualiser/` (409 `code_deja_modifie`), `POST …/referentiels/accepter-propositions/` ; le comptage du bandeau renvoie `referentiels` (tous). Front : onglet par référentiel (`ReferentielElementsComponent`), `ChoisirCodeDialogComponent` (recherche nomenclature / taxon / habitat). Tests : `tests/integration/test_referentiels_generiques.py`.
- **Page super-admin « Référentiels » (#777)** : `/administration/referentiels` (`AdminReferentielsComponent`), distincte de *Mise à jour* : version en service, versions livrées (dossiers), simulation → application (confirmation, option sans e-mail) → progression (à choisir / automatiques / actualisés) → annulation. API `IsSuperAdmin` : `GET /api/plans/referentiels/admin/`, `POST /api/plans/referentiels/admin/<ref>/<simuler|appliquer|annuler>/` (`views_referentiels_admin.py`, qui délègue aux types d'action ou au moteur). Tests : `tests/integration/test_referentiels_admin.py`.
- **Page « Référentiels de données » (#778)** : `/referentiels` (bouton de l'accueil, `ReferentielsDonneesComponent`) — version en service et téléchargement CSV (`;`, UTF-8 BOM, en flux) de Gestref, PressRef, TaxRef, HabRef. API (connecté) : `GET /api/plans/referentiels/donnees/`, `GET /api/plans/referentiels/donnees/<code>/csv/` (`views_referentiels_donnees.py`). Tests : `tests/integration/test_referentiels_donnees.py`.
- **Hub : versions des référentiels et correspondances (#780)** : chaque document d'index porte `codes_referentiel` (`TYPE_ACTION:CS.1.1`, `PRESSREF:1.1`, `TAXREF:4001`, `HABREF:123` ; `INDEX_VERSION = 4`), publié vers le hub (champ facultatif du contrat, format inchangé). Le hub garde **toutes** les versions et correspondances (`ref_nomenclatures.t_referentiel_versions` / `_lignes` / `_correspondances`, `import_referentiels` au démarrage, depuis les mêmes fichiers). `equivalences.py` existe **en deux exemplaires** (CICADA lit les fichiers, le hub sa base) — même calcul : `categories_action=CS` retrouve une action `EI3` si EI3 → CS.1, `types_action=CS.1` aussi. Tests : `tests/apps/search/test_equivalences_referentiel.py`, `hub/tests/test_referentiels.py`.
- **Paramétrage de ventilation repris d'une action à l'autre (#641)** : à la **création** d'une action, le formulaire pré-remplit le mode de ventilation et les deux cases du tableau budgétaire (#600) avec ceux de la **dernière action saisie du plan**, via `GET /api/plans/operations/ventilation-defaults/{plan_id}/` (`EnjeuService.getVentilationDefaults()` → `applyVentilationDefaults()`, qui passe par `onModeToggle` pour réaligner la déclinaison par poste et le tableau RH). Sans action existante, on retombe sur les valeurs par défaut du modèle. En édition ou en lecture seule, aucun appel n'est fait.
- **Suivi partagé avec le module Inventaires (#715)** : un même `SuiviInventaire` se saisit dans la fiche d'une action CS **et** dans `/inventaires`. La fiche action fait référence : le module Inventaires reprend ses termes et ses obligations (intitulé, type d'action, objectif et cible principaux, « protocole standardisé ? » et le protocole choisi ; tout le reste facultatif). Règles serveur (`OperationCreateSerializer`) : le suivi créé ou modifié par une action prend son type d'action ; une action qui n'est plus CS (GestRef) se **détache** de son suivi ; « Suivi existant ? » Oui → Non **crée un nouveau suivi** au lieu d'écraser celui partagé. Côté client : la fiche action saisit **tous** les protocoles du suivi (#732 — un bloc `ProtocoleActionComponent` par protocole, `FormArray protocoles`, ajout/retrait ; un suivi existant les affiche en lecture seule) et renvoie la liste complète, chaque protocole fusionné avec l'existant de même `id_protocole` pour garder les champs propres au module Inventaires (`protocolesDepuisAction()`, `shared/utils/suivi-protocoles.utils.ts`), les deux écrans lisent/écrivent les habitats via `shared/utils/suivi-habitats.utils.ts` (`habitats` structuré + `habitat_ref`), et chaque champ est envoyé même vide pour pouvoir l'effacer. Les protocoles d'un suivi sont triés par ordre de saisie (`Protocole.Meta.ordering`). Tests : `tests/integration/test_suivi_inventaire_action_croise.py`, `e2e/tests/features/suivi-inventaire-croise.spec.ts`.
- **Bouton « Enregistrer » sans validation (#251)** dans le formulaire d'opération (`features/plans/enjeux/operation-form/operation-form.component.*`) :
  - Sauvegarde sans déclencher les validators required, **maintient l'utilisateur sur le formulaire**.
  - En création, redirige silencieusement (`router.navigate(..., { replaceUrl: true })`) vers `/operations/{id}/modifier` pour que les enregistrements suivants soient des `PATCH`.
  - En édition, reste sur la page (URL inchangée) avec snackbar « Modifications enregistrées ».
  - Méthodes : `saveDraft()` + extraction de `buildPayload()` et `submitToApi(payload, { stayOnForm })`. Le bouton « Valider » conserve son comportement strict (validation + navigation).
  - Bouton CSS : `.btn-action-save` (outline blanc, distinct du « Valider » plein).

## Internationalisation (i18n)

**IMPORTANT : Toutes les chaînes de texte visibles par l'utilisateur doivent être traduites.**

### Frontend (Angular avec ngx-translate)

**Configuration :**
- Fichier de traductions : `frontend/src/assets/i18n/fr.json`
- Service : `frontend/src/app/core/services/translation.service.ts`
- Langue par défaut : Français (`fr`)

**Usage dans les templates HTML :**
```html
<!-- Texte simple -->
<h1>{{ 'admin.users.title' | translate }}</h1>

<!-- Avec paramètres -->
<p>{{ 'common.itemsCount' | translate:{ count: items.length } }}</p>

<!-- Dans les attributs -->
<input [placeholder]="'common.actions.search' | translate">
<button [title]="'common.actions.delete' | translate">
```

**Usage dans le TypeScript :**
```typescript
import { TranslateService } from '@ngx-translate/core';

// Dans le composant
private readonly translate = inject(TranslateService);

// Utilisation
this.snackBar.open(
  this.translate.instant('admin.users.messages.success'),
  this.translate.instant('common.actions.close'),
  { duration: 3000 }
);
```

**Structure des clés de traduction :**
```
common.actions.*      - Actions (save, cancel, delete, close, search...)
common.status.*       - Statuts (active, inactive, pending...)
common.validation.*   - Messages de validation
auth.*                - Authentification (login, register)
header.*              - Navigation et header
admin.users.*         - Gestion des utilisateurs
admin.plans.*         - Gestion des plans
admin.sites.*         - Gestion des sites
admin.organismes.*    - Gestion des organismes
admin.validations.*   - Gestion des validations
modals.*              - Dialogues modaux
plans.*               - Module plans
profile.*             - Page profil
home.*                - Page d'accueil
scores.*              - Labels des scores
actionStatus.*        - Statuts des actions
```

**Ajouter TranslateModule aux composants standalone :**
```typescript
import { TranslateModule } from '@ngx-translate/core';

@Component({
  // ...
  imports: [CommonModule, TranslateModule, /* autres imports */],
})
```

### Backend (Django avec gettext)

**Configuration :**
- Répertoire locale : aucun aujourd'hui (français seul, chaînes dans le code) ; `backend/locale/fr/LC_MESSAGES/` serait à créer pour une autre langue
- Import : `from django.utils.translation import gettext_lazy as _`

**Fichiers de traduction Django :**

| Fichier | Type | Description |
|---------|------|-------------|
| `.po` (Portable Object) | Texte | Fichier éditable contenant les chaînes source et leurs traductions |
| `.mo` (Machine Object) | Binaire | Fichier compilé utilisé par Django à l'exécution |

**Workflow de traduction :**
1. `makemessages` → Scanne le code Python/templates et génère/met à jour les `.po`
2. Édition manuelle → Traduire les chaînes dans le fichier `.po`
3. `compilemessages` → Compile les `.po` en `.mo` pour la production

**Note importante :** Avec `gettext_lazy`, les chaînes françaises sont directement dans le code Python. Les fichiers `.po`/`.mo` ne sont nécessaires que si vous ajoutez une **autre langue** (ex: anglais). Pour le français uniquement, l'infrastructure actuelle suffit.

**Usage dans les models :**
```python
from django.utils.translation import gettext_lazy as _

class MonModel(models.Model):
    nom = models.CharField(_("Nom"), max_length=100)
    description = models.TextField(_("Description"), help_text=_("Description détaillée"))

    class Meta:
        verbose_name = _("Mon modèle")
        verbose_name_plural = _("Mes modèles")
```

**Usage dans les serializers/views :**
```python
from django.utils.translation import gettext_lazy as _

raise serializers.ValidationError(_("Les mots de passe ne correspondent pas."))
```

**Usage dans les templates email :**
```html
{% load i18n %}

<h1>{% trans "Bienvenue" %}</h1>
<p>{% blocktrans %}Bonjour {{ nom }},{% endblocktrans %}</p>
```

**Commandes de traduction (uniquement si ajout d'une nouvelle langue) :**
```bash
# Installer gettext dans le container (requis une seule fois)
docker compose exec web apk add gettext

# Extraire les chaînes traduisibles vers backend/locale/fr/LC_MESSAGES/django.po
docker compose exec web python manage.py makemessages -l fr

# Pour ajouter l'anglais
docker compose exec web python manage.py makemessages -l en

# Compiler les .po en .mo (après traduction manuelle du .po)
docker compose exec web python manage.py compilemessages
```

**Contenu d'un fichier .po :**
```po
#: apps/users/models.py:42
msgid "Adresse email"
msgstr "Adresse email"  # FR: identique car source en français

#: apps/users/models.py:42 (dans en/django.po)
msgid "Adresse email"
msgstr "Email address"  # EN: traduction anglaise
```

### Bonnes pratiques

1. **Ne jamais coder en dur** les textes visibles par l'utilisateur
2. **Utiliser des clés descriptives** : `admin.users.messages.deleteSuccess` plutôt que `msg1`
3. **Grouper les clés** par fonctionnalité/module
4. **Ajouter les traductions** dans `fr.json` AVANT de les utiliser
5. **Vérifier** que TranslateModule est importé dans les composants standalone

Pour les règles métier détaillées, voir [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md).