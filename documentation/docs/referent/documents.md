# 4.11. Les documents du plan

Dans la vue d'ensemble du plan, la section « Documents » liste les fichiers joints au plan : document principal, annexes, cartes, rapports d'étude, mais aussi l'arrêté, l'avis du CSRPN ou la version signée. Chaque document affiche son titre et sa taille ; l'icône « **Télécharger** » l'ouvre ou le télécharge. Tous les utilisateurs qui consultent le plan peuvent télécharger ses documents.

## 4.11.1. Ajouter ou retirer un document

Cliquez sur « **Ajouter un document** ». Dans la fenêtre « Ajouter un document » :

1. Cliquez sur « **Sélectionner un fichier** », ou glissez-déposez le fichier dans le cadre ;
2. Choisissez le « Type de document » : Document principal, Annexe, Carte, Photographie, Rapport d'étude ou Autre ;
3. Renseignez si vous le souhaitez un titre, une description, l'auteur et la date du document ;
4. Cliquez sur « **Envoyer** ».

Pour retirer un document, cliquez sur son icône corbeille « **Supprimer** », puis confirmez.

**Quel que soit le statut du plan.** Contrairement au contenu du plan, les documents s'ajoutent et se retirent aussi sur un plan validé ou terminé : l'arrêté, l'avis ou la version signée arrivent souvent après la validation. Ces gestes sont réservés aux référents du plan et à ses gestionnaires (administrateurs d'organisme, rédacteur général, super administrateur).

## 4.11.2. La taille maximale d'un document

La taille d'un fichier est limitée. La limite est fixée par l'administrateur de l'instance ([§ 6.7](../admin-instance/parametres.md)) et rappelée dans la fenêtre « Ajouter un document » (« Taille maximale : … Mo »). Un fichier plus lourd est refusé avant l'envoi, avec le message « Ce fichier dépasse la taille maximale autorisée sur cette instance ». La même limite vaut pour les documents des enjeux.

## 4.11.3. Les documents d'un enjeu

Un enjeu de patrimoine géologique peut porter ses propres documents : dans le formulaire de l'enjeu, choisissez le type de patrimoine « Documents » ([§ 4.5](enjeux.md)). Le bloc « Documents » propose alors :

- « **Ajouter un fichier** », pour un document numérique (PDF, image…) ;
- « **Ajouter une référence papier** », pour un document qui n'existe que sur papier (titre, cote…). Il porte le tag « Papier ».

Comme le reste de l'enjeu, ces documents ne s'ajoutent et ne se retirent que sur un plan en brouillon.

## 4.11.4. Les documents dans l'exploration des données

Un plan validé s'ouvre en lecture à tous les utilisateurs connectés de l'instance depuis l'exploration des données ([§ 3.8](../utilisateur/notice/exploration.md)) : ses documents, ceux du plan comme ceux de ses enjeux, y sont consultables.

Si votre instance partage ses plans avec l'exploration nationale ([§ 6.7](../admin-instance/parametres.md)), les documents des plans validés deviennent consultables **sans connexion**, par leur lien, depuis les autres structures. Le fichier reste sur votre instance : seule son adresse est publiée.

!!! warning "Un document ne doit pas être diffusé ?"

    Si votre instance partage ses plans, ne le joignez pas à un plan validé : quiconque obtient son lien peut l'ouvrir.
