# Diffuséo Ads v58

Version prête à déployer sur Shopify : application publique multi-boutiques, connexion automatique des cinq régies (Meta, Google Ads, TikTok Ads, Microsoft Ads, Pinterest Ads) et jetons conservés chiffrés côté serveur.

## Démarrage rapide

0. Installez les outils : double-cliquez sur `Installer-Outils-Windows.bat` (ou `./installer-outils.sh` sous macOS/Linux). Il installe ou vérifie Python 3.9+, Node.js 22.12+, Git 2.28+ et Shopify CLI, puis propose eSpeak NG. Ajoutez `--avec-fly` pour installer flyctl. `python outils.py` affiche l’état sans rien installer.
1. Créez l'application dans le Dev Dashboard Shopify (ou `shopify app init`) et notez la clé et le secret client.
2. Lancez `python setup_connections.py` (ou Configurer-Connexions-Windows.bat). L'assistant génère la clé de chiffrement, copie chaque URL de retour dans le presse-papiers, ouvre la console de la régie, importe le fichier JSON Google, écrit le fichier `.env` puis teste les identifiants auprès des régies.
   Vérifiez à tout moment avec `python diagnostic_connexions.py` (ou Diagnostic-Connexions-Windows.bat).
3. Déployez le serveur sur une adresse HTTPS dédiée (voir Déploiement) et renseignez cette origine dans `APP_URL`.
4. Lancez `npm ci` puis `npm run deploy` depuis ce dossier pour vérifier le serveur et publier la configuration et les extensions.
5. Installez l'application sur une boutique de développement, ouvrez Comptes publicitaires et cliquez sur Tout connecter.

En local sans Shopify : `pip install -r requirements.txt`, `python server.py`, puis http://127.0.0.1:8765/ (mode autonome, boutique « local »).


## Audience de la boutique (v53)

La section Audience indique, par période (24 h, 7, 30 ou 90 jours) :

- la provenance des visiteurs (publicité, réseau social, recherche, e-mail, site référent, accès direct, avec la campagne UTM), leur pays et leur ville ;
- l'heure et le jour des visites, l'appareil, la page d'arrivée et le temps passé ;
- les pages, collections et fiches produits consultées, les recherches ;
- les produits ajoutés au panier, les paniers abandonnés (articles, valeur, étape, provenance), les produits achetés et le chiffre d'affaires ;
- les mentions J'aime par produit et les abonnements (newsletter, compte client, SMS).
- l'évolution des visiteurs jour par jour (heure par heure sur 24 h) comparée à la période précédente de même durée, avec la variation en % des visiteurs, visites et commandes (v54).

### Alerte de baisse des visiteurs (v55)

Quand les visiteurs baissent d'au moins 20 % par rapport à la période précédente, un bandeau rouge apparaît en haut de la section Audience et une pastille (ex. −32 %) s'affiche à côté du lien Audience dans l'en-tête. Le bandeau indique le nombre de visiteurs perdus et les trois provenances qui ont le plus baissé (ex. Google 6 → 0). Il peut être masqué ; il réapparaît si la baisse change ou à la période suivante.

Pour éviter les fausses alertes, aucune alerte n'est émise si la période précédente compte moins de ALERT_MIN_VISITORS visiteurs ou si elle est incomplète (conservation des données). L'alerte est calculée à chaque ouverture et actualisée toutes les minutes tant que l'application est ouverte. En mode démonstration, le bouton Simuler une baisse d'audience permet de la tester.

| Variable | Rôle | Défaut |
| --- | --- | --- |
| ALERT_VISITOR_DROP_PERCENT | Baisse (en %) qui déclenche l'alerte | 20 |
| ALERT_MIN_VISITORS | Visiteurs minimum sur la période précédente | 10 |

La période actuelle couvre les N derniers jours calendaires jusqu'à maintenant ; la période précédente couvre les N jours d'avant, arrêtée à la même heure, pour comparer à durée égale. Sur 90 jours, la comparaison est signalée incomplète si la conservation (ANALYTICS_RETENTION_DAYS) est plus courte que 180 jours.

### Mise en route

