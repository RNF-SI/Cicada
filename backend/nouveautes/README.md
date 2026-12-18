# Nouveautés, pour les utilisateurs (#974)

Un fichier par version, `X.Y.Z.md`, rédigé à la main **avant le tag** : ce que
la version change pour ceux qui utilisent CICADA.

Il est lu par :

- la page « Nouveautés » et le bandeau « Quoi de neuf » de l'application, une
  fois la version installée (livré dans l'image) ;
- la page *Administration › Mise à jour* des instances **avant** l'installation :
  l'API de suivi le lit dans son clone du dépôt et le transmet au heartbeat. Il
  pré-remplit le message de l'annonce de mise à jour, que le super
  administrateur relit et adapte ;
- `scripts/notes-de-version.py`, qui le place en tête des notes de la release.

## Comment l'écrire

- Quelques lignes à puces (`- …`), **800 caractères au plus** (contrôlé par
  `tests/apps/system/test_nouveautes_974.py`).
- Vouvoiement, libellés exacts de l'écran entre « », une phrase par nouveauté.
- Ni numéro d'issue, ni vocabulaire technique ; rien de ce qui ne change rien
  pour l'utilisateur (dépendances, sécurité interne, CI, documentation).
- Une version sans changement visible n'a pas de fichier : l'écran affiche
  « Corrections et améliorations de stabilité ».

Procédure de release : `documentation/docs/administration/releases.md`.
