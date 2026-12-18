# 6.9. Mettre à jour l'application et suivre les sauvegardes

<p class="lead">Où suivre la version et les sauvegardes ?</p>

Ouvrez *Administration › Mise à jour*. La page « **Mise à jour** » réunit, dans le bloc « Version de l'application » :

- la version installée (« Version actuelle : ») ;
- la dernière sauvegarde (« Dernière sauvegarde : »), avec sa date, sa taille, le nombre de sauvegardes conservées sur le serveur et la place qu'elles occupent ensemble sur le disque (un document inchangé d'une sauvegarde à l'autre n'y est stocké qu'une fois) ;
- les alertes sur les sauvegardes et sur les tâches de fond, quand il y en a ;
- la mise à jour disponible, s'il en existe une, ou le message « L'application est à jour ».

Deux autres blocs suivent : l'annonce de la mise à jour aux utilisateurs ([§ 6.9.3](#693-annoncer-la-mise-à-jour)) et la déclaration de votre structure à RNF ([§ 6.9.6](#696-faire-connaître-votre-structure-à-rnf)).

La base, les fichiers déposés (documents des plans, logos) et la configuration sont sauvegardés et vérifiés **chaque nuit** et **avant chaque mise à jour**. Ces sauvegardes restent sur le serveur : leur copie ailleurs relève de l'administrateur du serveur ([§ 7 du guide d'installation](../administration/installation.md#7-sauvegarder-et-restaurer)).

## 6.9.1. Vérifier qu'une nouvelle version existe

L'application est prévenue chaque jour des nouvelles versions publiées. Pour vérifier sans attendre, cliquez sur « **Vérifier les mises à jour** ». La date de la dernière vérification s'affiche à côté (« Dernière vérification »).

Vous n'avez pas besoin d'ouvrir cette page pour le savoir : quand une version plus récente est publiée, chaque super admin reçoit **une seule** notification dans l'application, « **Nouvelle version de CICADA disponible : …** », qui ouvre cette page (sans e-mail, dans l'heure qui suit la vérification). Tant que la mise à jour n'est pas faite, une pastille s'affiche sur l'entrée « **Mise à jour** » du menu d'administration.

Si le serveur de suivi n'a pas pu être interrogé, la page l'indique : la vérification n'a pas abouti, mais l'application fonctionne normalement.

## 6.9.2. Lancer la mise à jour

Quand une version plus récente est publiée, la page affiche « Mise à jour disponible » avec son numéro. En dessous, « **Ce que cette version apporte aux utilisateurs :** » résume ses nouveautés en quelques lignes, rédigées par RNF pour les utilisateurs ; le lien « **Notes détaillées de la version** » ouvre les notes complètes publiées sur GitHub (corrections, changements techniques). Une version sans changement visible affiche « Corrections et améliorations de stabilité. ».

Pendant la sauvegarde et le redémarrage, personne ne peut utiliser CICADA : choisissez un moment creux et annoncez-la d'abord ([§ 6.9.3](#693-annoncer-la-mise-à-jour)).

1. Cliquez sur « **Mettre à jour** ».
2. Confirmez. Le message rappelle que l'application est indisponible quelques minutes, qu'une sauvegarde est faite avant et qu'en cas d'échec la version actuelle est rétablie automatiquement. Si aucune mise à jour n'a été annoncée alors que d'autres personnes ont utilisé CICADA dans le dernier quart d'heure, il le signale, avec leur nombre.
3. Laissez la page ouverte. Elle suit l'avancement : demande en attente de prise en charge par le serveur, téléchargement, sauvegarde de la base, puis redémarrage.
4. Une fois la mise à jour terminée, la page se recharge d'elle-même dans la nouvelle version.

Dès que vous lancez la mise à jour, le bandeau « Mise à jour de CICADA en cours » s'affiche chez tous les utilisateurs, même sans annonce préalable.

Un utilisateur qui avait gardé CICADA ouvert pendant la mise à jour voit ensuite le bandeau « CICADA a été mis à jour » avec le bouton « **Recharger la page** » ; en ouvrant une page, il peut aussi voir le message « **Cette page n'a pas pu s'ouvrir : CICADA vient sans doute d'être mis à jour.** » avec le bouton « **Recharger** » : son onglet travaille encore avec l'ancienne version. Il recharge la page et continue ; rien n'est rechargé à sa place, pour qu'il puisse d'abord enregistrer une saisie en cours.

## 6.9.3. Annoncer la mise à jour

Le bloc « **Annoncer la mise à jour** », sous la version, prévient chaque utilisateur à l'avance. Il indique aussi combien d'autres personnes ont utilisé CICADA ces 15 dernières minutes.

