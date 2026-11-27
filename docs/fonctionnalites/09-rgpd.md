# 09. RGPD

## En bref

- Un utilisateur demande la suppression de son compte depuis son profil ; **un super admin décide** : désactiver, anonymiser ou rejeter. Rien n'est automatique.
- La demande ne coupe pas l'accès : le compte reste actif jusqu'à la décision, et l'utilisateur peut l'annuler d'ici là.
- L'anonymisation est irréversible : identité, mot de passe, liens de connexion, notifications reçues et traces nominatives de l'historique sont effacés ; le contenu des plans reste.
- Un super admin ne peut pas demander la suppression de son propre compte.
- En connexion GeoNature / UsersHub, CICADA n'agit que sur sa copie du compte.

## Règles

### Demander, annuler

- `POST /api/users/users/request_deletion/` : pose `deletion_requested_at` **sans** désactiver le compte. Refusé au super admin (403), à un compte déjà en demande ou anonymisé (400). Journalisé (`rgpd_request`, visibilité `admin`) et notifié in-app (`system_alert`, medium) aux super admins, aux admins OG de son organisme, aux référents validés de ses sites et aux autres référents de ses plans — chacun une seule fois.
- L'interface fait retaper l'adresse e-mail (sans tenir compte de la casse) avant d'envoyer (`DeleteAccountModalComponent`) ; le serveur ne la redemande pas.
- `POST …/cancel_deletion/` : efface la demande tant qu'elle n'est pas traitée.

### Traiter (super admin)

`GET …/rgpd_requests/` liste les comptes en demande non anonymisés. Trois réponses, chacune refusée sans demande en cours ou sur un compte anonymisé :

| Action | Endpoint | Effet |
|---|---|---|
| Désactiver | `POST …/{id}/deactivate_rgpd/` | `active=False`, données conservées ; notification `account_deactivated`. La demande **reste ouverte** (#897) : le compte reste dans la liste, inactif, et se clôt par l'anonymisation ou le rejet. Réversible depuis *Utilisateurs*. |
| Anonymiser | `POST …/{id}/anonymize_rgpd/` | `Role.anonymize()` (ci-dessous), irréversible ; journalisé `rgpd_anonymized`. |
| Rejeter | `POST …/{id}/reject_rgpd/` | demande effacée, compte inchangé, utilisateur notifié. |

### Ce que l'anonymisation efface

`Role.anonymize()` (`apps/users/models.py`) :

- e-mail (`anonymized_<id>@deleted.local`), nom et prénom neutres, identifiant, description, remarques, champs additionnels du compte, lien UsersHub (`usershub_id_role`) ; mot de passe rendu inutilisable ;
- liens avec les fournisseurs OpenID Connect (`CompteFournisseur`, #690) : aucun ne peut plus rouvrir le compte ;
- `_effacer_traces_nominatives()` : supprime les notifications **reçues** par la personne et remplace son nom et son e-mail par « Utilisateur anonymisé » dans l'historique d'activité et dans le texte des autres notifications ;
- pose `is_anonymized`, `anonymized_at`, `active=False`.

Le compte n'est pas supprimé : il reste référent ou membre de ses plans et sites, et l'historique des validations est gardé, sous le nom neutre.

### Modes de connexion

- **GeoNature / UsersHub** (#689) : le compte de connexion vit dans UsersHub. Désactiver ou anonymiser dans CICADA n'agit que sur la copie locale ; pour fermer tout accès, le retirer aussi de UsersHub. Un compte retiré de UsersHub est refusé dès le rafraîchissement de sa session ([24](24-connexion.md)).
- **OpenID Connect** : un compte anonymisé ou désactivé est refusé au retour du fournisseur.
- `GET /api/users/users/auth_provider/` renvoie le mode de connexion en service (`local` ou `geonature`), lu par `reglages.actuels()` : la page RGPD affiche en mode `geonature` le rappel « copie locale » ci-dessus, et les trois réponses restent offertes. L'ancienne branche `AUTH_PROVIDER=keycloak` (page en lecture seule, gestes refusés) est retirée (#890) : cette valeur n'a jamais été un mode, le démarrage la signale (`authentication.W001`).

### Restes de l'ancien traitement automatique

`Role.request_deletion()` (qui désactive) et `Role.can_be_anonymized()` (délai de grâce de 30 jours) datent d'un traitement automatique abandonné : les vues ne les appellent pas, et la tâche `process_deletion_requests` n'est plus planifiée. Le profil affiche encore un compte à rebours de 30 jours (`getDaysUntilDeletion()`) que le texte actuel n'utilise pas.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/users/models.py` (`Role`) | `deletion_requested_at`, `is_anonymized`, `anonymized_at` ; `anonymize()`, `_effacer_traces_nominatives()` |
| `backend/apps/users/viewsets.py` (`RoleViewSet`) | `request_deletion`, `cancel_deletion`, `rgpd_requests`, `deactivate_rgpd`, `anonymize_rgpd`, `reject_rgpd`, `auth_provider` |
| `frontend/src/app/features/profile/` | section RGPD du profil (clés `profile.rgpd.*`) |
| `frontend/src/app/shared/components/modals/delete-account-modal/` | confirmation par l'e-mail |
| `frontend/src/app/features/admin/admin-rgpd/` | *Administration › RGPD* (clés `admin.rgpd.*`) |

## Tests

- `backend/tests/integration/test_api_users.py` : `TestUsersRGPDDeletion`, `TestUsersRGPDModelMethods`, `TestUsersRGPDNotifications`, `TestUsersRGPDAdminEndpoints` (`pytest tests/integration/test_api_users.py -k RGPD`)
- `backend/tests/apps/notifications/test_tasks.py` (`process_deletion_requests`)
- `frontend/src/app/shared/components/modals/delete-account-modal/delete-account-modal.component.spec.ts`

## Page d'aide liée

[Traiter les demandes RGPD (notice administrateur d'instance § 6.6)](../../documentation/docs/admin-instance/rgpd.md)

---

← [Pages d'administration](08-administration.md) | [Index](../FONCTIONNALITES.md) | [Configuration de l'instance](11-configuration.md) →
