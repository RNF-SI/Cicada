# 6.5. Consulter les journaux d'erreurs et du serveur

<p class="lead">À quoi servent les journaux ?</p>

Quand un utilisateur signale qu'un écran ne répond pas ou qu'un enregistrement échoue, les journaux disent ce qui s'est passé. Deux pages, réservées au super administrateur, les présentent :

- « **Logs erreurs** » : les erreurs de l'application, une par ligne, à consulter et à acquitter ;
- « **Logs serveur** » : les journaux complets de l'application, à lire ou à télécharger pour l'administrateur du serveur ou pour le support.

## 6.5.1. Les erreurs de l'application

La page « **Logs d'erreurs** » liste les incidents techniques relevés par l'application, y compris dans ses tâches de fond. Une pastille à côté de « Logs erreurs », dans le menu, indique le nombre d'erreurs non acquittées.

Pour chaque erreur, le tableau affiche son niveau, son message, le chemin de la page ou de la requête concernée, l'utilisateur, l'« ID Corrélation », la date et son statut (« Acquitté » ou « Non acquitté »).

**Filtrer** :

- « Niveau » : « Avertissement », « Erreur » ou « Critique » ;
- « Statut » : erreurs acquittées ou non ;
- la recherche, par message, identifiant de corrélation ou chemin.

**Consulter** : cliquez sur une ligne, ou sur l'icône « Voir le détail ». La fenêtre « Détail de l'erreur » donne le message complet, les informations de la requête, l'exception et le contexte additionnel.

**Acquitter** : une fois l'erreur comprise ou traitée, cliquez sur « **Acquitter** » en face d'elle. « **Tout acquitter** » acquitte d'un coup toutes les erreurs non acquittées qui correspondent aux filtres en cours. Acquitter ne supprime rien : l'erreur reste consultable avec le filtre « Statut ».

!!! tip "À quoi sert l'identifiant de corrélation ?"
    Chaque requête reçoit un identifiant unique, repris dans toutes les lignes de journal qu'elle produit. Transmis à l'administrateur du serveur ou au support, il permet de retrouver tout ce qui s'est passé lors de cette requête.

## 6.5.2. Les journaux du serveur

La page « **Logs serveur** » affiche le contenu des fichiers de journaux de l'application : le journal général, celui des erreurs et celui de l'audit, qui consigne les modifications faites par les utilisateurs et les connexions. L'emplacement des fichiers sur le serveur est indiqué sur la page (« Emplacement : »).

1. Choisissez le « **Fichier** » à lire.
2. Filtrez si besoin par « **Niveau** » (erreurs, avertissements, informations) et choisissez le nombre de « **Lignes** » affichées, en partant des plus récentes. Quand le fichier est plus long, la page l'indique.
3. « **Rafraîchir** » relit le fichier ; « **Télécharger** » l'enregistre sur votre poste, par exemple pour le joindre à un signalement.

Les journaux du serveur sont aussi consultables directement sur le serveur par son administrateur, même quand l'application ne répond plus.