1. Renseignez la « **Date** », l'« **Heure** » et la « **Durée prévue (minutes)** », de 1 à 240.
2. Relisez le « **Message (facultatif)** ». Quand une version plus récente est disponible, il est pré-rempli avec ses nouveautés (« Nouveautés de la version … : » puis le résumé de RNF) : adaptez-le à votre structure, raccourcissez-le ou effacez-le. Il s'affiche dans le bandeau et dans la notification.
3. Laissez cochée « **Envoyer une notification à chaque compte actif** » pour que chacun la trouve dans sa cloche ; cochez en plus « **Envoyer aussi la notification par e-mail** » pour une mise à jour longue ou annoncée plusieurs jours à l'avance.
4. Cliquez sur « **Publier l'annonce** ».

Un bandeau s'affiche alors en haut de toutes les pages, page de connexion comprise, et suit la mise à jour : prévue, en cours dès l'heure annoncée, puis faite quand la nouvelle version répond. Les utilisateurs voient ce qu'ils doivent faire à chaque étape ([§ 3.1.8 de la notice utilisateur](../utilisateur/notice/se-connecter.md#318-pendant-une-mise-à-jour-de-cicada)). Lancer la mise à jour avant l'heure annoncée fait passer le bandeau à « en cours » tout de suite.

