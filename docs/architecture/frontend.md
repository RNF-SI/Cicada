# Architecture du frontend

Application Angular 22 (TypeScript 6, Node 22) en composants standalone, avec Angular Material et Leaflet. Le code est dans `frontend/src/app/`. Cette page dit où ranger le code et quelles conventions suivre ; les règles métier sont dans les [fiches de fonctionnalités](../FONCTIONNALITES.md), l'interface dans le [Design System](../guides/DESIGN_SYSTEM.md).

## 1. Organisation

| Dossier | Contenu |
|---|---|
| `core/services/` | un service par domaine d'API (`enjeu.service.ts`, `admin.service.ts`, `exploration.service.ts`…), plus l'authentification, Matomo, la journalisation |
| `core/models/` | interfaces TypeScript des réponses de l'API |
| `core/guards/`, `core/interceptors/`, `core/handlers/` | gardes de route, intercepteurs HTTP, `GlobalErrorHandler` |
| `shared/components/` | composants réutilisables (kit UI, modales, graphiques, cartes) |
| `shared/utils/` | fonctions pures : règles d'affichage et de calcul partagées entre écrans (§ 5) |
| `shared/directives/`, `shared/pipes/` | `SurlignerDirective` (mot cherché surligné), `SiteTypeDisplayPipe` |
| `features/<domaine>/` | les pages : `plans/`, `admin/`, `exploration/`, `inventaires/`, `auth/`… ; un sous-dossier `shared/` quand plusieurs pages d'un domaine partagent un composant (`features/plans/shared/plan-sidebar/`) |

`core/index.ts` et `shared/index.ts` regroupent quelques exports ; la plupart des fichiers importent par chemin relatif.

**Routes.** `app.routes.ts` déclare un préfixe par domaine et le charge à la demande : `loadChildren` vers un `<domaine>.routes.ts` (`PLANS_ROUTES`, `ADMIN_ROUTES`…), ou `loadComponent` pour une page seule (`/cgu`, `/referentiels`, `/actions-a-actualiser`). Les routes portent un `title` (« … · CICADA »), affiché dans l'onglet du navigateur. Un composant chargé à la demande tout juste créé peut donner `TS2307` dans `ng serve` : voir le [dépannage](../GUIDE_DEVELOPPEUR.md#4-dépannage).

**Configuration.** `app.config.ts` installe le routeur, les intercepteurs (§ 3), ngx-translate, la locale `fr-FR` (dates `JJ/MM/AAAA`) et les options par défaut des snackbars.

## 2. État

**Pas de NgRx.** L'état vit dans des services `providedIn: 'root'` qui jouent le rôle de stores : un signal privé, exposé en lecture seule (`asReadonly()`) ou par `computed()`. Les composants lisent les signaux ; seuls les services les écrivent.

**Caches.** Un service garde en mémoire ce qui change peu, et fournit de quoi l'oublier. Tout code qui modifie la donnée doit appeler cet oubli, sinon l'écran sert l'ancienne valeur jusqu'au rechargement de la page.

| Service | Ce qui est gardé | Invalidation |
|---|---|---|
| `EnjeuService` | arborescence du plan courant (`getPlanEnjeux()`, clé `plan_id`) | `getPlanEnjeux(id, true)` relit, `updatePlanEnjeuxCache()`, `refreshCurrentPlanEnjeux()` |
| `ExplorationService` | zones, organismes, nomenclatures et structures de la fédération (`shareReplay`) | `oublierInstances()`, appelé par `FederationRaccordementService` et la page des paramètres quand le raccordement ou le partage change |
| `ChampsAdditionnelsService` | définitions des champs additionnels | `oublier()`, appelé par ses propres méthodes d'écriture |
| `ReferentielActionsService` | signal `compte` du bandeau « à actualiser » | relu à la connexion et après chaque choix |

