# Design System CICADA

Ce document decrit les regles du design system de l'application CICADA, basees sur le Kit UI Biodiv (11/2025).

**Source de reference** : `KitUI/` (maquettes PNG) et Figma (voir `FIGMA_LINKS.md` - non versionné ; à demander à l'équipe design)

Sommaire : palette et accessibilité, tags, graphiques, fichiers SCSS et thème
Material, typographie, icônes, responsive, boutons, formulaires, tableaux,
accordéons, autres composants, iconographie, classes globales,
[catalogue des composants](#catalogue-des-composants).

## Palette de couleurs

### Couleur principale

| Nom | Hex | Variable SCSS | Usage |
|-----|-----|---------------|-------|
| Bleu-vert | `#025359` | `$primary-color` | Boutons, actions, navigation, titres |

### Couleurs secondaires

| Nom | Hex | Variable SCSS | Usage |
|-----|-----|---------------|-------|
| Jaune | `#FEC180` | `$secondary-yellow` | Accent decoratif |
| Orange saumon | `#F5B399` | `$secondary-orange-salmon` | Accent decoratif |
| Terra Cotta | `#B74D5D` | `$secondary-terra-cotta` | Accent decoratif |
| Vert pale | `#C0E3CF` | `$secondary-pale-green` | Accent decoratif |

### Couleurs de statut et scores

| Nom | Hex | Variable SCSS | Usage |
|-----|-----|---------------|-------|
| Rouge clair | `#FF7579` | `$score-very-bad` | Tres mauvais score |
| Orange | `#FA9965` | `$warning-color` | Mauvais score, Avertissement |
| Jaune moutarde | `#F7D35C` | `$score-neutral` | Score neutre |
| Vert clair | `#82DB8A` | `$score-good` | Bon score |
| Bleu ciel | `#81C9D8` | `$score-very-good` | Tres bon score |
| Vert | `#04854B` | `$success-color` | Succes |
| Rouge | `#E12329` | `$error-color` | Erreur |

### Couleurs neutres

| Nom | Hex | Variable SCSS | Usage |
|-----|-----|---------------|-------|
| Noir | `#343433` | `$black` | Textes principaux |
| Gris fonce | `#746F6E` | `$gray-dark` | Textes secondaires, mentions |
| Gris | `#C6C6C6` | `$gray` | Etats inactifs |
| Gris clair | `#E4E4E4` | `$gray-light` | Filets separateurs |
| Gris clair (alias) | `#E4E4E4` | `$gray-lighter` | Fond de tableau, survol ; même valeur que `$gray-light` |
| Gris tres clair | `#F6F6F6` | `$gray-lightest` | Fond de panneau, carte en lecture seule |
| Beige | `#F8F5F1` | `$beige` | Background page |
| Blanc | `#FFFFFF` | `$white` | Background cartes |

### Autres jetons de couleur (`_variables.scss`)

| Variable | Valeur | Usage |
|----------|--------|-------|
| `$primary-hover` / `$primary-active` | primaire éclaircie de 8 % / 15 % | Survol / clic |
| `$primary-bg-soft` … `$primary-bg-medium` | primaire à 5, 8, 10, 12, 20 % | Fonds discrets, bague de focus, filets légers |
| `$secondary-yellow-light` | `#FEDAB3` | Sous-totaux des tableaux (#643) |
| `$tag-*` | voir [Tags](#tagschips-de-statut) | Fonds des tags uniquement |
| `$gauge-*`, `$action-*` | alias de couleurs existantes | Jauges et indicateurs d'action |

**Ne pas utiliser** : le bleu Material (`#3f51b5`) ou tout autre bleu pour les
actions (→ `$primary-color`) ; le noir pur `#000000` pour le texte (→ `$black`).

### Espacements, rayons, ombres

| Jeton | Valeurs |
|-------|---------|
| `$spacing-xxs` → `$spacing-xxl` | 4, 7, 11, 14, 22, 29, 43 px |
| `$page-gutter` / `$content-gutter` | 65 / 72 px (marges du hero et du contenu) |
| `$border-radius-sm` / `-md` / `-lg` / `-xl` | 4 / 7 / 14 / 18 px (inputs, cartes, tags, tuiles) |
| `$border-radius-pill` / `-round` | 22 px / 50 % |
| `$shadow-light` / `-medium` / `-heavy`, `$shadow-xs`, `$shadow-dropdown` | ombres |
| `$transition-fast` / `-base` / `-slow` | 150 / 250 / 350 ms |

Les tailles du kit sont réduites à 90 % pour la densité (d'où ces valeurs
non rondes) : toujours passer par le jeton, jamais par la valeur.

---

## Regles d'accessibilite WCAG AA

**IMPORTANT** : Pour assurer la lisibilite et l'accessibilite, utiliser uniquement les combinaisons de couleurs testees et approuvees.

### Legende des symboles

- **AA** : Combinaison approuvee WCAG AA
- **decoratif/fond** : Utiliser uniquement pour des elements decoratifs, pas pour du texte

### Texte sur fond colore

Le tableau suivant indique quelle couleur de texte utiliser sur chaque fond colore :

| Couleur de fond | Texte Blanc | Texte Noir | Texte Primaire | Usage |
|-----------------|:-----------:|:----------:|:--------------:|-------|
| Bleu-vert `#025359` | **AA** | - | - | Boutons, chips critiques |
| Terra Cotta `#B74D5D` | **AA** | - | - | Chips, badges |
| Vert succes `#04854B` | **AA** | - | - | Badges succes |
| Rouge erreur `#E12329` | **AA** | - | - | Badges erreur |
| Jaune `#FEC180` | - | **AA** | **AA** | Decoratif |
| Orange saumon `#F5B399` | - | **AA** | **AA** | Decoratif |
| Orange warning `#FA9965` | - | **AA** | - | Badges warning |
| Vert pale `#C0E3CF` | - | **AA** | **AA** | Decoratif |
| Rouge clair `#FF7579` | - | **AA** | - | Scores |
| Jaune moutarde `#F7D35C` | - | **AA** | - | Scores |
| Vert clair `#82DB8A` | - | **AA** | - | Scores |
| Bleu ciel `#81C9D8` | - | **AA** | - | Scores |

### Texte colore sur fond blanc

| Couleur du texte | Sur fond blanc | Usage |
|------------------|:--------------:|-------|
| Bleu-vert `#025359` | **AA** | Titres, liens, actions |
| Noir `#343433` | **AA** | Texte principal |
| Gris fonce `#746F6E` | **AA** | Texte secondaire |
| Terra Cotta `#B74D5D` | **AA** | Liens, accents |
| Vert succes `#04854B` | **AA** | Messages succes |
| Rouge erreur `#E12329` | **AA** | Messages erreur |

### Couleurs a ne PAS utiliser pour du texte

Les couleurs suivantes ne doivent etre utilisees que pour des elements decoratifs (fonds, bordures, icones decoratives) :

- Jaune `#FEC180`
- Orange saumon `#F5B399`
- Vert pale `#C0E3CF`
- Rouge clair `#FF7579`
- Orange `#FA9965`
- Jaune moutarde `#F7D35C`
- Vert clair `#82DB8A`
- Bleu ciel `#81C9D8`

**Exception pour les textes larges** :
- Textes non gras > 18pt (24px)
- Textes gras > 14pt (18.5px)

Les classes `.text-warning`, `.text-info`, `.text-secondary-yellow` et
`.text-secondary-orange` (`_typography.scss`) existent mais posent ces couleurs
en texte : pas sur fond blanc, sauf texte large.

Sur fond tag pastel (`$tag-*`), le texte est noir `#343433` uniquement.

---

## Chips et badges de statut

Un statut s'affiche avec `<app-tag>`, un statut de plan avec `<app-status-chip>`
(voir [Tags](#tagschips-de-statut) et le [catalogue](#catalogue-des-composants)).
L'apparence de chaque statut (variante + icône) vient de
`shared/utils/tag-icons.ts` — ne jamais redéfinir ce mapping dans un composant :

| Domaine | Constante / helper |
|---------|--------------------|
| Statut de plan | `PLAN_STATUS_TAG`, `getPlanStatusTag()` |
| Demande de validation | `VALIDATION_STATUS_TAG`, `getValidationStatusTag()` |
| Rôle / statut d'un compte | `USER_ROLE_TAG`, `getUserRoleTag()`, `USER_STATUS_TAG` |
| Niveau d'un log | `LOG_LEVEL_TAG`, `getLogLevelTag()` |
| Statut de planification annuelle (#794) | `PLANIFICATION_STATUT_TAG` |
| Priorité d'action | `getPrioriteLevel()` (rendu par `<app-priority-badge>`) |
| Repli | `NEUTRAL_TAG` |

Les classes `.status-success`, `.status-valide`, `.status-error`,
`.status-warning`, `.status-info`, `.status-neutre` et `.score-*` posées sur un
`mat-chip` (`_material-overrides.scss`) ne sont qu'un filet de sécurité pour le
code non migré : fond pastel des tags (ou couleur de score), texte noir. Ne pas
en écrire de nouvelles. Il n'existe pas de `.status-critical` ni de `.priority-*`.

---

## Graphiques (page Bilan de la gestion)

Releve exhaustif des maquettes Figma « CICADA modifie RNF-CEN v4 » :
`4488-35860` (bilan des indicateurs), `4488-36358` (bilan des actions).
Toute couleur d'un graphique doit venir de ce tableau — aucune valeur libre.

### Ce que chaque couleur veut dire

| Couleur | Hex | Ce qu'elle designe dans un graphique |
|---------|-----|--------------------------------------|
| Bleu-vert (principale) | `#025359` | Action **planifiee** ; trace et graduations du radar |
| Terra Cotta | `#B74D5D` | Action **non planifiee** ; RH **reelle** |
| Jaune | `#FEC180` | RH **previsionnelle** ; avancement des actions et des indicateurs (donuts) |
| Palette de scores | `#FF7579` `#FA9965` `#F7D35C` `#82DB8A` `#81C9D8` | Niveau d'evaluation d'un indicateur (1..5) |
| Vert pale | `#C0E3CF` | Fond des tuiles de chiffres cles (budget, RH) |
| Gris tres clair | `#E4E4E4` | Grille des axes (ligne de base en 2 px) |
| Noir | `#343433` | Libelles de legende et d'axes |
| Blanc | `#FFFFFF` | Fond de carte **et separateur entre segments** |

La couleur porte le **sujet** (qui ? planifie ou non, previsionnel ou reel),
jamais l'issue. C'est le motif qui porte l'issue.

### Motifs : plein / hachure / croix

Un graphique n'utilise que **deux couleurs au plus**, declinees en trois
motifs. Une serie = une couleur + un motif ; les six combinaisons se lisent
sans avoir a distinguer six teintes, y compris en impression noir et blanc.

| Motif | Sens | Rendu |
|-------|------|-------|
| Plein | Realise | aplat de la couleur |
| Hachures diagonales | Partiellement realise | fond couleur a **8 %** + traits a 45°, ~0,9 px, espaces de ~5,3 px |
| Croix | Non realise | fond couleur a **8 %** + croix de 4,5 px au pas de 9 px, 1 px |

Les traits d'un motif sont **toujours de la couleur de la serie**. La maquette
dessine les croix des donuts en noir `#343433` et celles des barres en couleur
de serie : c'est une incoherence du fichier, tranchee ici en faveur de la
couleur de serie — une seule regle pour les deux motifs, et la croix reste
rattachee visuellement a sa serie.

Les croix ne doivent pas se toucher (#640) : des diagonales pleine largeur
produisent un treillis continu, pas une grille de croix.

**Regle centrale — le fond d'un motif est la couleur de serie a 8 %
d'opacite, pas du blanc.** Un aplat blanc surcharge de traits colores donne
la teinte inverse de la maquette : c'est le defaut releve en recette.
Sur fond blanc, `rgba(2,83,89,.08)` s'aplatit en `#EBF1F2` — c'est la valeur
que porte la pastille de legende « Planifiee non realisee » dans Figma.

Les segments d'un empilement ou d'un donut sont **separes par un filet blanc**
(3 px sur un donut, 1 px sur une barre). Sans lui, deux segments de meme
couleur mais de motifs differents se confondent.

### Correspondance par graphique

| Graphique | Serie | Couleur | Motif |
|-----------|-------|---------|-------|
| Taux de realisation des indicateurs (donut) | 5 niveaux d'evaluation | palette de scores | plein |
| Evaluation des indicateurs (donut) | Fait / Pas fait | `#FEC180` | plein / croix |
| Taux de realisation des actions (donut) | Realisee / Partielle / Non realisee | `#FEC180` | plein / hachures / croix |
| Evolution jours RH par annee (barres groupees) | Previsionnel / Reel | `#FEC180` / `#B74D5D` | plein |
| Niveau de realisation des actions (barres empilees) | Planifiee realisee / partielle / non realisee | `#025359` | plein / hachures / croix |
| — suite | Non planifiee realisee / partielle | `#B74D5D` | plein / hachures |

Il n'existe pas de sixieme serie : une action ni prevue ni realisee n'a rien a
montrer. Le croise vient de `RealisationOperationAnneeViewSet._statut_key`,
aligne sur les icones du tableau de suivi (#379).

Les libelles d'axes restent a 13 px quelle que soit la largeur de la carte :
les composants bornent la largeur de leur `viewBox` (`maxWidth`) au lieu de
laisser le navigateur mettre le dessin — typographie comprise — a l'echelle.

### Radar des moyennes par enjeu/FCR

| Element | Specification |
|---------|---------------|
| Disque de fond | degrade radial, opacite **0.5** ; arrets `0 #FF7579`, `0.35 #FA9965`, `0.6 #F7D35C`, `0.85 #82DB8A`, `1 #81C9D8` |
| Anneaux de graduation | blanc, opacite **0.4** |
| Axes | blanc **opaque** |
| Polygone des valeurs | contour `#025359` 1.5 px, **sans remplissage** |
| Points | rayon 6, remplissage = couleur du score, contour `#025359` 1.5 px |
| Graduations 1..5 | `#025359`, 13 px regular |
| Libelles d'axes | `#343433`, 13 px regular |

Le degrade porte deja la lecture « rouge au centre, bleu au bord » : remplir le
polygone par-dessus le voile et fausse la couleur lue sous chaque point.

### Courbes lissees

Les series d'evolution et le polygone du radar sont traces en **Beziers
cubiques** (`smoothPath`, tension 0.5), pas en segments droits : c'est le rendu
de la maquette, et la difference saute aux yeux sur un radar a cinq axes.
La courbe passe exactement par chaque point mesure — elle adoucit le chemin,
jamais la donnee. Un trou dans la serie coupe le trace : deux mesures separees
par une annee vide ne sont pas reliees par une courbe inventee.

### Graphe courbes : moyenne, etendue, dispersion

| Element | Specification |
|---------|---------------|
| Moyenne | trait plein 2 px + points pleins de rayon 4 |
| Enveloppe min–max | **deux courbes ouvertes** en pointille `3 6`, 1,5 px, bouts arrondis, **sans remplissage** |
| Bande d'ecart-type | surface fermee, couleur de serie a **20 %** |

L'enveloppe reste ouverte : un contour ferme ajouterait un trait vertical a
chaque extremite, la ou le minimum rejoindrait le maximum — une variation que
la donnee ne decrit pas. Et seule la dispersion est peinte : remplir aussi
l'etendue effacerait la distinction entre les deux.

### Legende

Pastille **16 x 16 px**, rayon 4 px, ecart de 8 px avec le libelle.
Libelle en Nunito Regular 13 px `#343433`, valeur en Nunito Bold 13 px `#343433`.
Une pastille de serie a motif reprend **exactement** le remplissage du segment
(fond a 8 % + motif), sans bordure ajoutee.

Chaque serie est annoncee par **son** symbole (`LegendItem.shape`) :

| Serie | Symbole |
|-------|---------|
| Barre, part de donut | pastille 16 x 16 |
| Courbe | trait plein 2 px (28 px de large) + point de rayon 5 |
| Enveloppe min–max | trait pointille `3 6`, 1,5 px |
| Bande (ecart-type) | pastille a l'opacite de la bande (`opacity`) |

Une courbe annoncee par un carre plein ne se reconnait pas dans le graphe.

---

## Fichiers SCSS du design system

Les styles du design system sont definis dans les fichiers suivants (chemins sous `frontend/`) :

| Fichier | Description |
|---------|-------------|
| `src/assets/scss/_variables.scss` | Tokens (couleurs, spacing, typography, breakpoints) + mixins `plan-page-hero*` |
| `src/assets/scss/_typography.scss` | Styles typographiques + responsive typography |
| `src/assets/scss/_responsive.scss` | **Mixins responsive** (breakpoints, containers, grids) |
| `src/assets/scss/_material-overrides.scss` | Personnalisation Angular Material |
| `src/assets/scss/_components.scss` | Composants custom (tuiles, info-blocks, breadcrumb, icônes, etc.) |
| `src/assets/scss/_tables.scss` | Tableaux d'administration responsive |
| `src/assets/scss/_sites-common.scss` | Styles partagés des pages sites |
| `src/app/shared/components/filters/` | Filtres (`_filters.scss` supprimé, #592) |
| `src/styles.scss` | Thème Material, styles globaux et utilitaires |

### Import dans les composants

`angular.json` ajoute `src/assets/scss` aux chemins d'import : `@import 'variables';`
suffit dans tout SCSS de composant.

```scss
// Dans un fichier .scss de composant
@import 'variables';

.mon-composant {
  color: $primary-color;
  background: $beige;
  padding: $spacing-md;
}
```

### Thème Angular Material

Le thème est défini dans `src/styles.scss` :

- palette de base `mat.$cyan-palette`, la plus proche de `#025359` — **jamais**
  `mat.$blue-palette` ni une autre palette bleue ;
- jetons `--mat-sys-*` redéfinis dans `:root` pour imposer `#025359` ;
- jetons propres aux composants (boutons, cases, radios, datepicker…) dans
  `styles.scss` et `_material-overrides.scss`.

Les couleurs sont gérées globalement : pas d'override `!important` dans un
composant. Si un composant doit vraiment changer une couleur Material, passer
par ses jetons CSS :

```scss
.my-component {
  --mat-button-filled-container-color: #{$primary-color};
  --mat-checkbox-selected-icon-color: #{$primary-color};
}
```

Un bouton ou une case qui s'affiche en bleu : vérifier la palette du thème,
puis les jetons de `:root` (`styles.scss`), puis `_material-overrides.scss`.

### Modales (MatDialog)

Largeur standard : `width: '1300px', maxWidth: '95vw', maxHeight: '90vh'`.
Éviter `width: '600px'`, trop étroit pour les mises en page de l'application.

---

## Typographie

**Police principale** : Nunito (Google Font)

Chargée par `<link>` dans `index.html`. Tailles et graisses : jetons
`$font-size-*`, `$line-height-*`, `$font-weight-*` de `_variables.scss`,
appliqués par `_typography.scss` (base `html` à 14px).

| Style | Classe | Jeton | Taille / interligne | Graisse | Usage |
|-------|--------|-------|---------------------|---------|-------|
| H1 | `h1`, `.h1` | `$font-size-h1` | 43 / 65px | Bold (700) | Titres de page |
| H2 | `h2`, `.h2` | `$font-size-h2` | 29 / 43px | Bold (700) | Titres de section |
| H3 | `h3`, `.h3` | `$font-size-h3` | 22 / 32px | Bold (700) | Sous-titres |
| H4 | `h4`, `.h4` | `$font-size-h4` | 18 / 27px | Bold (700) | Intertitres |
| Subtitle | `.subtitle` | `$font-size-subtitle` | 14px, majuscules, espacement 0.2em | Bold (700) | Surtitres |
| Body | `.text-regular`, `.text-bold` | `$font-size-base` | 14 / 23px | Regular / Bold | Texte courant |
| Small | `.text-small`, `.text-mention` (gris foncé) | `$font-size-small` | 13 / 20px | Regular (400) | Mentions, labels |

Liens : `.link-default`, `.link-survol`, `.link-inactif`. Listes à puces :
voir [Liste à puces](#liste-a-puces-colorees).

---

## Icones

Bibliothèque, icônes personnalisées et classes utilitaires : voir
[Iconographie](#iconographie).

```html
<i class="fi fi-rr-document"></i>
```

---

## Bonnes pratiques

1. **Toujours utiliser les variables SCSS** - Ne jamais coder en dur les valeurs hex
2. **Verifier l'accessibilite** - Utiliser uniquement les combinaisons approuvees AA
3. **Importer `variables`** - Dans chaque fichier SCSS de composant
4. **Consulter Figma** - Pour toute question sur le design, verifier la source de verite
5. **Penser mobile-first** - Tester sur petits ecrans, utiliser les mixins responsive
6. **Réutiliser un composant partagé** avant d'en écrire un (voir le [catalogue](#catalogue-des-composants)), et préférer les composants du kit UI aux équivalents Material

---

## Responsive Design

Le design system inclut un systeme complet de breakpoints et utilitaires responsive pour assurer la lisibilite sur tous les ecrans.

### Breakpoints

| Nom | Variable SCSS | Largeur max | Usage |
|-----|---------------|-------------|-------|
| Mobile | `$breakpoint-mobile` | 576px | Smartphones |
| Tablet | `$breakpoint-tablet` | 768px | Tablettes, petits laptops |
| Desktop | `$breakpoint-desktop` | 1024px | Laptops, ecrans moyens |
| Wide | `$breakpoint-wide` | 1440px | Grands ecrans |

### Mixins responsive (`_responsive.scss`)

Importer le fichier pour utiliser les mixins :

```scss
@import 'responsive';

.mon-composant {
  padding: $spacing-lg;

  @include tablet {
    padding: $spacing-md;
  }

  @include mobile {
    padding: $spacing-sm;
  }
}
```

**Mixins de breakpoints :**

| Mixin | Description |
|-------|-------------|
| `@include mobile { }` | 576px et moins |
| `@include tablet { }` | 768px et moins |
| `@include tablet-only { }` | Entre 577px et 768px |
| `@include desktop { }` | 1024px et moins |
| `@include desktop-only { }`, `@include extra-wide { }` | Plages complémentaires (voir `_responsive.scss`) |
| `@include wide { }` | 1025px et plus |

**Mixins de layout :**

| Mixin | Description |
|-------|-------------|
| `@include container-padding` | Padding horizontal adaptatif (`$spacing-xxl` > `xl` > `lg` > `md`) |
| `@include container-padding-compact` | Idem, compact (`$spacing-lg` > `md` > `sm`) |
| `@include responsive-grid(4, 2, 1)` | Grille 4 > 3 (petit desktop) > 2 > 1 colonnes |
| `@include responsive-flex-row` | Row > column sur mobile |
| `@include responsive-sidebar-layout(270px)` | Sidebar + content adaptatif (270px par défaut) |
| `@include responsive-modal(720px)`, `@include responsive-map-container(450px)` | Modale et carte adaptatives |
| `@include hide-mobile`, `hide-tablet`, `show-mobile-only`, `show-tablet-only` | Masquage par breakpoint |
| `@include responsive-table` | Table scrollable sur mobile |

**Mixins de typographie :**

| Mixin | Description |
|-------|-------------|
| `@include responsive-page-title` | H1 adaptatif (`$font-size-h1` > 32px > 25px) |
| `@include responsive-section-title` | H2 adaptatif (`$font-size-h2` > 25px > 20px) |
| `@include responsive-font(18px, 16px, 14px)` | Taille custom par breakpoint |

### Classes utilitaires responsive

**Affichage/masquage :**

```html
<!-- Masquer sur mobile -->
<div class="d-mobile-none">Visible sauf sur mobile</div>

<!-- Afficher uniquement sur tablette et moins -->
<div class="d-wide-none">Masque sur grands ecrans</div>
```

| Classe | Description |
|--------|-------------|
| `.d-mobile-none` | Masque sur mobile (576px-) |
| `.d-mobile-block/flex` | Affiche block/flex sur mobile |
| `.d-tablet-none` | Masque sur tablette (768px-) |
| `.d-small-desktop-none` | Masque sur petit desktop (1024px-) |
| `.d-wide-none` | Masque sur grand ecran (1025px+) |

**Espacements adaptatifs :**

```html
<div class="mb-lg mb-tablet-md mb-mobile-sm">
  Marge-bottom: $spacing-lg > md > sm
</div>
```

| Suffixe | Mobile | Tablette |
|---------|--------|----------|
| `-mobile-0/xs/sm/md` | 0 / `$spacing-xs` / `sm` / `md` | - |
| `-tablet-sm/md` | - | `$spacing-sm` / `md` |

**Flex responsive :**

```html
<div class="d-flex flex-tablet-column gap-lg gap-mobile-sm">
  <!-- Row sur desktop, column sur tablette -->
</div>
```

| Classe | Description |
|--------|-------------|
| `.flex-mobile-column` | Column sur mobile |
| `.flex-tablet-column` | Column sur tablette |
| `.gap-mobile-xs/sm/md` | Gap reduit sur mobile |

**Grilles responsives :**

```html
<div class="grid-responsive-4">
  <!-- 4 colonnes > 3 > 2 > 1 -->
</div>
```

| Classe | Desktop | Tablette | Mobile |
|--------|---------|----------|--------|
| `.grid-responsive-4` | 4 cols (3 sous 1024px) | 2 cols | 1 col |
| `.grid-responsive-3` | 3 cols | 2 cols | 1 col |
| `.grid-responsive-2` | 2 cols | 2 cols | 1 col |

**Containers :**

```html
<div class="container-responsive">
  <!-- Padding horizontal : $spacing-xxl > xl > lg -->
</div>

<div class="container-responsive-compact">
  <!-- Padding horizontal : $spacing-lg > md > sm -->
</div>
```

**Tables :**

```html
<div class="table-responsive">
  <table>...</table>
</div>
```

**Largeur :**

| Classe | Description |
|--------|-------------|
| `.w-mobile-100` | width: 100% sur mobile |
| `.w-tablet-100` | width: 100% sur tablette |

### Typographie responsive

Les titres s'adaptent automatiquement :

| Element | Desktop | Tablette (≤ 768px) | Mobile (≤ 576px) |
|---------|---------|----------|--------|
| Base `html` | 14px | 13px | 13px |
| H1 | 43px | 32px | 25px |
| H2 | 29px | 25px | 22px |
| H3 | 22px | 18px | 16px |
| H4 | 18px | 16px | 14px |
| Subtitle | 14px | 12px | 11px |
| Small / mention | 13px | 13px | 11px |

**Classes de taille par breakpoint :**

```html
<p class="text-mobile-lg">
  Texte plus grand sur mobile pour lisibilite
</p>
```

| Classe | Taille |
|--------|--------|
| `.text-mobile-lg/md/sm` | 14 / 13 / 11px sur mobile |
| `.text-tablet-lg/md/sm` | 15 / 14 / 12px sur tablette seule |

### Exemple complet

```html
<!-- Layout responsive -->
<div class="container-responsive">
  <h1>Titre de page</h1>

  <!-- Sidebar + content -->
  <div class="d-flex gap-lg flex-tablet-column">
    <aside class="d-tablet-none">
      Sidebar (masquee sur tablette)
    </aside>

    <main class="w-tablet-100">
      <!-- Grille de cartes -->
      <div class="grid-responsive-3">
        <div class="p-lg p-mobile-md">Carte 1</div>
        <div class="p-lg p-mobile-md">Carte 2</div>
        <div class="p-lg p-mobile-md">Carte 3</div>
      </div>

      <!-- Table scrollable -->
      <div class="table-responsive">
        <table>...</table>
      </div>
    </main>
  </div>
</div>
```

---

## Boutons

> **Source Figma** : Boutons et liens (voir `FIGMA_LINKS.md`)

### Boutons principaux (Primary)

Action principale, fond plein.

| Etat | Fond | Texte | Bordure |
|------|------|-------|---------|
| Defaut | `#025359` | Blanc | - |
| Survol | `#025359` (plus fonce) | Blanc | - |
| Actif (clique) | `#025359` | Blanc | - |
| Inactif | `#C6C6C6` | `#746F6E` | - |

```html
<!-- Angular Material -->
<button mat-flat-button color="primary">Defaut</button>
<button mat-flat-button color="primary" disabled>Inactif</button>
```

### Boutons secondaires (Secondary)

Action alternative, fond transparent avec bordure.

| Etat | Fond | Texte | Bordure |
|------|------|-------|---------|
| Defaut | Blanc | `#025359` | `#025359` |
| Survol | `#025359` | Blanc | `#025359` |
| Actif (clique) | `#025359` | Blanc | `#025359` |
| Inactif | Blanc | `#C6C6C6` | `#C6C6C6` |

```html
<!-- Angular Material -->
<button mat-stroked-button>Defaut</button>
<button mat-stroked-button disabled>Inactif</button>
```

### Boutons tertiaires (Text only)

Action discrete, texte seul sans fond ni bordure.

| Etat | Texte |
|------|-------|
| Defaut | `#025359` |
| Survol | `#025359` (fond leger) |
| Inactif | `#C6C6C6` |

```html
<!-- Angular Material -->
<button mat-button>Bouton tertiaire</button>
```

### Tailles de boutons

| Taille | Classe | Usage |
|--------|--------|-------|
| Medium (M) | - | Defaut, actions principales |
| Small (S) | `.btn-sm` | Actions secondaires, tableaux |
| Large (L) | `.btn-lg` | Appels à l'action mis en avant |

### Variantes de boutons

- **Dropdown** : Bouton avec chevron pour menu deroulant
- **Icone a gauche** : Bouton avec icone avant le texte
- **Icone + dropdown** : Combinaison des deux

### Boutons icone seule

Boutons circulaires ou carres avec icone uniquement.

| Etat | Fond | Icone |
|------|------|-------|
| Defaut | Transparent | `#025359` |
| Survol | `#025359` | Blanc |
| Clique | `#025359` (plus fonce) | Blanc |
| Inactif | Transparent | `#C6C6C6` |

---

## Formulaires

> **Source Figma** : Formulaires (voir `FIGMA_LINKS.md`)

### Champs de texte - Etats

| Etat | Bordure | Fond | Texte label | Texte input |
|------|---------|------|-------------|-------------|
| Vide | `#C6C6C6` | Blanc | `#343433` | - |
| Placeholder | `#C6C6C6` | Blanc | `#343433` | `#746F6E` (italic) |
| Rempli | `#C6C6C6` | Blanc | `#343433` | `#343433` |
| Focus | `#025359` + shadow | Blanc | `#343433` | `#343433` |
| Inactif | `#C6C6C6` | `#F6F6F6` | `#746F6E` | `#746F6E` |
| Erreur | `#E12329` | Blanc | `#343433` | `#343433` |

### Style du champ focus

```scss
// Shadow pour etat focus
box-shadow: 0px 0px 0px 2px rgba(2, 83, 89, 0.2);
border-color: $primary-color; // #025359
```

### Champ obligatoire

Le label est suivi d'un astérisque rouge. Avec `<app-form-field>`, écrire
`[required]="true"` (voir le [catalogue](#formfieldcomponent-app-form-field)).

```html
<label>Champ obligatoire <span class="text-error">*</span></label>
```

### Champ erreur

- Bordure rouge `#E12329`
- Icone d'exclamation rouge dans le champ
- Message d'erreur en rouge sous le champ

```html
<mat-form-field>
  <input matInput [class.error]="hasError">
  <mat-error>Message d'erreur</mat-error>
</mat-form-field>
```

### Texte d'aide

Deux formats possibles :
1. Texte d'aide sous le label (peut contenir un lien cliquable)
2. Icone info (i) a cote du label avec tooltip

### Champs cote a cote

Plusieurs `app-form-field` sur une meme ligne : les envelopper dans `.form-row-aligned`
(`styles.scss`, #527). Une grille partagee (`subgrid`) aligne d'une colonne a l'autre
le label, le texte d'aide, le champ et les erreurs, meme quand les aides n'ont pas la
meme hauteur. Une colonne par champ ; les champs s'empilent sous `$breakpoint-tablet`.

```html
<div class="form-row-aligned">
  <app-form-field label="Rang du plan de gestion" [required]="true" helpText="…">
    <input type="number" formControlName="rang">
  </app-form-field>
  <app-form-field label="Surface totale concernee" helpText="…" suffix="ha">
    <input type="number" formControlName="surface">
  </app-form-field>
</div>
```

Ne pas poser deux `app-form-field` dans une simple grille `1fr 1fr` : l'espacement
vertical global entre champs successifs (`app-form-field + app-form-field`, 24px)
decale alors le champ de droite.

### Types de champs speciaux

| Type | Description |
|------|-------------|
| Dropdown | Chevron a droite pour selection |
| Date | Format JJ/MM/AAAA avec icone calendrier |
| Recherche dropdown | Icone loupe + chevron |
| Textarea | Champ multiligne avec resize |
| Frequence | Input numerique avec boutons +/- (maquette ; pas de composant partagé à ce jour) |

### Checkbox et Radio

| Element | Bordure selectionnee | Bordure non selectionnee | Coche/Point |
|---------|---------------------|-------------------------|-------------|
| Checkbox | `#025359` | `#025359` | `#025359` |
| Radio | `#025359` | `#025359` | `#025359` |
| Inactif | `#C6C6C6` | `#C6C6C6` | `#C6C6C6` |

```scss
// Checkbox selectionnee
border-color: $primary-color;
.check-icon { color: $primary-color; }

// Radio selectionnee
border-color: $primary-color;
.radio-dot { background: $primary-color; }
```

---

## Tableaux

> **Source Figma** : Tableaux (voir `FIGMA_LINKS.md`)

### Header du tableau

| Element | Fond | Texte | Icone tri |
|---------|------|-------|-----------|
| Header | `#025359` | Blanc | Blanc (fleche) |
| Colonne triable active | `#025359` | Blanc | Blanc + fleche pleine |
| Colonne triable non triee | `#025359` | Blanc | Blanc + fleche vide |

```scss
.table-header {
  background: $primary-color;
  color: white;
  border-radius: 4px 4px 0 0;
}
```

### Lignes du tableau

| Element | Fond | Bordure |
|---------|------|---------|
| Ligne | Blanc | - |
| Ligne alternée (`.striped`) | `$beige` à 50 % (lignes impaires) | - |
| Filet separateur vertical | - | `#E4E4E4` (fin) |
| Contour tableau | - | `#E4E4E4`, border-radius 4px |

Tableaux d'administration : classe `.admin-table` (`_tables.scss`), avec
`.striped` pour l'alternance, `.clickable-row` pour une ligne cliquable,
cellules `.cell-primary`, `.cell-badge`, `.cell-date`, `.cell-actions`,
`.cell-truncate`, colonnes `.col-hide-mobile` / `-tablet` / `-laptop`,
conteneur `.table-responsive`, première colonne figée `.table-sticky-first`.

```html
<table class="admin-table striped">…</table>
```

### Types de cellules

| Type | Description |
|------|-------------|
| Texte | Texte simple `#343433` |
| Texte bold col. principale | Font-weight bold, `#025359` |
| Texte + secondaire | Texte principal + texte gris `#746F6E` |
| Tag/Chip | Badge colore (voir section Chips) |
| Action | Boutons icone (voir section Boutons) |
| Cellule accordeon | Chevron pour deplier/replier |
| Input Min/Max | Deux champs numeriques |
| Checkbox | Case a cocher |
| Radio | Bouton radio |
| Jauge | Barre de progression coloree |

### Colonne fixee (scroll horizontal)

Si une colonne est fixee a gauche lors du scroll horizontal :
- Filet epais vertical a droite de la colonne fixee
- Ombre portee pour indiquer la separation

---

## Accordeons

> **Source Figma** : Accordeons (voir `FIGMA_LINKS.md`)

Composant : `<app-accordion>` (voir le [catalogue](#accordioncomponent-app-accordion)) ;
chevron bas replié, haut déplié (#297).

### Accordeon Large

Utilise pour les sections principales.

| Etat | Fond | Bordure gauche | Icones |
|------|------|----------------|--------|
| Ferme | `#F5B399` (saumon clair) | - | + (expand) |
| Ouvert | `#F5B399` | - | Crayon (edit) + - (collapse) |

```scss
.accordion-large {
  background: rgba($secondary-orange-salmon, 0.2);
  border-radius: 8px;

  &.open {
    .accordion-header { border-radius: 8px 8px 0 0; }
  }
}
```

### Accordeon Indicateur d'etat

Contient un indicateur et des sous-elements.

| Element | Style |
|---------|-------|
| Header | Fond blanc, bordure grise |
| Indicateur | Texte "non" ou valeur |
| Sous-accordeon | Fond vert pale `#C0E3CF`, bordure gauche `#025359` |

### Accordeon Action

Affiche les details d'une action avec metadonnees.

| Element | Style |
|---------|-------|
| Header | Fond blanc, icone Terra Cotta |
| Type d'action | Badge/tag |
| Priorite | Numerote |
| Details | Labels uppercase + valeurs |

### Accordeon Section

Style simple pour sections de contenu.

| Etat | Style |
|------|-------|
| Ferme | Texte uppercase, chevron bas |
| Ouvert | Texte uppercase, chevron haut |

### Accordeon Small

Liste compacte avec puces colorees.

| Element | Style |
|---------|-------|
| Header | Texte simple, chevron |
| Items | Puce coloree (vert `#04854B` ou rouge `#E12329`) + texte |

---

## Autres composants

> **Source Figma** : Autres composants (voir `FIGMA_LINKS.md`)

### Tags/Chips de statut

> **Source Figma** : « 🧩 Tags » (node `4487-30877`). Composant : `<app-tag>`
> (`shared/components/tag/`). Mapping statut → couleur + icone :
> `shared/utils/tag-icons.ts` (source de verite unique).

Palette pastel, **texte toujours noir `#343433`** (les fonds sont desatures
pour rester AA avec du noir). Pill `border-radius: 40px`, hauteur 24px,
padding `2px 10px`, libelle Nunito Regular 13px, icone 12px.

| Variante | Fond | Variable SCSS | Icone | Usage |
|----------|------|---------------|-------|-------|
| `success` | `#CFF1D3` | `$tag-green` | `fi-rr-check` | Valide, Approuve, Actif |
| `error` | `#FFC7C9` | `$tag-red` | `fi-rr-cross` | Rejete, Annule, Expire, Inactif, Erreur |
| `info` / `primary` | `#C1E5EC` | `$tag-cyan` | `fi-rr-memo-circle-check` / `fi-rr-user` | Modifie, Utilisateur |
| `warning` / `draft` | `#FFE6CC` | `$tag-orange` | `fi-rr-edit` / `fi-rr-star` | Brouillon, En attente, Referent |
| `neutral` | `#F9CFBE` | `$tag-salmon` | **aucune** | Libelle neutre |
| `muted` | `#E4E4E4` | `$tag-gray` | `fi-rr-box` | Archive |
| `score-very-bad` … `score-very-good` | palette de scores | `$score-*` | - | Scores |

Les icônes ci-dessus sont celles des statuts usuels : la liste exacte par statut
est dans `tag-icons.ts`. Taille `sm` (20px de haut, 11px) pour les tableaux denses.
Un statut de plan passe par `<app-status-chip [statut]="plan.statut">`, qui
ajoute le libellé traduit et une infobulle.

**Regles issues des annotations de la maquette :**

1. « Tag avec icone pour les statuts principaux ou la couleur et l'icone font
   sens. Pour les autres, une couleur unique de tag, sans icone, afin de ne pas
   multiplier les icones et les couleurs. » → tout libelle qui n'est pas un
   statut connu utilise `variant="neutral"` **sans icone**.
2. « Ne pas utiliser de composant tag/chips, mettre simplement le libelle en
   texte normal » pour deux categories : le **type d'aire protegee**
   (RNN, RNR, PNR, ENS…) et la **reference d'un site / d'un organisme**
   (code INPN). La valeur ajoutee du tag y est jugee limitee et il prend trop
   de place dans les tableaux.
3. Ne jamais reutiliser `$success-color` (#04854B) / `$error-color` (#E12329)
   pour un tag : ce sont des couleurs pleines qui exigent du texte blanc.
   Elles restent valables pour les messages et les puces, pas pour les tags.
4. Verifier qu'une icone existe dans le set **Uicons Rounded Regular 2.6.0**
   (celui que charge `index.html`) avant usage : le nom de la maquette ne correspond pas toujours a un glyphe
   reel (ex. `fi-rr-file-check` n'existe pas → `fi-rr-memo-circle-check`).

### Separateur

Ligne horizontale simple. Pas de classe globale : `border-bottom: 1px solid $gray-light;`.

### Liste a puces colorees

Puces carrées du kit, en images (`assets/images/puces/puce-<couleur>.png`).

| Classe | Fichier | Puce |
|--------|---------|------|
| `.list-custom` sur `<ul>` | `_typography.scss` | primaire ; variantes `.list-puce-terra-cotta`, `-salmon`, `-yellow`, `-pale-green` |
| `.list-bullets` + `.list-bullets-item` | `_components.scss` | terra cotta, item cliquable (survol souligné) |

```html
<ul class="list-custom list-puce-terra-cotta">
  <li>Élément</li>
</ul>
```

### Jauges de progression

Avancement d'un plan dans sa période : composant `<app-plan-gauge>`
(`shared/components/plan-gauge/`). Pas de classe globale `.gauge-*`.
Hors `not-started`, un trait marque le mi-parcours et un pointeur l'année courante.

| `status` | Couleur | Rendu |
|----------|---------|-------|
| `not-started` | primaire | Barre vide |
| `first-half` | primaire (`$gauge-first-half`) | Remplie au prorata des années écoulées |
| `second-half` | terra cotta (`$gauge-second-half`) | Idem |
| `exceeded` | terra cotta (`$gauge-exceeded`) | Pleine + points de dépassement |

```html
<app-plan-gauge status="first-half" [startYear]="2022" [endYear]="2032"></app-plan-gauge>
```

### Bloc info/conseil

Encadre avec fond colore pour informations importantes (`.info-block`, `_components.scss`, #742).

| Type | Classe | Fond | Bordure gauche | Icone (Uicons) |
|------|--------|------|----------------|----------------|
| Info/Conseil | `.info-block` | `#C0E3CF` (vert pale) | - | `fi-rr-bulb` primary |
| Succes | `.info-block-success` | `#C0E3CF` (vert pale) | `#04854B` | `fi-rr-check-circle` primary |
| Warning | `.info-block-warning` | `#FEC180` (jaune) | `#025359` | `fi-rr-triangle-warning` primary |
| Erreur | `.info-block-error` | `rgba(#E12329, 0.1)` | `#E12329` | `fi-rr-cross-circle` erreur |

Texte toujours noir `#343433` (titre en primary sauf erreur) : le gris fonce n'est pas AA sur ces fonds.
L'icone est posee par la feuille globale sur `<div class="info-block-icon"></div>` : jamais d'emoji.

```html
<div class="info-block">
  <div class="info-block-icon"></div>
  <div class="info-block-content">
    <p class="info-block-content-title">Titre</p>
    <p class="info-block-content-text">Texte</p>
  </div>
</div>
```

### Filtres

| Element | Style |
|---------|-------|
| Bouton FILTRER | Primary filled |
| Dropdowns | Fond blanc, bordure grise, chevron |
| Dropdown ouvert | Liste checkbox avec labels |
| Badge compteur | Cercle primary avec nombre (`activeCount` de `<app-filter-dropdown>`) |

Composants : voir [Filtres](#filtres-app-filter-) dans le catalogue.

### Tuiles de navigation

Composant : `<app-navigation-tile>` (voir le catalogue).

| Element | Style |
|---------|-------|
| Image | Coins arrondis 20px en haut |
| Titre | Texte + fleche, fond blanc |
| Contour | Ombre portee legere |

### Liste de documents

| Element | Style |
|---------|-------|
| Icone dossier | Primary `#025359` |
| Nom fichier | Puce carree primary + texte |
| Action telechargement | Icone download primary |
| Bouton Ajouter | Secondary stroked |

### Pagination

Composant : `<app-pagination>` (voir le catalogue). La classe `.pagination-custom`
(`_components.scss`) reste pour les pages non migrées.

| Element | Style |
|---------|-------|
| Page active | Fond primary `#025359`, texte blanc |
| Page inactive | Fond blanc, texte `#343433` |
| Ellipsis | "..." |
| Fleches | Chevrons primary |


---

## Iconographie

> **Source Figma** : Iconographie (voir `FIGMA_LINKS.md`)

### Bibliotheque principale : UICONS by Flaticon

**Style** : Rounded Regular (`fi-rr-*`), version **2.6.0**, chargée par
`frontend/src/index.html` :

```html
<link rel="stylesheet" href="https://cdn-uicons.flaticon.com/2.6.0/uicons-regular-rounded/css/uicons-regular-rounded.css">
```

```html
<i class="fi fi-rr-document"></i>
```

Avant d'utiliser une icône, vérifier qu'elle existe dans cette version : le nom
d'une maquette ne correspond pas toujours à un glyphe réel (`fi-rr-file-check`
n'existe pas → `fi-rr-memo-circle-check`).

### Icones personnalisees

| Besoin | Rendu |
|--------|-------|
| Réalisation d'une action (5 statuts) | `<app-action-icon>` (SVG dessiné par le composant) |
| Score / évaluation (smileys) | `<app-score-icon>` ; badges `assets/images/icons/score-badges/score-*.svg` |
| Icône propre à une tuile d'accueil | `assets/images/icons/<nom>.svg`, appelée par `uicon="custom:<nom>"` |

Statuts et couleurs de ces deux composants : voir le
[catalogue](#scoreiconcomponent-app-score-icon).

### Classes utilitaires pour icones (`_components.scss`)

| Classe | Effet |
|--------|-------|
| `.icon-xs` | 11px |
| `.icon-sm` / `-md` / `-lg` / `-xl` / `-xxl` | taille de `$font-size-base` / `-h4` / `-h3` / `-h2` / `-h1` |
| `.icon-primary`, `-secondary` (gris foncé), `-success`, `-warning`, `-error`, `-info`, `-white`, `-muted` | couleur |
| `.icon-text` | icône + texte alignés |
| `.icon-btn` (+ `.icon-btn-primary`, `-sm`, `-lg`) | bouton icône carré, gris foncé, primaire au survol |
| `.icon-circle` (+ `-primary`, `-success`, `-warning`, `-error`, `-sm`, `-lg`) | icône dans un disque |
| `.help-icon`, `.field-hint` | aide contextuelle d'un champ |

### Images et textures

Fonds et formes du kit dans `frontend/src/assets/images/` : `tile-backgrounds/`
et `corner-shapes/` (tuiles d'accueil), `ellipses/`, `puces/`, `banner-waves.png`
(hero des pages d'un plan, mixin `plan-page-hero-pattern`), `data-waves.png`.

---

## Classes globales

Classes disponibles sans import, par fichier (chemins sous `frontend/src/`).

| Fichier | Classes |
|---------|---------|
| `assets/scss/_typography.scss` | `h1`-`h4` / `.h1`-`.h4`, `.subtitle`, `.text-regular`, `.text-bold`, `.text-small`, `.text-mention`, `.link-default`, `.link-survol`, `.link-inactif`, `.list-custom` (+ `.list-puce-*`), `.text-primary`, `.text-success`, `.text-error`, `.text-muted`, `.text-white`, alignement et casse (`.text-center`, `.text-uppercase`…) |
| `assets/scss/_material-overrides.scss` | `.btn-sm`, `.btn-lg` ; sur `mat-chip` : `.status-*`, `.score-*` (filet, voir [Chips](#chips-et-badges-de-statut)) ; accordéons Material : `.border-primary`, `.border-secondary`, `.border-success`, `.border-error` |
| `assets/scss/_components.scss` | `.action-indicator` (+ `.action-planned`, `.action-planned-realized`, `.action-planned-partial`, `.action-realized-unplanned`, `.action-partial-unplanned`), `.score-emoji` (+ `.score-*`, `.score-no-data`), `.tile` (`-image`, `-content`, `-title`, `-arrow`), `.info-block` (+ `-success`, `-warning`, `-error`), `.breadcrumb` (`-home`, `-separator`, `-item`), `.action-bar` (+ `.with-sidebar`, `.with-sidebar-collapsed`), `.sidebar-menu` (`-section`, `-item`, `-dropdown`, `.submenu`), `.segmented-control` (`-option`), `.list-bullets` (`-item`), `.documents-list` (`-title`, `-item`, `-add`), `.pagination-custom` (`-btn`, `-ellipsis`), classes d'icônes, `.help-icon`, `.field-hint`, `.lock-banner` (bandeau « plan verrouillé ») |
| `assets/scss/_tables.scss` | `.admin-table` (voir [Tableaux](#tableaux)), `.table-responsive`, `.table-card-view`, `.count-badge` |
| `styles.scss` | espacements `.m-*`, `.mt-*`, `.mb-*`, `.p-*`… (`xxs` → `xxl`) et leurs variantes responsive ; `.form-row-aligned` (champs côte à côte, #527) ; `.d-none`, `.d-flex`, `.d-block`, `.d-grid` ; `.flex-row`, `.flex-column`, `.justify-content-*`, `.align-items-*` ; `.bg-primary`, `.bg-success`, `.bg-error`, `.bg-beige`, `.bg-score-*`… ; `.rounded`, `.rounded-sm`, `.rounded-lg`, `.rounded-circle` ; `.shadow-sm`, `.shadow`, `.shadow-lg` ; utilitaires responsive (voir [Responsive](#responsive-design)) |

Un fond `.bg-*` impose sa couleur de texte : voir les combinaisons AA plus haut.

---

## Catalogue des composants

Composants standalone de `frontend/src/app/shared/components/`, à préférer aux
équivalents Angular Material (revue design 05/2026, issues #298 à #304).

Règles communes :

- **Détection de changements** : depuis Angular 22, un composant sans
  `changeDetection` est en `OnPush`. Les composants existants portent
  `ChangeDetectionStrategy.Eager` (l'ancien défaut) ; un nouveau composant qui
  modifie des champs ordinaires (pas des signaux) doit faire de même, sinon
  l'affichage ne suit pas.
- **Booléens** : lier en `[input]="true"` tout input booléen déclaré sans `booleanAttribute` (cas de tous les composants ci-dessous, sauf les filtres). Un attribut nu vaut `""` et
  casse le build de production (AOT strict), sans que Jest ni `tsc` le voient.
- **Textes** : les libellés passés aux inputs viennent de `fr.json` (`| translate`).

### NavigationTileComponent (`app-navigation-tile`)

Tuile de l'accueil : fond coloré à vagues, coin arrondi avec icône, titre et flèche. Dossier `navigation-tile/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `title` | `''` | Titre en bas de la tuile |
| `uicon` | `'fi-rr-folder'` | Icône Uicons, ou `custom:<nom>` pour `assets/images/icons/<nom>.svg` |
| `link` | `'/'` | Route |
| `color` | `'primary'` | `primary`, `salmon`, `terra-cotta`, `yellow` |

Images lues : `assets/images/tile-backgrounds/bg-<color>.png` et
`corner-shapes/corner-<color>.png`. Le type accepte aussi `pale-green`, mais
aucun fond `bg-pale-green.png` n'est livré : ne pas l'utiliser sans l'ajouter.

```html
<app-navigation-tile title="Mes plans de gestion" uicon="fi-rr-document" link="/plans" color="primary"></app-navigation-tile>
```

### EllipseIconButtonComponent (`app-ellipse-icon-button`)

Ellipse colorée portant une icône (décor de titres et de boutons). Dossier `ellipse-icon-button/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `icon` | `'fi-rr-document'` | Icône Uicons |
| `ellipseColor` (alias `color`) | `'primary'` | `primary`, `salmon`, `terra-cotta`, `yellow`, `pale-green`, `white`, `beige`, `gray`, `gray-light` |
| `iconColor` | `'white'` | `white` ou `primary` — respecter les combinaisons AA du fond |
| `size` | `'md'` | `xs` à `xl` |
| `showBorder` / `showShadow` | `true` | Bordure blanche / ombre |

```html
<app-ellipse-icon-button icon="fi-rr-search" ellipseColor="white" iconColor="primary" size="lg"></app-ellipse-icon-button>
```

`<app-section-title>` (`section-title/`) combine cette ellipse et un titre de
section (`title`, `icon`, `ellipseColor`, `titleColor`, `linkText` / `linkUrl`, `tooltip`).

### ScoreIconComponent (`app-score-icon`)

Smiley SVG d'un score. Fichiers `icons/score-icon.component.*`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `level` | `'neutral'` | `very-bad` (#FF7579), `bad` (#FA9965), `neutral` (#F7D35C), `good` (#82DB8A), `very-good` (#81C9D8), `no-data` (#DADADA) |
| `size` | `20` | Taille en px |

```html
<app-score-icon level="good" [size]="24"></app-score-icon>
```

### ActionIconComponent (`app-action-icon`)

Indicateur SVG du statut d'une action. Fichiers `icons/action-icon.component.*`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `status` | `'planned'` | `planned` (cercle pointillé), `planned-realized` (cercle plein + ✓), `planned-partial` (demi-cercle + ✓), `realized-unplanned` (cercle + ✗), `partial-unplanned` (demi-cercle + ✗) |
| `size` | `28` | Taille en px |

```html
<app-action-icon status="planned-realized" [size]="28"></app-action-icon>
```

### TagComponent (`app-tag`)

Tag unifié (#296) : pastille sans bordure, remplace `mat-chip` + `.status-*` / `.score-*`. Dossier `tag/`.
Variantes, couleurs et règles d'usage : [Tags](#tagschips-de-statut).

| Input | Défaut | Rôle |
|-------|--------|------|
| `variant` | `'neutral'` | `success`, `error`, `info` / `primary`, `warning` / `draft`, `neutral`, `muted`, `score-*` |
| `label` | `''` | Texte |
| `icon` | — | Classe Uicons, seulement pour un statut principal |
| `size` | `'md'` | `sm` pour les tableaux denses |
| `clickable` | `false` | Curseur et survol ; sans lui, aucun effet au survol |

```html
<app-tag [variant]="tag.variant" [icon]="tag.icon" [label]="'plans.status.valide' | translate"></app-tag>
```

où `tag = getPlanStatusTag(plan.statut)` (`shared/utils/tag-icons.ts`).

Dérivés :

- `<app-status-chip [statut]="plan.statut" size="sm">` (`status-chip/`) : statut de plan, libellé traduit et infobulle.
- `<app-priority-badge [label]="op.priorite_label" [showLabel]="false">` (`priority-badge/`) : priorité d'une action, pastille ronde 1 rouge / 2 jaune / 3 bleu, chiffre noir (#566).
- `<app-provenance-tag [libelle]="…" [instanceId]="…" [datePublication]="…">` (`provenance-tag/`) : structure d'origine d'un résultat d'exploration (#692).

### EuFundingNoticeComponent (`app-eu-funding-notice`)

Bloc de financement européen en pied de page de l'accueil. Dossier `eu-funding-notice/`, sans input.

Il affiche le bloc marque officiel UE + LIFE BIODIV'FRANCE
(`assets/images/bloc-marque-ue-life-biodiv.jpg`, logos à ne jamais recomposer)
et la mention UE obligatoire (clé `euFunding.disclaimer`) dans un encart.
**Obligation contractuelle du financement LIFE** : toute modification du texte
ou du visuel doit être validée par la coordination communication du LIFE BIODIV'FRANCE.

### HeaderComponent (`app-header`)

Barre de navigation principale : logo, menus, cloche de notifications, lien
« Aide », et les bandeaux globaux (impersonation, types d'action à actualiser
#751). Dossier `header/`, sans input. Chaque page le pose en tête de son
gabarit : `<app-header></app-header>`.

### SearchBarComponent (`app-search-bar`)

Barre de recherche (#298). Dossier `search-bar/`. Le texte d'aide se place avant le champ (accessibilité).

| Input | Défaut | Rôle |
|-------|--------|------|
| `mode` | `'auto'` | `auto` : filtre à la frappe ; `manual` : bouton de recherche |
| `value` | `''` | Liaison double (`[(value)]`) |
| `placeholder`, `helpText`, `ariaLabel` | `''`, —, `'Rechercher'` | Textes |
| `disabled` | `false` | — |

Sorties : `valueChange`, `search` (mode manuel), `cleared`.

```html
<app-search-bar mode="manual" helpText="Entrez au moins 2 caractères" (search)="onSearch($event)"></app-search-bar>
```

### CheckboxComponent (`app-checkbox`)

Case à cocher du kit (carré arrondi, sans le halo Material, #299), compatible Reactive Forms. Dossier `checkbox/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `checked` | `false` | Liaison double (`[(checked)]`), ou `formControlName` |
| `label` / `mention` | `''` / — | Libellé et texte d'appoint sous le libellé |
| `indeterminate` | `false` | Tiret, `aria-checked="mixed"` (case maître) |
| `size` | `'sm'` | `sm` 18px ; `md` 20px, spec des filtres (#592) |
| `theme` | `'light'` | `dark` sur fond primaire (sidebar des filtres) |
| `disabled` | `false` | — |

```html
<app-checkbox formControlName="active" label="Site actif"></app-checkbox>
```

### FormFieldComponent (`app-form-field`)

Champ compact (#300) : libellé au-dessus, astérisque rouge si requis, aide, erreur, suffixe. Dossier `form-field/`.
Le `<input>` / `<select>` / `<textarea>` est projeté : `formControlName` ou `ngModel` se posent sur lui.

| Input | Défaut | Rôle |
|-------|--------|------|
| `label` | `''` | Libellé |
| `required` | `false` | Astérisque — écrire `[required]="true"`, jamais l'attribut nu |
| `helpText` | — | Aide entre libellé et champ |
| `error` | — | Message ; active l'état erreur |
| `suffix` | — | Unité (`ha`, `€`) |

```html
<app-form-field label="Surface" suffix="ha" [required]="true" [error]="erreurSurface()">
  <input type="number" formControlName="surface" />
</app-form-field>
```

Plusieurs champs sur une ligne : [Champs côte à côte](#champs-cote-a-cote).

### StepperComponent (`app-stepper`)

Étapes numérotées d'un processus (import en masse…, #301). Dossier `stepper/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `steps` | `[]` | `StepperStep[]` : `{ id, label, completed? }` |
| `currentStep` | `1` | Étape active (id ou rang à partir de 1) |
| `allowGoBack` | `true` | Étapes terminées cliquables |

Sortie : `stepClick` (l'étape cliquée).

```html
<app-stepper [steps]="etapes" [currentStep]="3" (stepClick)="goToStep($event)"></app-stepper>
```

### EntityTileComponent (`app-entity-tile`)

Tuile compacte d'un site, d'un utilisateur ou d'un organisme (#302). Dossier `entity-tile/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `icon` | `'fi-rr-document'` | Icône Uicons |
| `name` / `subtitle` | `''` / — | Nom (gras), sous-ligne (gris foncé) |
| `routerLink` / `href` | — | Rend la tuile cliquable (lien interne / externe) |
| `clickable` | `false` | Survol + sortie `tileClick`, sans navigation |
| `locked` | `false` | Cadenas, opacité réduite, non cliquable (site sans accès) |

Slots : `[tileAction]` à droite (bouton, tag), contenu libre sous le nom.

```html
<app-entity-tile icon="fi-rr-user" name="Marie Dupont" subtitle="marie@test.fr">
  <app-tag tileAction variant="warning" label="Référent"></app-tag>
</app-entity-tile>
```

### AccordionComponent (`app-accordion`)

Accordéon générique, chevron bas / haut (#297, #303). Dossier `accordion/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `title` | `''` | Titre de l'en-tête |
| `variant` | `'default'` | `default`, `enjeu` (terra cotta), `fcr` (saumon), `subtle` (gris clair), `section` (titre sombre en majuscules, sans bande latérale, #334) |
| `size` | `'md'` | `sm`, `md`, `lg` |
| `expanded` | `false` | État ; liaison double via `expandedChange` |
| `disabled` | `false` | En-tête non cliquable |

Slots : `[accordionIcon]` (à gauche du titre), `[accordionActions]` (à droite, près du chevron), corps par défaut.

```html
<app-accordion variant="enjeu" title="Enjeu 3 : Préservation" [(expanded)]="isOpen">
  <i accordionIcon class="fi fi-rr-mountains"></i>
  <p>Détails…</p>
</app-accordion>
```

### AnchorNavComponent (`app-anchor-nav`)

Navigation par ancres internes : boutons tertiaires séparés par `/`, défilement doux (#304). Dossier `anchor-nav/`.

| Input | Défaut | Rôle |
|-------|--------|------|
| `items` | `[]` | `AnchorNavItem[]` : `{ id, label, icon? }` |
| `activeId` | — | Élément mis en évidence |
| `scrollOnClick` | `true` | Défile jusqu'à l'élément d'`id` correspondant |

Sortie : `itemClick`. Chaque section ciblée porte l'`id` de son entrée (`<section id="overview">`).

```html
<app-anchor-nav [items]="sections" [activeId]="currentSection"></app-anchor-nav>
```

### PaginationComponent (`app-pagination`)

Pagination d'une liste. Dossier `pagination/`. Inputs signaux : `totalItems` (requis),
`pageSize` (20), `currentPage` (1) ; sortie `pageChange`.

```html
<app-pagination [totalItems]="total()" [currentPage]="page()" (pageChange)="page.set($event)"></app-pagination>
```

### Filtres (`app-filter-*`)

Composants de `filters/` (#592), importables par le barrel `shared/components/filters`.

| Composant | Rôle | Inputs essentiels |
|-----------|------|-------------------|
| `app-filter-bar` | Barre horizontale, responsive intégré | `showReset` ; sortie `reset` |
| `app-filter-dropdown` | Déclencheur + panneau (CDK overlay) | `label` (requis), `variant` (`inline` / `field`), `activeCount` (pastille compteur), `summary`, `placeholder`, `theme`, `[(open)]` |
| `app-filter-option-list` | Liste d'options à cocher | `options` (requis), `[(selected)]`, `multiple`, `searchable` |
| `app-filter-tree` | Options en arbre | `searchable`, `cascade` |

Le contenu du panneau se déclare dans `<ng-template appFilterPanel>` ; `HighlightMatchPipe` surligne le terme cherché.

```html
<app-filter-bar [showReset]="filters.hasActive()" (reset)="filters.reset()">
  <app-filter-dropdown label="Enjeu" [activeCount]="filters.enjeux().length">
    <ng-template appFilterPanel>…</ng-template>
  </app-filter-dropdown>
</app-filter-bar>
```

### Graphiques (`shared/components/charts/`)

Graphiques SVG maison, sans dépendance, pilotés par les données, issus de la page
Figma « Graphiques ». Importer par le barrel `shared/components/charts`. Utilisés
par la page Bilan de la gestion (`features/plans/suivis/plan-bilan.component`).
Couleurs, motifs et mesures : [Graphiques](#graphiques-page-bilan-de-la-gestion).

| Composant | Sélecteur | Inputs essentiels |
|-----------|-----------|-------------------|
| `ChartCardComponent` | `app-chart-card` | `title`, `subtitle`, `accent` (fond vert pâle) ; slot `[cardActions]` |
| `ChartLegendComponent` | `app-chart-legend` | `items` (`LegendItem[]`), `inline` |
| `DonutChartComponent` | `app-donut-chart` | `slices` (`DonutSlice[]`), `size`, `thickness`, `legendPosition`, `legendValue`, `centerValue` / `centerLabel` |
| `BarChartComponent` | `app-bar-chart` | `data` (`BarDatum[]`), `mode` (`simple`, `stacked` par défaut, `grouped`), `maxY`, `yLabel`, `showValues` |
| `LineChartComponent` | `app-line-chart` | `xLabels`, `series` (`LineSeries[]`), `band` (`LineBand` : min–max + écart-type), `yMin` / `yMax` |
| `RadarChartComponent` | `app-radar-chart` | `axes` (`RadarAxis[]`), `max`, `rainbow` (fond dégradé des scores) |

- **Motifs** : `DonutSlice`, `BarSegment` et `LegendItem` acceptent
  `pattern?: 'solid' | 'hatch' | 'cross' | 'dots'`. `ChartDefsComponent`
  (`<svg:g ccdChartDefs [defs]="…">`) rend les `<pattern>`, uniques par
  instance grâce à `PatternRegistry`.
- **Infobulles** : `BarDatum.title` et `RadarAxis.title` portent le nom complet
  derrière un libellé court (« Enjeu 1 », #753).
- **Helpers** (`chart.types.ts`) : `SCORE_PALETTE` (0 = sans donnée … 5),
  `scoreColor(v)` (couleur du score le plus proche), `smoothPath()` (courbes de
  Bézier), `nextChartUid()`.

```html
<app-chart-card title="Taux de réalisation des actions">
  <app-donut-chart [slices]="slices" legendPosition="side"></app-donut-chart>
</app-chart-card>
```

### Autres composants partagés

Composants métier, à réutiliser plutôt qu'à réécrire : `app-plan-gauge`
(voir [Jauges](#jauges-de-progression)), `app-plan-version-timeline`,
`app-view-scope-toggle`, `app-notification-bell`, `app-partners-band`,
`app-cgu-gate`, `app-champs-additionnels-form`, cartes `app-leaflet-map` /
`app-leaflet-map-edit` / `app-emprise-editor`, référentiels
`app-taxon-autocomplete`, `app-taxon-detail`, `app-habitat-autocomplete`,
`app-habitat-chip`, `app-reference-item-list`, métriques `app-metrique-block`,
`app-metrique-form`, `app-metrique-grid-display`, `app-confirm-dialog`,
`app-access-request-dialog`, `app-module-access-request-dialog`,
`app-arbo-apercu` (un facteur d'influence sous chacun de ses enjeux, pour
comparer l'arborescence actuelle et celle qu'une modification propose : ce qui
change est écrit en toutes lettres, jamais porté par la seule couleur), et les
modales de `modals/`.

---

## References

- **Kit UI Figma** : Voir `FIGMA_LINKS.md` (non versionne) - contient les liens vers toutes les sections (Couleurs, Boutons, Formulaires, Tableaux, Accordeons, Autres composants, Iconographie)
- [WCAG 2.1 Guidelines](https://www.w3.org/WAI/WCAG21/quickref/)
- [Contrast Checker](https://webaim.org/resources/contrastchecker/)