Après la mise à jour, chaque utilisateur voit une fois le bandeau « **Quoi de neuf dans la version … ?** », qui mène à la page « **Nouveautés** » ([§ 3.3.5 de la notice utilisateur](../utilisateur/notice/en-tete.md#335-les-nouveautés-de-cicada)), sans que vous ayez rien à faire.

L'annonce s'efface d'elle-même dès que la nouvelle version est en service, quand le serveur a rendu compte d'une mise à jour défaite, ou au plus tard à la fin de la durée prévue.

« **Remplacer l'annonce** » change la date, la durée ou le message. « **Retirer l'annonce** » l'efface ; si elle avait été notifiée et n'avait pas commencé, chacun reçoit une notification d'annulation, sans e-mail.

!!! tip "Faut-il annoncer une mise à jour faite en dehors des heures de travail ?"
    Ce n'est pas indispensable : le bandeau « en cours » s'affiche de toute façon dès que vous lancez la mise à jour. L'annonce sert surtout à laisser le temps d'enregistrer une saisie en cours, et la notification à prévenir ceux qui ne sont pas connectés.

**Ce qui se passe sur le serveur.** Avant d'arrêter l'application, le serveur vérifie qu'il a la place nécessaire et télécharge la nouvelle version. Si l'une de ces étapes échoue, rien n'a changé et l'application continue de tourner. Ensuite seulement, l'application s'arrête, la sauvegarde est faite et vérifiée, et la nouvelle version démarre. Si elle ne démarre pas correctement, **la version précédente est rétablie automatiquement, avec les données d'avant la mise à jour**.

Mettre à jour l'application ne change aucun référentiel : une nouvelle version d'un référentiel se décide à part ([§ 6.10](referentiels.md)).

## 6.9.4. Les alertes de la page

**Sauvegarde en échec ou trop ancienne.** Un encadré rouge s'affiche :

- quand la dernière sauvegarde a échoué : « La dernière sauvegarde a échoué le … », avec sa cause ;
- quand aucune sauvegarde n'a réussi depuis plus de 48 heures : « Aucune sauvegarde n'a réussi depuis … h. ».

L'encadré rappelle la date de la dernière sauvegarde réussie. Transmettez-le à l'administrateur du serveur : la relance d'une sauvegarde et la recherche de la cause se font sur le serveur, et l'encadré indique la commande à lancer.

**Tâches de fond arrêtées.** Un autre encadré rouge signale que le service qui exécute les tâches de fond ne répond plus, ou que le planificateur des tâches est arrêté. Il précise ce qui ne se fait plus tant que ce n'est pas réparé :

- service des tâches de fond arrêté : les e-mails (inscription, mot de passe, validations) ne partent pas, les imports de sites restent en attente et la publication vers l'exploration nationale ne se fait pas ;
- planificateur arrêté : les purges, la publication de nuit vers l'exploration nationale et les relances ne se font plus. Les e-mails, eux, partent toujours.

La réparation se fait elle aussi sur le serveur : l'encadré indique les commandes qui en montrent l'état et la cause.

## 6.9.5. Après un échec

Si la dernière mise à jour s'est mal passée, la page l'affiche en tête, avec la date de la tentative et, le cas échéant, la cause. Trois situations sont possibles :

| La page affiche… | Ce que cela veut dire | Que faire |
|---|---|---|
| « … a été annulée : rien n'a changé. » | La mise à jour s'est arrêtée avant de toucher à l'application (place insuffisante, téléchargement impossible…). L'application tourne dans sa version. | Faites corriger la cause par l'administrateur du serveur, puis relancez la mise à jour. |
| « … a échoué : la version … a été rétablie automatiquement, avec les données d'avant la mise à jour. » | La nouvelle version n'a pas démarré correctement. L'application tourne de nouveau dans sa version précédente. | Signalez la cause. La mise à jour reste proposée : relancez-la une fois la cause corrigée, souvent par une version suivante. |
| « … a échoué et la version … n'a pas pu être rétablie : l'application est arrêtée. » | Le retour à la version précédente n'a pas pu aller au bout. La sauvegarde est intacte. | La page donne la commande à faire lancer sur le serveur (« Pour reprendre, à lancer sur le serveur : »). Transmettez-la à l'administrateur du serveur. |

Si la page n'a aucune nouvelle de la mise à jour depuis 15 minutes, elle l'indique : l'état réel se lit alors sur le serveur.

Une mise à jour peut aussi réussir en signalant un service qui était déjà en panne avant elle : « Mise à jour faite, mais un service qui était déjà en échec avant elle l'est toujours : ». La mise à jour n'est pas défaite. Faites réparer ce service.

Chaque message d'échec propose le lien « Que faire ? Guide d'administration, « Une mise à jour s'est mal passée » ». Il ouvre la partie du guide destinée à l'administrateur du serveur, qui décrit les commandes de reprise, de retour en arrière et de restauration d'une sauvegarde : [Une mise à jour s'est mal passée](../administration/installation.md#maj-mal-passee).

!!! tip "L'administrateur du serveur a fait revenir l'application en arrière : est-ce un échec ?"
    Non. Quand l'administrateur du serveur fait revenir l'instance à la version précédente, la page ne le présente pas comme un échec et propose de nouveau la mise à jour. Ce retour reprend la base d'avant la mise à jour : ce qui a été saisi depuis est perdu, et la commande le rappelle à l'administrateur du serveur avant de le faire ([§ 6 du guide d'installation](../administration/installation.md#6-mettre-à-jour)).

## 6.9.6. Faire connaître votre structure à RNF

RNF, qui maintient CICADA, suit les instances installées : leur version, leur état technique et le nom de l'organisme qui les exploite. Il peut aussi garder une personne à prévenir, si vous l'y autorisez.

Le bloc « **Faire connaître votre structure à RNF** », en bas de la page, indique ce que RNF sait de vous : « RNF ne sait pas quel organisme utilise cette instance. », ou le nom sous lequel il connaît l'instance et, s'il y en a une, la personne à prévenir.

**Le nom de votre organisme.** Il ne désigne pas une personne : le formulaire d'installation le demande à tous, et vous le corrigez ici.

1. Renseignez le « **Nom de votre organisme** » : l'organisme gestionnaire, en toutes lettres plutôt qu'en sigle. N'indiquez pas le nom d'une personne.
2. Cliquez sur « **Enregistrer** ».

**La personne à prévenir.** Elle est facultative, et RNF ne la garde qu'avec votre accord.

1. Cochez « **J'autorise RNF à conserver le nom et l'adresse e-mail d'une personne à prévenir** ».
2. Renseignez la « **Personne à prévenir** » et son « **Adresse e-mail** », pré-remplies avec votre compte. Une adresse de service convient, si elle est relevée.
3. Cliquez sur « **Enregistrer** ».

RNF ne se sert de cette adresse que pour vous joindre au sujet de votre instance, par exemple pour vous prévenir d'une mise à jour de sécurité ou d'un incident. Sans elle, le bloc affiche « Aucune personne à prévenir : RNF ne pourra pas vous écrire en cas de mise à jour de sécurité ou d'incident. »

Pour retirer la personne à prévenir, décochez la case puis cliquez sur « **Enregistrer** » : RNF efface son nom et son adresse, et garde le nom de votre organisme.

Ces informations ne sont transmises qu'à RNF. Elles ne sont pas conservées dans votre instance : la page relit à chaque ouverture ce que RNF connaît.

!!! tip "Un bandeau jaune me demande d'indiquer mon organisme : pourquoi ?"
    Votre instance a été installée avant que le nom de l'organisme soit demandé à tous : RNF ne sait pas qui vous êtes. Le bandeau « RNF ne sait pas quel organisme utilise cette instance de CICADA. » s'affiche sur toutes les pages, pour le super administrateur seulement. Cliquez sur « **Indiquer mon organisme** », renseignez le nom dans ce bloc et enregistrez : le bandeau disparaît aussitôt. « **Plus tard** » le masque jusqu'à votre prochaine session ; il ne bloque rien.

!!! tip "Peut-on retirer le nom de l'organisme ?"
    Pas depuis cette page : il se corrige. Ce nom n'est pas une donnée personnelle. Si vous avez une raison de le faire retirer, écrivez à RNF.

**Quand le bloc n'affiche pas de formulaire.** Deux messages sont possibles :

- « Le service de suivi RNF ne répond pas pour le moment. » : l'application fonctionne normalement. Cliquez sur « **Réessayer** », ou revenez plus tard.
- « Cette instance n'a pas été installée par le paquet CICADA […] » : l'instance n'est pas suivie par RNF, il n'y a rien à déclarer.