**Détection de changements.** Depuis Angular 22, un composant sans `changeDetection` est en `OnPush`. Les composants existants déclarent `ChangeDetectionStrategy.Eager` (l'ancien défaut). Un nouveau composant fait de même dès qu'il modifie des champs ordinaires ; il peut rester en `OnPush` s'il ne lit que des signaux et des `@Input`.

## 3. Authentification et session

Le détail des règles (durée de session, révocation, fournisseurs d'identité) est dans [Connexion](../fonctionnalites/24-connexion.md) ; les droits dans [Rôles et droits](../fonctionnalites/23-droits.md). Côté écran :

- **`AuthService`** (`core/services/auth.service.ts`) tient l'utilisateur (`currentUser`) et en dérive des signaux de rôle : `isSuperAdmin`, `isRedacteurPrincipal`, `isRedacteur` (rédacteur externe), `isAdminOrganisme`, `isReferent`, `hasGlobalAccess` (= super admin ou rédacteur principal), `canAccessAdmin`, `isImpersonating`. Pour scoper par organisme, testez `!hasGlobalAccess() && isAdminOrganisme()` : `isAdminOrganisme()` est vrai aussi pour le rédacteur principal.
- **Jetons** : gardés dans `localStorage`. `authInterceptor` ajoute le jeton aux seules requêtes vers cette instance (`versCetteInstance()` : jamais vers un service tiers) et, sur un 401, appelle `refreshToken()` puis rejoue la requête. Les rafraîchissements concurrents partagent un seul appel. Seul un refus du serveur (400, 401, 403 : `sessionRefusee()`, dans `auth.service.ts`) clôt la session et renvoie à `/auth/login?returnUrl=…&raison=session-expiree` ; une coupure réseau ou un 5xx ne déconnecte jamais.
- **`SessionEcheanceService`** prévient une fois, 10 minutes avant l'échéance absolue (claim `session_fin` lu par `AuthService.finDeSession()`).
- **Gardes** (`core/guards/auth.guard.ts`) : `authGuard` (connecté), `roleGuard` (rôle minimal dans `data.requiredRole`), `notAdminOgOnlyGuard` (renvoie l'admin organisme et le rédacteur principal vers `/administration/organismes` depuis les pages d'administration qui ne les concernent pas), `connexionLocaleGuard` (inscription et mot de passe oublié, fermés quand la connexion passe par GeoNature ou que le formulaire de mot de passe est masqué), `inscriptionLocaleGuard` (`inscription.guard.ts` : renvoie vers l'inscription externe de l'instance si elle en a une). Dans `features/plans/enjeux/guards/`, `planEditableGuard` renvoie vers la lecture seule un formulaire d'un plan qui n'est pas en brouillon.
- **Impersonation** : `impersonationInterceptor` bloque les écritures quand `environment.allowImpersonationModifications` est faux (build de production) ; `ImpersonationGuardService.isReadOnly` désactive les boutons. Le serveur refuse de son côté (voir [Impersonation](../fonctionnalites/05-impersonnation.md)).
- **CGU** : `CguGateComponent` (`shared/components/cgu-gate/`), monté dans `app.component.html`. Ce n'est pas une `MatDialog`, car `AppComponent` ferme toutes les modales à chaque navigation. Il est chargé en `@defer (on idle)` pour tenir le budget du bundle initial (§ 7).

**Le front masque, le serveur décide.** Un bouton caché n'est pas une protection : chaque écriture est vérifiée par l'API. Pour afficher ou masquer une action, lisez les droits que renvoie le serveur (`peut_gerer`, `peut_exporter`, `peut_voir_suivis`, `peut_saisir_suivis`, `acces_exploration` du détail du plan ; `peut_administrer` de la liste des utilisateurs) plutôt que de recalculer une règle de droits à partir des rôles. Le filet `features/plans/droits-du-plan.spec.ts` le vérifie sur les écrans d'un plan (#896).

**Une saisie ne se perd pas en silence** (#855). Un écran de saisie implémente `AvecSaisieNonEnregistree` (`shared/utils/saisie-non-enregistree.ts`) ; sa route porte `canDeactivate: [saisieNonEnregistreeGuard]` et l'écran appelle `avertirAvantFermeture()` (F5, fermeture de l'onglet). Un changement interne qui recharge la saisie (année, action suivante) passe par `confirmerAbandonSaisie()`. La confirmation est `window.confirm`, jamais une `MatDialog` : `AppComponent` ferme toutes les modales au début de chaque navigation. Écrans protégés aujourd'hui : fiche action, saisie du suivi, ajustement annuel (`features/plans/saisies-protegees.spec.ts`).

## 4. Autres intercepteurs

Ordre dans `app.config.ts` : `loggingInterceptor`, `erreurReseauInterceptor`, `updateInterceptor`, `planDistantInterceptor`, `authInterceptor`, `impersonationInterceptor`, `matomoInterceptor`.

| Intercepteur | Rôle |
|---|---|
| `loggingInterceptor` | relève `X-Correlation-ID` et journalise les erreurs HTTP et les temps de réponse (`LoggingService`, qui reçoit aussi les erreurs non rattrapées de `GlobalErrorHandler`). Ces erreurs restent dans la console du navigateur : rien n'est envoyé au serveur (#863). Une page chargée à la demande introuvable (onglet resté ouvert pendant une mise à jour) affiche « Recharger » au lieu d'échouer en silence |
| `erreurReseauInterceptor` | filet global (#860) : message court en français sur une coupure (statut 0), un 5xx d'**écriture**, un 413 ou un 429 ; l'erreur continue vers l'écran. Pas répété pendant une rafale ; `/api/system/` exclu ; placé avant `updateInterceptor`, il ne voit pas ce que la mise à jour absorbe |
| `updateInterceptor` | pendant une mise à jour lancée par le bouton, ignore les 0 / 502 / 503 / 504 (sauf `/api/system/`) |
| `planDistantInterceptor` | sur `/plans/<instance>:<slug>/…`, réécrit `/api/plans/…` vers `/api/exploration/distant/<ref>/…` : les écrans réels servent un plan d'une autre instance sans le savoir ([Fédération](../fonctionnalites/21-federation.md)) |
| `matomoInterceptor` | déduit les événements de mesure d'audience des réponses réussies (`matomoTrackingFor()`), au lieu de les semer dans les composants |

## 5. Où placer une règle côté écran

Une règle utilisée par plus d'un écran va dans `shared/utils/` (fonction pure, testée par son `.spec.ts`), jamais dans un composant. Quand elle a un pendant côté serveur, les deux se corrigent ensemble.

| Règle | Fichier | Pendant serveur |
|---|---|---|
| budget et temps d'une action : disposition de la saisie, coût salarial calculé ou saisi, totaux prévus et réalisés (`yearBudgetPrev/Real`, `tempsParPoste`, `rhModeFor`, `salaryIsComputed`, `prevAnnees`…) | `shared/utils/operation-budget.ts` | `apps/plans/services_export_finance.py` |
| programmation effective après ajustement annuel (`operationAjustee()`, `ranger()`) | `shared/utils/planification-effective.ts` | `Planification.effectif()` (`apps/plans/planification_annuelle.py`) |
| disposition du formulaire d'ajustement annuel | `features/plans/suivis/planification-annuelle/ajustement-layout.ts` | idem |
| couleur et icône d'un statut (plan, validation, rôle, compte, journal, planification) | `shared/utils/tag-icons.ts` | — |
| libellés de statut et badge de prolongation | `shared/utils/plan-status.utils.ts` | — |
| fin effective d'un plan (prolongation comprise) | `shared/utils/plan-periode.ts` | — |
| dates sans heure, échangées en `AAAA-MM-JJ` (jamais `toISOString()` ni `new Date('AAAA-MM-JJ')`, qui décalent d'un jour selon le fuseau) | `shared/utils/dates.utils.ts` | — |
| import d'un fichier géographique (`.zip` avec `.prj`, refus hors WGS 84) | `shared/utils/geometry-import.utils.ts` | `verifier_wgs84()` (`apps/users/geo_utils.py`) |
| rendu Markdown échappé, sans dépendance | `shared/utils/markdown.utils.ts` | — |
| recherche dans une nomenclature (sans accents, multi-mots, précisions « Comprend : ») | `shared/utils/nomenclature-autocomplete.utils.ts` | — |
| protocoles et habitats d'un suivi partagé entre fiche action et module Inventaires | `shared/utils/suivi-protocoles.utils.ts`, `suivi-habitats.utils.ts` | — |
| état des filtres d'une page (`createFilterSet()`) | `shared/utils/filter-set.ts` | — |
| liste complète d'une API paginée (`toutesLesPages()` : première page, puis les suivantes en parallèle) — jamais une seule « grande page » de 200 à 1 000 éléments, qui tronquait en silence (#840) | `shared/utils/toutes-les-pages.ts` | — |
| seule la dernière demande compte (`DerniereDemande.lancer()` : un changement de filtre annule la requête précédente, une réponse en retard n'écrase plus la plus récente, #861) | `shared/utils/derniere-demande.ts` | — |
| export CSV des tableaux affichés (`;`, BOM UTF-8, formules neutralisées) | `shared/utils/csv-export.ts` | — |
| catalogue des exports d'un plan (page Exports et bouton « Générer ») | `features/plans/exports/plan-exports.catalog.ts` | actions `export-*` de `PlanGestionViewSet` |
| suppression qui emporterait du suivi (409 `porte_du_suivi`) : confirmation puis rejeu (#919), ou refus | `suiviEmporteInterceptor` (`core/interceptors/`), `ouvrirSiSuppressionRefusee()` (`shared/components/modals/suppression-refusee-dialog/`) | `apps/plans/suivi_porte.py` |
| référence d'un plan d'exploration (`referencePlan()`, `instance:slug`) et noms des structures | `core/models/exploration.model.ts` | — |

## 6. Appels à l'API

- **Un service par domaine** dans `core/services/`, avec un préfixe en dur (`private readonly apiUrl = '/api/plans'`). Les URL sont relatives : en développement, le serveur Angular les relaie au backend ; en production, l'Apache du conteneur frontend (`ProxyPass /api/` de `frontend/docker/apache/httpd.conf`).
- **Proxy de développement** : `proxy.conf.json` (`npm start`, backend sur `localhost:8000`) et `proxy.conf.docker.json` (`npm run start:docker`, service `web`). Ils relaient `/api` et `/media` au backend, et `/aide` au service `docs` (site d'aide).
- **`environment.ts` / `environment.prod.ts`** ne portent pas d'adresse d'API : seulement `production` et `allowImpersonationModifications`. Le build de production remplace l'un par l'autre (`fileReplacements` d'`angular.json`).
- **Les décimaux arrivent en chaînes.** DRF sérialise les `DecimalField` en chaînes (`"500.00"`) : `"500.00" + "200.00"` concatène. Convertissez avec `Number()` avant tout calcul ; les fonctions d'`operation-budget.ts` le font déjà.
- **Erreurs (#860)** :
  - toute écriture traite son erreur (callback `error`, ou `catchError` dans la chaîne) : garde `shared/utils/ecritures-sans-erreur.spec.ts`, qui analyse le code ; une méthode qui intercepte elle-même ses erreurs s'y déclare (`NE_LEVENT_JAMAIS`) ;
  - le texte montré vient de `messageErreur(err, repli)` (`shared/utils/erreur-api.ts`) : motif de l'API, sinon message déjà mis en forme par un service (`AdminService.handleError`), sinon le repli traduit — jamais `error.message` d'une `HttpErrorResponse` (« Http failure response… ») ;
  - une recherche (`valueChanges` → `switchMap`) absorbe l'erreur **dans** le `switchMap` (`catchError(() => of([]))`) : sinon le flux s'arrête jusqu'au rechargement ;
  - une liste rechargée à chaque filtre passe par `DerniereDemande` ; en échec, elle ne garde pas les données des filtres précédents (#861) ;
  - dans une page de contenu, l'échec d'une écriture se signale en message court ; `errorMessage` (panneau qui remplace la page) reste réservé au chargement.
- **Cache des enjeux** (`EnjeuService.getPlanEnjeux()`) : clé = provenance (`referenceDistante()` de l'adresse, ou « local ») + numéro du plan — un plan distant n° 42 et le plan local n° 42 ne partagent pas leur cache (#861).
- Le schéma de l'API fait foi pour la forme des réponses (`/api/docs/`, ou les JSON de `documentation/docs/api/`).

## 7. Traductions

Tout texte visible est dans `frontend/src/assets/i18n/fr.json`, la seule langue livrée. Un template utilise `{{ 'cle' | translate }}`, le code `translate.instant('cle')`. Chaque composant standalone qui traduit importe `TranslateModule`. Les clés sont groupées par domaine (`common.*`, `plans.*`, `admin.*`…) ; ajoutez la clé avant de l'utiliser. Règle commune : [CONTRIBUTING.md § 4](../../CONTRIBUTING.md#4-règles-du-code).

## 8. Interface

Couleurs, typographie, boutons, formulaires, tags, graphiques et catalogue des composants partagés : [DESIGN_SYSTEM.md](../guides/DESIGN_SYSTEM.md), à lire avant tout code d'écran. Préférez un composant de `shared/components/` à un équivalent Material.

## 9. Build

| Contrôle | Ce qu'il voit |
|---|---|
| `npx tsc --noEmit` (job `typecheck`) | tout `frontend/` sauf `node_modules`, **specs E2E comprises** : `tsconfig.json` n'a ni `include` ni `files`. Un E2E qui ne compile plus casse la CI |
| `npm run build:prod` (job `build`) | compilation AOT stricte des templates (`strictTemplates`) et budgets : bundle initial 500 kB (avertissement) / 1 Mo (erreur), style d'un composant 20 kB / 48 kB |

Pièges que seul le build de production révèle :

- **Attribut booléen nu** : `<app-form-field required>` passe `""` à un `@Input() required: boolean` et casse le build AOT ; écrivez `[required]="true"`. Ni Jest ni `tsc` ne le voient.
- **Bundle initial** : un composant affiché partout tire ses dépendances dans le bundle initial. Chargez-le en `@defer` (cas de `CguGateComponent`) ou par une route à la demande.

Commandes : [GUIDE_DEVELOPPEUR.md § 2](../GUIDE_DEVELOPPEUR.md#2-commandes-du-quotidien).

## 10. Tests

Jest pour les composants, services et utilitaires (`*.spec.ts` à côté du fichier), Playwright pour les parcours (`frontend/e2e/`) : [TESTING.md](../guides/TESTING.md).
