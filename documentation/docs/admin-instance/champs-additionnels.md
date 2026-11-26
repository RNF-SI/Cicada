# 6.8. Ajouter des champs au formulaire du plan (champs additionnels)

<p class="lead">À quoi servent les champs additionnels ?</p>

Certaines informations n'ont de sens que pour votre structure : l'identifiant d'un plan dans votre outil de gestion documentaire, le programme qui finance sa rédaction, la date de son dépôt en préfecture… Plutôt que de les noter dans le commentaire du plan, vous ajoutez vous-même les champs dont vous avez besoin au formulaire du plan de gestion. Aucun développement ni aucune mise à jour ne sont nécessaires.

Ces champs n'existent que sur **votre** instance : une autre structure a les siens, ou n'en a aucun.

<ul class="checklist" markdown>
- Vous pouvez créer autant de champs que vous le souhaitez ;
- Ils s'appliquent à **tous les plans de gestion** de l'instance, et chaque version d'un plan a ses propres valeurs ;
- Ils concernent aujourd'hui le plan de gestion uniquement (pas les sites, les actions ni les documents joints).
</ul>

<p class="lead">Ajouter un champ :</p>

Ouvrez Administration > Paramètres, onglet « Champs additionnels », puis cliquez sur « Ajouter un champ ».

1. **Libellé** : ce que verra la personne qui saisit le plan (par exemple « Identifiant GED »).
2. **Nom technique** : il est proposé automatiquement à partir du libellé (`identifiant_ged`). C'est le nom sous lequel la valeur est enregistrée et servie aux autres outils. Il se compose de lettres minuscules, de chiffres et de tirets bas.
3. **Type** : voir le tableau ci-dessous.
4. **Ordre d'affichage** : les champs s'affichent du plus petit au plus grand. Un nouveau champ est proposé à la suite des autres.
5. **Texte d'aide** (facultatif) : affiché sous le libellé, pour dire quoi saisir.
6. **Réglages** : quatre cases, décrites plus bas.

À l'enregistrement, le champ apparaît aussitôt dans les formulaires.

| Type | Ce que l'on saisit | Exemple |
|------|--------------------|---------|
| Texte | Une ligne de texte (500 caractères au plus) | Un identifiant |
| Texte long | Plusieurs lignes | Une remarque |
| Nombre | Un nombre, entier ou décimal | Un nombre de pages |
| Date | Une date | La date de dépôt en préfecture |
| Oui / non | Oui, non, ou non renseigné | « Plan transmis au financeur » |
| Liste de choix | Une valeur parmi celles que vous proposez | Un programme de financement |
| Lien | Une adresse commençant par `http://` ou `https://` | La fiche du plan dans un autre outil |

Pour une **liste de choix**, vous saisissez les choix proposés : un libellé (affiché) et un code (enregistré, proposé à partir du libellé).

!!! tip "Le nom technique et le type ne se modifient plus"
    Ils se choisissent à la création du champ : les valeurs déjà saisies en dépendent. Tout le reste (libellé, aide, ordre, réglages, choix d'une liste) reste modifiable.

<p class="lead">Les quatre réglages :</p>

| Réglage | Effet | Quand le cocher |
|---------|-------|-----------------|
| **Obligatoire** | Le plan ne s'enregistre pas tant que le champ est vide. | L'information doit exister pour tout plan. |
| **Repris dans une nouvelle version du plan** | La valeur est recopiée quand vous créez une nouvelle version, une évaluation à mi-parcours ou un plan du rang suivant. Cochée par défaut. | À **décocher** pour un identifiant propre à chaque document : la nouvelle version attend alors le sien. |
| **Modifiable sur un plan validé** | Le champ se renseigne aussi une fois le plan validé, sans le repasser en brouillon. | La valeur n'est connue qu'après la validation (identifiant attribué par un autre outil, par exemple). |
| **Servi par l'API publique des plans** | La valeur est lisible par une application tierce, si vous avez ouvert l'API publique des métadonnées (onglet « Fonctionnalités »). | Un autre outil doit récupérer cette information. |

<p class="lead">Où le champ apparaît :</p>

- **À la création d'un plan** (« Créer un plan de gestion ») et **à sa modification** : les champs additionnels s'affichent après la date de l'avis du CSRPN, dans l'ordre que vous leur avez donné ;
- **Sur la page du plan** : les valeurs renseignées s'affichent dans l'en-tête, avec la surface et le statut. Un lien s'ouvre dans un nouvel onglet ;
- **Sur un plan validé** : le formulaire du plan est verrouillé. Si au moins un champ est « modifiable sur un plan validé », le lien **« Renseigner »** de l'en-tête ouvre ces seuls champs. Il est proposé aux référents du plan et aux administrateurs ;
- **Dans une nouvelle version du plan** : seules les valeurs des champs « repris » sont recopiées ;
- **Dans l'API publique des plans** : seuls les champs « servis par l'API publique », sous leur nom technique. Pour une liste, c'est le **code** du choix qui est transmis, pas son libellé.

!!! tip "Ces informations ne quittent pas votre instance"
    Les champs additionnels ne sont **jamais** partagés avec l'exploration des données, ni publiés vers l'exploration nationale. Un utilisateur d'une autre structure qui ouvre l'un de vos plans validés depuis l'exploration ne les voit pas.

<p class="lead">Modifier, désactiver, supprimer :</p>

- **Modifier** : libellé, texte d'aide, ordre, réglages et choix d'une liste. Un choix déjà utilisé par un plan ne se retire pas de la liste ; son libellé, lui, se corrige ;
- **Désactiver** : le champ disparaît des formulaires et de la page des plans, mais **ses valeurs sont conservées**. « Activer » les fait réapparaître ;
- **Supprimer** : proposé uniquement pour un champ qu'aucun plan ne renseigne. La colonne « Plans renseignés » du tableau indique combien de plans portent une valeur.

Un champ rendu obligatoire après coup ne bloque pas les plans existants : il est demandé la prochaine fois que le formulaire du plan est enregistré.

<p class="lead">L'« ID_Doc'Gestion FCEN » :</p>

Ce champ existait auparavant sous la forme d'une option des paramètres (« Afficher le champ ID Doc'Gestion FCEN »). Il est devenu un champ additionnel comme les autres. Sur une instance qui s'en servait, la mise à jour l'a repris **automatiquement, avec ses valeurs** : vous le retrouvez dans l'onglet « Champs additionnels », où il se règle désormais.

Ses réglages sont ceux d'avant : texte libre, propre à chaque version d'un plan, servi par l'API publique. Si l'identifiant n'est attribué qu'une fois le plan validé, cochez « Modifiable sur un plan validé ». Sur une instance qui avait masqué ce champ après l'avoir utilisé, il est repris **désactivé**, ses valeurs étant conservées.