1. `npm ci` puis `npm run deploy` publie le pixel web (`extensions/diffuseo-pixel`) et l'extension de thème (`extensions/diffuseo-theme`). Les scopes `write_pixels` et `read_customer_events` sont ajoutés automatiquement à SHOPIFY_SCOPES.
2. Rouvrez l'application dans l'admin et acceptez les nouvelles autorisations. Le pixel s'installe tout seul à l'ouverture de la section Audience (bouton Installer le suivi en secours).
3. Cliquez sur Activer le bouton J'aime et le temps passé : l'éditeur de thème s'ouvre sur l'intégration Diffuséo. Enregistrez, puis ajoutez le bloc Bouton J'aime à la fiche produit.

Le pixel respecte le consentement du visiteur (catégorie analytics de l'API Customer Privacy). Aucune adresse IP, aucun nom ni e-mail n'est conservé : l'identifiant visiteur est haché par boutique, et l'IP sert uniquement à déduire pays et ville au moment de la réception. Les données sont supprimées après ANALYTICS_RETENTION_DAYS jours, à la désinstallation et sur shop/redact.

Un thème peut signaler d'autres abonnements : `Shopify.analytics.publish('diffuseo:subscribe', {kind: 'newsletter'})` (newsletter, compte, sms, autre).

### Géolocalisation

Pays et ville proviennent d'abord des en-têtes du proxy (Cloudflare CF-IPCountry / CF-IPCity, Vercel, CloudFront ou GEOIP_COUNTRY_HEADER / GEOIP_CITY_HEADER), sinon de la base gratuite DB-IP City Lite téléchargée automatiquement chaque mois dans DATA_DIR (licence CC BY 4.0 : la mention « IP Geolocation by DB-IP » est affichée sous les statistiques).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| CART_ABANDON_MINUTES | Inactivité avant qu'un panier soit compté abandonné | 60 |
| ANALYTICS_RETENTION_DAYS | Conservation des visites | 90 |
| GEOIP_AUTO_DOWNLOAD | Télécharger la base DB-IP (0 pour désactiver) | 1 |
| GEOIP_DB | Chemin d'une autre base .mmdb (ex. MaxMind GeoLite2-City) | DATA_DIR/geoip-city.mmdb |
| TRUST_PROXY | Lire l'IP réelle dans X-Forwarded-For / CF-Connecting-IP | auto sur Render et Fly |

### Limites

- Le temps passé est mesuré précisément quand l'intégration de thème est activée ; sinon il est estimé entre la première et la dernière page de la visite.
- Les mentions J'aime sont celles du bouton de la boutique. Les J'aime et abonnés des pages Facebook, Instagram ou TikTok restent dans Suivi des campagnes (simulés tant que les régies ne sont pas branchées en lecture).
- Les visiteurs qui refusent les cookies d'analyse ne sont pas comptés.
- En local, Charger des visites de démonstration remplit le tableau avec des données fictives.

## Connexion automatique des régies

Le bouton Tout connecter enchaîne les autorisations de chaque régie configurée dans une seule fenêtre. Les pages de consentement s'ouvrent hors de l'iframe Shopify, puis la fenêtre se ferme et l'interface s'actualise. Chaque régie peut aussi être connectée, actualisée, reconnectée ou déconnectée séparément.

- Le compte publicitaire est sélectionné automatiquement s'il est unique, sinon un menu permet de le choisir.
- Les jetons sont stockés par boutique dans SQLite, chiffrés (Fernet). Ils sont renouvelés automatiquement en arrière-plan : refresh token pour Google, Microsoft et Pinterest, jeton longue durée prolongé pour Meta. Le jeton annonceur TikTok n'expire pas.
- Microsoft Ads liste désormais les comptes (Customer Management v13) avec MICROSOFT_DEVELOPER_TOKEN.
- Telegram Ads reste en publication manuelle : la régie n'offre pas de connexion OAuth publique.
- Les listes de comptes Meta et Pinterest sont lues sur toutes les pages (plus de 100 comptes).

## Outils de connexion automatique (v52)

| Outil | Ce qu'il automatise |
| --- | --- |
| `diagnostic_connexions.py` / Diagnostic-Connexions-Windows.bat | Teste sans navigateur chaque régie : paramètres, adresse publique HTTPS, ID client et secret (Meta, Google, TikTok, Pinterest), URL de retour (Google), accès aux comptes si déjà connecté. Options `--regie`, `--boutique`, `--json`. Code de sortie 0 si tout est prêt, 2 sinon. |
| Bouton « Tester la configuration » | Même diagnostic depuis l'interface. Il s'exécute tout seul à l'ouverture si une régie n'est pas connectée, et après un échec de connexion pour en donner la cause et la correction. |
| Surveillance des connexions | Toutes les six heures, le serveur renouvelle les jetons, relit les comptes et détecte un accès révoqué (Meta code 190, HTTP 401, jeton TikTok invalide). La régie passe alors en « Reconnexion requise » et le bouton devient « Tout reconnecter ». Une panne temporaire de la régie ne déconnecte pas le marchand. |
| `setup_connections.py` | Clé APP_ENCRYPTION_KEY générée, URL de retour copiée, console ouverte, import de `client_secret_….json` (`--fichier-google`), test automatique, envoi vers Fly.io (`fly secrets import`). Options `--sans-navigateur`, `--sans-test`. |
| `verifier_soumission.py --en-ligne` | Ajoute le test en ligne des identifiants aux contrôles avant soumission. |
| API | `GET /api/connections/diagnostic` (résultat mis en cache cinq minutes), `POST` pour forcer un nouveau test, `POST /api/connections/verify` pour vérifier immédiatement les connexions de la boutique. |

Langues : la section Comptes publicitaires, les résultats du diagnostic et la fenêtre de retour après autorisation sont traduits en français, anglais, italien, allemand, portugais et russe (fichier `translations_connexions.json`, langue choisie dans le sélecteur de l'interface). Le serveur renvoie chaque message avec son modèle (`detail_t`, `fix_t`, `params`) pour que l'interface l'affiche dans la langue du marchand. Les outils en ligne de commande restent en français.

Ce qui reste non vérifiable automatiquement : le secret Microsoft (Azure ne le contrôle qu'à la première connexion), les URL de retour Meta, TikTok, Microsoft et Pinterest, et les jetons développeur Google et Microsoft avant la première connexion. Le diagnostic l'indique par « Non vérifiable » et l'adresse exacte à enregistrer. Aucune régie ne permet de créer l'application développeur par API : cette étape reste manuelle.

| Régie | URL de retour à déclarer (APP_URL + chemin) | Variables `.env` |
| --- | --- | --- |
| Meta | /meta/callback | META_CLIENT_ID, META_APP_SECRET (ads_read, ads_management, pages_show_list, pages_read_engagement) |
| Google Ads | /connect/google/callback | GOOGLE_CLIENT_ID, GOOGLE_APP_SECRET, GOOGLE_DEVELOPER_TOKEN |
| TikTok Ads | /connect/tiktok/callback | TIKTOK_CLIENT_ID, TIKTOK_APP_SECRET, TIKTOK_AUTHORIZATION_URL (facultatif) |
| Microsoft Ads | /connect/microsoft/callback | MICROSOFT_CLIENT_ID, MICROSOFT_APP_SECRET, MICROSOFT_DEVELOPER_TOKEN, MICROSOFT_TENANT |
| Pinterest Ads | /connect/pinterest/callback | PINTEREST_CLIENT_ID, PINTEREST_APP_SECRET |

Voir `.env.example` pour la liste complète. Ne versionnez jamais `.env`.

## Shopify

- Jetons de session App Bridge vérifiés pour chaque requête, boutique déduite du jeton (multi-boutiques). SHOPIFY_ALLOWED_SHOPS limite facultativement les boutiques autorisées pendant les tests.
- Échange de jeton en accès hors ligne expirant (`expiring=1`), stocké chiffré et renouvelé par refresh token, comme l'exige Shopify pour les applications publiques.
- Webhooks : `app/uninstalled` et `shop/redact` suppriment les données de la boutique ; `customers/data_request` et `customers/redact` sont accusés (aucune donnée client stockée). HMAC vérifié, 401 si invalide.
- `shopify.app.toml` est généré par le vérificateur (installation gérée par Shopify, scopes read_products, version d'API 2026-10).

## Déploiement

Voir [DEPLOIEMENT-SHOPIFY.md](DEPLOIEMENT-SHOPIFY.md) pour la mise en ligne de Diffuséo Ads sur une origine HTTPS dédiée à l’application.

Variables minimales : APP_URL (HTTPS public), SHOPIFY_API_KEY, SHOPIFY_API_SECRET, APP_ENCRYPTION_KEY (générer avec `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`), DATA_DIR sur un volume persistant.

- Docker : `docker build -t diffuseo . && docker run -p 8080:8080 --env-file .env -v diffuseo-data:/data diffuseo`
- Render : `render.yaml` (disque persistant /data). Fly.io : `fly launch --copy-config` puis `fly volumes create data` et `fly secrets set ...`.
- Contrôle de santé : GET /healthz.

## Tests

`python -m unittest discover -s tests -v` lance un serveur réel avec régies et Shopify simulés (22 tests) : diagnostic, identifiants refusés, révocation détectée, panne temporaire, pagination, import du fichier Google, PKCE et accès hors ligne Google, jeton longue durée Meta, liste Microsoft, TikTok auth_code, Pinterest Basic, renouvellement, isolation par boutique, rejet d'origine et de signature, webhooks de désinstallation et chiffrement. Ils ne valident pas les identifiants réels.

## Limites

Dans Shopify Admin, les campagnes Facebook et Instagram sont publiées réellement (voir v58) ; les autres régies et la version locale restent en préparation / simulation. Chaque régie doit approuver l'application développeur (accès standard Google Ads API, revue Meta ads_read, approbation TikTok et Pinterest, jeton développeur Microsoft). La facturation de l'application passe par la Billing API de Shopify (voir Facturation Shopify).

## Interface et vidéos

Coller le lien public d'un produit Shopify ou choisir un produit du catalogue, cocher un canal vidéo et générer les annonces. Installer eSpeak NG (inclus dans l'image Docker) pour intégrer la voix off au WebM téléchargé.

La voix suit le sélecteur de langue. Le texte éditable utilise un modèle localisé et reprend le nom du produit tel qu’il figure dans Shopify. Le fichier HTML seul utilise les voix disponibles dans Chrome pour l’aperçu. Pour inclure la voix dans le téléchargement d’un clip généré, utilisez le serveur et eSpeak NG. La vidéo importée conserve son audio d’origine.

## Facturation Shopify

L’abonnement est facturé par Shopify (Billing API, appSubscriptionCreate) sur la facture Shopify du marchand. Stripe et PayPal ont été retirés de l’application.

| Forfait | Mensuel | Annuel (−17 %) | Audience | Régies | Inclus |
|---|---|---|---|---|---|
| Gratuit | 0 $ | — | 7 jours | 1 | Annonces et vidéos |
| Starter | 19 $ | 189 $ | 30 jours | 2 | Alertes de baisse |
| Pro | 49 $ | 488 $ | 90 jours | 5 | Alertes, voix off |
| Business | 99 $ | 986 $ | 90 jours | 5 | Tout Pro, export CSV, support prioritaire |

- Essai gratuit de 7 jours sur les forfaits payants, compté une seule fois par boutique (conservé après désinstallation, effacé par shop/redact).
- Prix annuel = mensuel × 12 × 0,83, arrondi au dollar.
- Le marchand valide la charge sur la page de confirmation Shopify, puis revient sur l’app (?billing=retour). Le webhook app_subscriptions/update met le forfait à jour.
- Le retour au forfait Gratuit annule l’abonnement (appSubscriptionCancel).
- Les limites sont appliquées par le serveur (403 avec message de mise à niveau) : historique d’audience, nombre de régies connectées, alertes, voix off, export CSV (/api/analytics/export.csv).
- En local ou en boutique de démonstration, le forfait change immédiatement sans paiement.

Variables : SHOPIFY_BILLING_TEST (1 = charges de test, 0 = réelles, vide = automatique pour les boutiques de développement), BILLING_TRIAL_DAYS (7), BILLING_DEMO_PLAN (business), SHOPIFY_APP_HANDLE (handle de l’app pour l’URL de retour).

Saisissez les mêmes prix dans la fiche Partner Dashboard de l’app.

## Pages publiques et préparation de la fiche

- Politique de confidentialité : APP_URL/privacy (alias /confidentialite), en français et en anglais selon la langue du navigateur ou ?lang=en.
- Page de support : APP_URL/support. Saisissez ces deux URL dans la fiche du Partner Dashboard.
- Renseignez APP_PUBLISHER (nom de l’éditeur) et SUPPORT_EMAIL. Faites relire le texte avant publication.
- L’interface suit la langue de Shopify Admin (paramètre locale), puis celle du navigateur, avec l’anglais par défaut. Le choix manuel reste mémorisé.
- La voix off (forfait Pro et plus) fonctionne aussi une fois hébergée. Elle vérifie le forfait de la boutique et est limitée à 20 demandes par minute et par boutique.
- Dans Shopify Admin, le bloc « Configuration côté serveur » destiné au développeur est masqué.
- Dans le Dev Dashboard, demandez l’accès aux données client protégées de niveau 1 (événements de paiement et d’achat du pixel), sans les champs nom, e-mail, téléphone et adresse.

## Telegram Ads
Cochez Telegram Ads, générez l’annonce puis ouvrez sa carte. Renseignez un lien vers votre canal ou bot Telegram. Le texte est limité à 160 caractères. Le bouton ouvre la régie officielle pour la publication manuelle et la gestion du budget Telegram en Toncoin. Le budget simulé en euros ne couvre pas Telegram.

Le ciblage géographique permet de choisir un pays, puis de renseigner une région et/ou une ville. Il est affiché dans l’aperçu et enregistré dans le lancement simulé. Les noms de lieux saisis restent à faire correspondre aux zones proposées par chaque régie lors de l’intégration réelle.

Pinterest : les statuts nationaux utilisent le tableau public de ciblage vérifié le 16 novembre 2026. Une ville saisie librement ou une région doit encore être confirmée. La simulation laisse Pinterest sans budget si le pays est absent du tableau ou si un ciblage régional est demandé à Hong Kong. Pour les autres régies, utiliser les liens de vérification.

Le tableau de suivi utilise des données simulées et s’actualise toutes les cinq secondes après un lancement de démonstration. La provenance reprend la régie et la zone configurée. Le budget Meta est partagé à titre d’illustration entre Facebook et Instagram. Les statistiques réelles nécessitent les API de rapport des régies et des événements de conversion attribués.

Le dernier rapport reste visible dans l’onglet pendant la préparation d’un autre brouillon. La pause arrête les compteurs. La provenance affichée correspond au canal et à la zone ciblée configurée, sans mesure réelle de l’origine des visiteurs.

Choisissez Produit Shopify, Collection, Page ou Site web dans Destination de l’annonce. L’import Shopify existe pour les produits. Pour les autres types, saisissez un nom ou un titre et ajoutez votre description et vos médias. Le lien devient la destination de l’aperçu, sauf sur Telegram Ads qui demande séparément un lien vers un canal ou bot.

L’aperçu ajoute des paramètres UTM aux liens des régies compatibles. Les valeurs déjà présentes sont conservées. Le bouton Exporter le brouillon télécharge les destinations, textes, zones et budgets simulés au format JSON. Voir REVUE-SHOPIFY.md pour les exigences et le comparatif.

## Encaissement du budget média
Modèle proposé : facturer l’abonnement par les outils de facturation Shopify et faire payer les annonces directement par le marchand dans ses comptes publicitaires. Le bouton définit un budget média sans prélever cette somme dans Diffuséo Ads. Le prépaiement quotidien auprès de l’application exige une validation de son traitement par Shopify avant mise en service. Aucune autorisation de Shopify n’a été obtenue dans ce projet.

## Historique

## v58 — Publication réelle sur Facebook et Instagram

Dans l’application ouverte depuis Shopify Admin, le bloc « Publier sur Facebook et Instagram » remplace le lancement simulé :

1. Importer un produit, cocher Facebook et/ou Instagram, choisir l’objectif « Visites du site » et au moins un pays.
2. Choisir la Page Facebook (bouton Charger mes Pages) et, si un pays de l’UE est ciblé, le bénéficiaire de la publicité (règlement DSA).
3. « Créer la campagne Meta en pause » envoie à Meta, dans le compte publicitaire choisi : l’image (redimensionnée en JPEG), la campagne (budget quotidien de campagne, enchère au coût le plus bas), l’ensemble de publicités (pays, 18 ans et plus, Facebook/Instagram, Advantage+ audience désactivé), la création et la publicité. Tout est créé en pause ; si une étape échoue, la campagne incomplète est supprimée.
4. « Activer » (avec confirmation du budget) puis « Mettre en pause » pilotent la diffusion. Les résultats (dépenses, impressions, personnes touchées, clics, coût par clic) viennent de l’API Insights de Meta et se mettent à jour chaque minute.

Fichiers : `meta_ads.py` (routes `/api/campaigns…`), table `campaigns` dans `store.py` (effacée à la désinstallation), `translations_meta.json`, tests `tests/test_meta_ads.py`.

Limites assumées : seul l’objectif Visites du site est publié automatiquement (ventes, notoriété, interactions, vues et contacts demandent un pixel Meta ou d’autres réglages) ; ciblage par pays uniquement ; les autres régies restent « préparées seulement » (export). Les marchands déjà connectés en v57 doivent reconnecter Meta pour accepter la gestion des publicités.

Avant l’ouverture au public : l’application Meta doit obtenir l’accès avancé à `ads_management`, `pages_show_list` et `pages_read_engagement` (revue d’application Meta). En mode développement, la publication fonctionne pour les administrateurs et testeurs de l’application Meta.

## v57 — Traductions complètes de l’interface
Les derniers textes restés en français dans les autres langues sont traduits : sélecteur du catalogue Shopify, aide à l’import, note de répartition du budget, libellés d’accessibilité (aria-label) et adresses d’exemple des champs (boutique et canal Telegram). Les attributs placeholder, title, aria-label et alt sont désormais traduits comme le texte.

Autres changements de la v57 :
- Nouveau nom : Diffuséo Ads (anciennement Autopilote Ads). Identifiant technique `diffuseo-ads`, extensions `diffuseo-pixel` et `diffuseo-theme`. Une base `autopilote.sqlite3` existante est renommée automatiquement en `diffuseo.sqlite3` et la langue déjà choisie est conservée.
- Outils : nouveau `outils.py` (vérification et installation de Python, Node.js, Git, Shopify CLI, et en option flyctl, eSpeak NG, Docker), `Installer-Outils-Windows.bat` et `installer-outils.sh`.
- Lanceurs Windows plus robustes : détection d’un ZIP non extrait, vrai Python 3.9+ (et non l’alias du Microsoft Store), arrêt si `pip` échoue, code de sortie transmis et message de résultat.
- `verifier_soumission.py` : nouvelle section « Outils sur ce poste », option `--outils` (outils manquants bloquants) et `--avec-fly`. Le code de sortie vaut 2 tant que la soumission est incomplète.
- Extension de thème : fichiers de langue pour 8 langues (anglais, français, italien, allemand, portugais du Portugal et du Brésil, russe, espagnol) ; les réglages de l’éditeur de thème utilisent des clés `t:`.
- Suppression du raccourci de démonstration PAWZOU et de ses médias intégrés : `index.html` passe d’environ 800 Ko à environ 265 Ko.
- Le bouton Tout connecter affiche « Aucune régie configurée » quand aucune régie n’est prête.
- Typographie : l’espace avant les deux-points n’est utilisée qu’en français.
- Fiabilité : réponses HTTP d’erreur fermées dans les connecteurs et le diagnostic, base de données fermée à l’arrêt du serveur.
- Tests : 45 tests (outils, traductions, fichiers de langue du thème).
- Visuels de fiche App Store dans `fiche-app-store/` (icône 1200 × 1200 et 4 captures 1600 × 900).

## v45 — Préparer une annonce depuis Shopify Admin
L’URL /shopify ouvre maintenant l’interface de campagne avec le sélecteur Catalogue Shopify. Le serveur lit les 20 premiers produits et l’interface propose ceux dont Shopify fournit une URL publique de fiche produit. Sélectionnez un produit et cliquez sur Utiliser ce produit pour générer le brouillon. Les photos sont importées si leur serveur les rend accessibles au navigateur. Les champs du brouillon restent modifiables et les paiements, campagnes et rapports restent simulés.

Pour remplacer la v44 pendant un essai, conservez la fenêtre PowerShell possédant les variables Shopify et le tunnel. Arrêtez uniquement le serveur Python (Ctrl+C), puis lancez le server.py de la v45 dans la même fenêtre. Rechargez l’application Shopify. Si l’URL du tunnel est inchangée, aucune nouvelle version du Dev Dashboard n’est nécessaire pour ce changement de code serveur.

## v46 — Ciblage de plusieurs pays
Dans Ciblage géographique, choisissez un pays puis cliquez sur Ajouter le pays. Répétez l’action pour chaque pays et utilisez Retirer pour corriger la sélection. Avec un seul pays, vous pouvez préciser une région et une ville. Le budget quotidien est commun. L’aperçu et le rapport simulé affichent les pays retenus. Si un pays est connu comme non pris en charge par Pinterest, le canal est écarté du budget simulé. La diffusion réelle reste à intégrer.

## v47 — Assistant de connexion
Démarrez le serveur puis ouvrez Comptes publicitaires. L’assistant vérifie la configuration des cinq connecteurs, affiche les paramètres manquants par nom et l’URL de retour configurée. Dans connections.json, base_url doit correspondre à l’origine HTTPS utilisée pour accéder à la démo, sauf pour Meta si META_REDIRECT_URI est défini séparément. Après autorisation officielle, l’assistant récupère les comptes disponibles quand la régie le permet. Microsoft ne liste pas encore les comptes et Telegram ouvre sa régie pour la configuration manuelle. Les informations de connexion restent temporaires et aucune campagne réelle n’est envoyée.

## v48 — Vérification de l’assistant
Les paramètres absents ou mal formés sont indiqués dans l’assistant. Après le consentement, l’application revient à la section de connexion et distingue l’échange de jeton de la lecture des comptes. Les tests automatisés simulent les réponses des cinq régies. Ils ne valident ni les identifiants réels ni l’autorisation par les régies.

## v49 — Assistant de configuration Windows
Arrêtez l’ancienne instance Python. Gardez le tunnel actif ou utilisez votre adresse HTTPS de test. Double-cliquez sur Configurer-Connexions-Windows.bat. Sélectionnez une ou plusieurs régies en saisissant leurs numéros séparés par un espace. L’assistant indique les URL exactes à enregistrer chez les régies, puis demande les identifiants développeur et saisit les secrets de manière masquée. Seuls les paramètres publics sont écrits dans connections.json, les secrets sont transmis au processus serveur et doivent être ressaisis au prochain lancement sauf s’ils sont déjà chargés dans l’environnement. Ouvrez l’URL HTTPS indiquée, puis cliquez sur Connecter et accordez l’autorisation chez la régie.

La configuration développeur, les validations et le compte publicitaire restent nécessaires. Le connecteur Microsoft ne liste pas encore les comptes. Telegram utilise sa régie officielle. Les tests sont simulés, sans paiement ni diffusion.

## v50 — Préparation Shopify
Lisez DOSSIER-SHOPIFY.md puis lancez Verifier-Soumission-Shopify.bat. Dans Shopify Admin, la version de développement masque les moyens de paiement externes et identifie la simulation.

## v51 — Connexions automatiques et déploiement
Serveur déployable (0.0.0.0, PORT, HTTPS), multi-boutiques, jetons hors ligne expirants, stockage chiffré, connexion en un clic des cinq régies avec renouvellement, liste des comptes Microsoft, webhooks de désinstallation, Docker/Render/Fly et tests de bout en bout.

## v52 — Outils de connexion automatique
Diagnostic automatique des régies (interface, ligne de commande, API), surveillance des connexions toutes les six heures avec détection des accès révoqués, pagination des comptes Meta et Pinterest, assistant de configuration enrichi (clé générée, presse-papiers, console, fichier Google, test, Fly.io). Correction : les cartes de régie de la section Comptes publicitaires s'affichent de nouveau (en v51, elles étaient construites sans être ajoutées à la page). Traductions de la section connexions et des messages de diagnostic dans les six langues de l'interface.
