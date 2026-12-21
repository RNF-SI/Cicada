# 07. Sites

## En bref

- Un site est un espace protégé (`Site`, `referentiels.t_espace_protege`) avec sa géométrie PostGIS, ses organismes gestionnaires (`CorOgSite`, un principal) et ses utilisateurs (`CorRoleSite` : membre, référent, conservateur).
- On voit un site si l'on y est lié ou si son organisme le gère ; super admin et rédacteur principal voient tout.
- On le gère (modifier, gérer ses utilisateurs, inviter un organisme) comme référent **validé** du site, admin d'un organisme gestionnaire ou super admin (`can_manage_site()`).
- Toute création passe par une demande `site_creation` : le site naît inactif et s'active à l'approbation, d'office si le créateur peut valider.
- Le code INPN est unique : un doublon exact bloque la création, un nom proche n'est qu'une suggestion.
- Un site qui a cessé d'exister **s'archive** (date de fin, motif facultatif) au lieu d'être supprimé : il garde sa fiche et ses plans, mais sort de la liste et des sélecteurs (#961).
- Géométries en WGS 84, jamais reprojetées par le serveur (#687).

## Règles

### Visibilité

`Role.accessible_site_ids()` (`apps/users/models.py`) fait foi : accès direct (`CorRoleSite`) ou par l'organisme (`CorOgSite`) ; `None` = tous pour le super admin et le rédacteur principal. Être membre d'un plan qui couvre un site n'ouvre **pas** le site : la page du plan l'affiche verrouillé, avec « Se lier au site ».

La page `/sites` (`sites-list.component`) affiche carte et liste. Admin OG et super admin y ont un sélecteur de portée (`ViewScopeToggleComponent`, réutilisable) : mes sites (`CorRoleSite`), mon organisme (`CorOgSite`), tous (super admin). Elle liste aussi les demandes de création en attente de l'utilisateur.

### Gérer un site

`can_manage_site(site)` : super admin, référent du site avec `referent_valid`, ou admin OG d'un organisme gestionnaire. La modification passe aussi pour le créateur d'un site encore en attente de validation (#440, vérifié dans `get_object`).

- **Utilisateurs** : modale unifiée `ManageSiteUsersModalComponent`. On n'y ajoute que des utilisateurs des organismes **déjà liés** au site ; pour un autre, inviter d'abord son organisme.
- **Inviter un organisme** (`invite_organisme`) ou **un utilisateur** (`invite_user`) : action **directe**, sans demande (les types `invite_*` sont obsolètes) ; crée un `CorOgSite` non principal ou un `CorRoleSite` et prévient les admins OG des deux organismes, les référents du site et les super admins (`notify_site_invitation_done()`).
- **Organisme principal** : `set_principal_organisme` (super admin).
- **Rattachement par le fournisseur d'identité** : un fournisseur réglé pour cela rattache un compte, une seule fois, aux sites qu'il transmet à la connexion (membre ou référent validé), sans demande ni validation : voir [24. Connexion](24-connexion.md).

Créer un plan sur un site est ouvert à tout utilisateur rattaché au site, référent ou simple membre : règle dans [23. Rôles et droits](23-droits.md).

### Demandes liées aux sites

Validateurs et effets de chaque type : [03. Validations](03-validations.md). Côté site :

- **Rechercher** (`search_all`, 2 caractères au moins) parmi tous les sites actifs, rangés en « de mon organisme » et « d'autres organismes » (`FindOrCreateSiteModalComponent`).
- **Accès** (`request_access` → `site_access`, option « comme référent ») ; refusé si une demande est en attente ou l'accès déjà acquis ; approuvé d'office pour un super admin, un rédacteur principal ou un admin d'un organisme gestionnaire (`try_auto_approve()`).
- **Lien à son organisme** (`request_org_link` → `site_org_link`) pour un site d'un autre organisme : c'est l'admin de l'organisme **du demandeur** qui valide, car c'est lui qui engage son organisme. « Lier et demander l'accès » envoie **deux** demandes, `site_org_link` et `site_access`, chacune tolérant un 409 « déjà en attente ». La justification est exigée par l'interface, facultative pour l'API.
- **Devenir référent** (`request_referent` → `referent_validation`) : il faut déjà être lié au site sans en être référent.

### Créer un site

`SiteViewSet.create` enregistre le site **inactif** et une demande `site_creation` (avec `request_as_referent`, coché par défaut). Si le créateur figure parmi les validateurs (admin OG de son organisme, super admin), `approve_site_creation()` passe aussitôt, sans le notifier. Sinon les validateurs sont prévenus et le site apparaît dans « Sites en attente de validation ».

À l'approbation : site activé, créateur lié en référent ou simple utilisateur (le validateur peut refuser le statut de référent, `override_referent`), organisme du créateur lié — principal s'il n'y en avait pas. Au rejet, comme à l'annulation (#467), le site encore inactif est supprimé avec sa demande (`reject_request()`), sauf s'il porte déjà des données (plan, action ou responsabilité liés, `_site_refuse_supprimable()`) : il reste alors inactif et les plans rattachés sont signalés ([02](02-notifications.md)). La notification du demandeur et le journal d'activité gardent la trace du refus.

### Doublons

`GET /api/users/sites/check_duplicates/?nom_site=&id_inpn=` (`check_duplicates`), appelé par `SiteFormModalComponent` après 500 ms de saisie :

- `exact_inpn_match` : même `id_inpn` (unique en base) → **bloquant**, le bouton « Créer » est désactivé ; l'utilisateur choisit une action sur le site existant ;
- `similar_names` : noms qui contiennent la saisie (3 caractères au moins, `icontains`) → suggestions, que « Ignorer les suggestions » masque jusqu'à la prochaine saisie.

Selon le site existant, l'interface propose « Demander l'accès » (site de mon organisme), « Lier mon organisme et demander l'accès » ou « Lier mon organisme uniquement » (autre organisme), ou affiche « Accès actif ». Import en masse : [15](15-import-masse.md).

### Géométries (#687)

- Stockées en **EPSG:4326 (WGS 84)**, métropole et outre-mer ; cartes Leaflet sur fond Web Mercator, sans affichage Lambert-93 ; API en GeoJSON.
- **Le backend ne reprojette jamais** : il étiquette en 4326 ce qu'il reçoit. `verifier_wgs84()` (`apps/users/geo_utils.py`) refuse toute coordonnée hors ±180 / ±90 — géométrie d'un site (`normalize_to_multipolygon`), point de référence, emprises prévue et réalisée d'une action (`GeoJSONGeometryField`).
- Côté carte (`leaflet-map-edit`), un shapefile arrive en `.zip` avec son `.prj` : `shpjs` reprojette d'après lui (UTM outre-mer compris). Un `.shp` seul n'est pas accepté ; un `.zip` sans `.prj` ou un GeoJSON hors WGS 84 sont refusés avec un message dédié (`shared/utils/geometry-import.utils.ts`).

### Archiver un site (#961)

Un site dont le classement est échu ou la convention terminée garde ses plans : on l'archive, on ne le supprime pas. L'état tient à deux champs de `Site`, `date_fin` (renseignée = archivé, `est_archive`) et `motif_fin`. Il est **distinct de `active`**, qui dit seulement que la création du site n'est pas encore validée ; un site inactif ne s'archive pas (400 `site_en_attente`).

- **Geste** : `POST /sites/{slug}/archiver/` (`date_fin` obligatoire, jamais dans le futur ; `motif` facultatif) et `POST /sites/{slug}/desarchiver/`, réservés à qui gère le site (`can_manage_site()`, 403 sinon). Les deux champs sont en lecture seule partout ailleurs : modifier la fiche ne touche pas à l'archivage. Chaque geste est tracé au journal du site (`status_change`).
- **Ce qui ne change pas** : fiche, utilisateurs, organismes, plans. Les plans du site restent modifiables comme avant, nouvelles versions comprises ; un plan qui porte déjà le site le garde quand on enregistre sa fiche.
- **Masqué par défaut** : `GET /sites/` et `geojson_list` écartent les sites archivés sans `?archives=1`. Les sélecteurs de site (création et fiche d'un plan, rattachement) lisent cette liste : ils ne les proposent donc plus. « Mes sites » et *Administration › Sites* demandent les archivés et les montrent par la case « Afficher les sites archivés ». La liste des plans, la duplication et le filtre des inventaires les demandent aussi : ils s'en servent pour ranger ou filtrer, pas pour choisir un site.
- **Plus de nouveau plan** : `refuser_sites_archives()` (`apps/plans/serializers.py`) refuse un site archivé **ajouté** à un plan (création, fiche du plan), comme `assign_site`, l'assignation en masse et la demande de lien plan-site (400 `site_archive`). `available_for_assignment` ne le propose plus à un organisme.
- **Mention** : la date voyage avec le site — `archive` / `date_fin` dans les serializers de site, `archive_depuis` dans les sites d'un plan (liste et détail), dans le bandeau de l'exploration (`SiteResumeSerializer`) et dans la fiche publique (`FicheSite`). Le hub reçoit ces sites tels quels : la mention y vieillit jusqu'à la publication suivante.
- **Écran** : bouton « Archiver le site » de la fiche (`SiteArchiveDialogComponent`), « Annuler l'archivage » après confirmation, bandeau avec le motif ; mise en forme de la date dans `shared/utils/site-archive.ts`.

### Suppression

Physique (cascade sur `CorRoleSite`, `CorOgSite`, `CorSitePg`), d'où un garde-fou, `_suppression_du_site_refusee()` : hors super admin, un site relié à un plan validé ou archivé, ou géré aussi par un autre organisme, ne se supprime pas (**409 `site_utilise`**). Le rédacteur principal ne supprime aucun site (403). Les plans liés perdent le lien sans être supprimés ; un plan resté sans site apparaît dans *Administration › Orphelins* ([08](08-administration.md)). Référents et admins OG sont prévenus (`notify_site_deleted()`).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/users/models.py` | `Site`, `CorRoleSite`, `CorOgSite` ; `can_manage_site()`, `accessible_site_ids()` |
| `backend/apps/users/viewsets_org_sites.py` (`SiteViewSet`) | `/api/users/sites/` (par slug) : création, suppression, `check_duplicates`, `search_all`, `request_*`, `invite_*`, `assign_user`, `geojson`, `export_geojson`, import en masse |
| `backend/apps/users/geo_utils.py` | `verifier_wgs84()`, `normalize_to_multipolygon()` |
| `backend/apps/notifications/services.py` | `approve_site_creation()`, `approve_site_access()`, `notify_site_invitation_done()` |
| `frontend/src/app/features/sites/` | `/sites` et `/sites/:slug` |
| `frontend/src/app/shared/components/modals/` | `find-or-create-site-modal`, `site-form-modal`, `manage-site-users-modal`, `link-site-organisme-modal` |
| `frontend/src/app/shared/components/modals/site-archive-dialog/` | fenêtre « Archiver le site » (#961) |
| `frontend/src/app/shared/components/view-scope-toggle/` | sélecteur de portée |
| `frontend/src/app/shared/utils/geometry-import.utils.ts` | contrôle des fichiers de géométrie |

## Tests

- `backend/tests/integration/test_site_duplicates.py` (unicité INPN, `check_duplicates`)
- `backend/tests/integration/test_api_org_sites.py`, `test_api_site_org_unlink.py`, `test_export_sites.py`
- `backend/tests/apps/users/test_geo_utils.py` (#687)
- `backend/tests/apps/users/test_site_archive_961.py` (archivage : droits, liste, plans, exploration)
- E2E : `frontend/e2e/tests/admin/sites-*.spec.ts`, `features/duplicate-detection.spec.ts`

## Page d'aide liée

[Rejoindre ou créer un site (notice utilisateur § 3.5)](../../documentation/docs/utilisateur/notice/rejoindre-creer-site.md) · [Consulter les sites](../../documentation/docs/utilisateur/notice/consulter-sites.md) · [Gérer les sites (notice administrateur d'organisme § 5.3)](../../documentation/docs/admin-organisme/sites.md) · endpoints : [API › Organismes et sites](../../documentation/docs/api/organismes-sites.md)

---

← [Modules](06-modules.md) | [Index](../FONCTIONNALITES.md) | [Pages d'administration](08-administration.md) →
