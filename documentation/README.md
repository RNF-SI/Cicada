# Documentation CICADA

Site de documentation statique construit avec [MkDocs](https://www.mkdocs.org/) et le thème
[Material](https://squidfunk.github.io/mkdocs-material/), habillé aux couleurs de CICADA
(`docs/stylesheets/cicada.css`, valeurs alignées sur `frontend/src/assets/scss/_variables.scss`).

Quatre ensembles, quatre onglets :

| Onglet | Contenu | Source |
|--------|---------|--------|
| **Guide utilisateur** | la notice d'utilisation (contexte, rôles, puis 4 notices : utilisateur, référent de PG, administrateur d'organisme, administrateur d'instance) | reprise **à l'identique** de la notice PDF « Notice mise en page V3 » (texte, tableaux, encadrés, 64 figures) |
| **Administration technique** | installation, infrastructure, mise à jour, référentiels, e-mail, connexion (GeoNature, fournisseurs d'identité), mesure d'audience, hub, champs additionnels | rédigé dans `docs/administration/` : source unique depuis #743, `docs/` du dépôt n'en garde qu'un renvoi |
| **Développement** | création de modules externes Docker et documentation pour développer sur CICADA | rédigé dans `docs/developpement/` |
| **API** | authentification, API publique des métadonnées, référence des endpoints | pages rédigées + schéma OpenAPI généré (`docs/api/openapi.json`) |

## Où est-elle servie ?

Le site est **embarqué dans l'image frontend** (`frontend/Dockerfile`, stage `docs`) et servi par
l'Apache du conteneur sous **`/aide/`**. Chaque instance CICADA l'expose donc à
`https://<instance>/aide/`, sans réglage de vhost : le `ProxyPass /` existant suffit. Le routage
Angular exclut `/aide/` (cf. `frontend/docker/apache/httpd.conf`). Le lien « Aide » de l'en-tête de
l'application y mène.

La version déployée de la documentation est toujours celle de la version déployée de l'application.

## Travailler sur la documentation

```bash
cd documentation
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/mkdocs serve          # http://127.0.0.1:8000, rechargement à chaud
.venv/bin/mkdocs build --strict # ce que fait l'image : un lien cassé fait échouer le build
```

Ou avec la stack Docker de développement : `docker compose up docs` puis http://localhost:8001.

### Ajouter une page

1. Créer le fichier Markdown dans le bon dossier (`docs/utilisateur/notice/`, `docs/referent/`,
   `docs/admin-organisme/`, `docs/admin-instance/`, `docs/administration/`, `docs/developpement/`, `docs/api/`).
2. L'inscrire dans `nav:` de `mkdocs.yml` (l'ordre du menu est celui du fichier).
3. Les captures vont dans `docs/assets/figures/` ; une figure s'écrit :

```markdown
<figure markdown="span">
![Texte alternatif](../assets/figures/fig12.webp){ loading=lazy }
<figcaption>Figure 12 : Page Mes demandes</figcaption>
</figure>
```

Les encadrés « 💡 » de la notice sont des admonitions `!!! tip "Titre"` ; les tableaux à en-tête
vert pâle sont des tableaux Markdown ordinaires (style global).

### Mettre à jour la référence de l'API

Le schéma OpenAPI est généré depuis le code par `drf-spectacular` et **committé** dans
`docs/api/openapi.json` (le site se construit sans Django), puis découpé par domaine dans
`docs/api/openapi/<domaine>.json` par `tools/split_openapi.py` (découpage par préfixe d'URL :
ajouter un motif dans `DOMAINES` pour un nouveau préfixe, sinon il tombe dans `autres.json` et le
script le signale). Chaque page de `docs/api/` embarque le Swagger de son domaine. Après tout
changement d'endpoint :

```bash
scripts/export-openapi.sh
```

Sur une instance, le schéma vivant est servi à `/api/schema/` et Swagger UI à `/api/docs/`,
ouverts sans connexion (#750) : les appels, eux, demandent un jeton (bouton « Authorize »).

## Figures de la notice

Les 64 figures ont été extraites du PDF de la notice à **300 dpi** (résolution native des captures
qu'il embarque), puis encodées en WebP qualité 90 (`fig01.webp` … `fig64.webp`, numérotation de la
notice ; `fig44a.webp` est la première moitié de la planche 44, `structure-plan.webp` le schéma
d'arborescence du § 3.7). Les planches annotées (flèches rouges) sont rendues depuis la page du PDF,
pas depuis l'image brute, pour conserver les annotations. Pour remplacer une capture, garder le même
nom de fichier.
