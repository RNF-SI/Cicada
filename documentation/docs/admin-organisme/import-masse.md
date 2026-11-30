# 5.4. Importer des sites en masse

Pour créer de nombreux sites d'un coup, ouvrez le module « Mes sites » ([§ 3.4](../utilisateur/notice/consulter-sites.md)) et cliquez sur « **Import en masse de sites** ». Ce bouton s'affiche pour les administrateurs d'organisme, les rédacteurs généraux et le super administrateur. Un fichier exemple (« Exemple GeoJSON », « Exemple CSV ») se télécharge à la première étape.

L'assistant compte quatre étapes :

1. **Fichier :** déposer un fichier de sites (GeoJSON ou CSV, 10 Mo et 2 000 lignes au maximum ; seul le GeoJSON contient les contours). Au-delà, découpez le fichier en plusieurs imports ;
2. **Correspondance :** associer les colonnes du fichier aux champs de CICADA ;
3. **Vérification :** prévisualiser les sites, repérer les erreurs et les doublons INPN ;
4. **Résultats :** lancer l'import et consulter le bilan (créés / ignorés).

Deux colonnes facultatives évitent de rattacher tout un import à une seule structure : Organisme gestionnaire (nom ou identifiant de l'organisme) et Référent (e-mail ou identifiant de l'utilisateur). Chaque site est alors rattaché à sa propre structure et à ses propres référents. Plusieurs valeurs se séparent par un point-virgule (« CEN A ; CEN B ») ; le premier organisme cité devient le gestionnaire principal. Une valeur introuvable n'empêche pas l'import : elle est signalée en avertissement à l'étape de vérification, et la ligne est rattachée à votre organisme (et à vous comme référent). Un administrateur d'organisme ne rattache que **son propre organisme** et ses utilisateurs : un autre organisme cité dans le fichier est signalé et n'est pas rattaché. Ce lien se demande ensuite depuis la fiche du site, et c'est cet organisme qui le valide. Le super administrateur et le rédacteur général, eux, rattachent les organismes cités.

Un fichier produit par l'export GeoJSON des sites ([§ 3.4](../utilisateur/notice/consulter-sites.md)), y compris depuis une autre instance CICADA, se réimporte sans retouche : ses colonnes sont reconnues d'office à l'étape de correspondance, le type de site y figure par son code (« RNN ») et les organismes gestionnaires par leur nom, gestionnaire principal en tête. Un site dont le code INPN existe déjà est signalé comme doublon : demandez alors l'accès au site existant ([§ 3.5](../utilisateur/notice/rejoindre-creer-site.md)) plutôt que de le recréer. Les sites importés se gèrent ensuite comme les autres ([§ 5.3](sites.md)).

Au-delà de 50 sites, l'import se poursuit en arrière-plan. S'il est interrompu (redémarrage du serveur, mise à jour), l'étape « Résultats » l'indique avec le nombre de sites déjà traités : vérifiez la liste des sites avant de relancer l'import des lignes restantes.

<figure markdown="span">
![Import en masse de sites - étape de vérification](../assets/figures/fig59.webp){ loading=lazy }
<figcaption>Figure 59 : Import en masse de sites - étape de vérification</figcaption>
</figure>
