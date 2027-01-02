# Facebook Ads et Instagram Ads : validation progressive

## Périmètre

Cette branche améliore uniquement Diffuséo Ads. Aucune modification du plan de facturation, des applications indépendantes, des services Render, des réglages Shopify en production, ou du mode export validé. OAuth Meta est partagé entre Facebook et Instagram; les placements sont distincts et les quotas de régies restent inchangés.

## Fonctionnement et limites

- Les comptes publicitaires et Pages proviennent de Graph API. La création exige les quatre permissions déjà demandées (`ads_read`, `ads_management`, `pages_show_list`, `pages_read_engagement`) et une Page accessible; Instagram requiert en plus une identité effectivement retournée par `/{ad-account}/connected_instagram_accounts`. Les refus ne sont pas transformés en succès et Facebook reste utilisable même si Instagram est indisponible.
- La campagne, l'ensemble et l'annonce sont créés **en pause**. L'annonce Instagram reçoit explicitement `instagram_user_id` dans `object_story_spec`. L'objectif trafic et les créations image JPEG/PNG sont pris en charge dans la branche; les autres objectifs restent dans la préparation/export. Le chemin MP4 est développé et protégé séparément par `META_VIDEO_ENABLED=0` tant que le test de la régie n'a pas été effectué.
- Le budget quotidien est saisi explicitement dans la devise du compte Meta, sans conversion. La date de début facultative n'active pas la campagne. Seules les publicités hors catégories spéciales sont prises en charge. La validation DSA existante est conservée.
- `META_ACTIVATION_ENABLED=0` par défaut. Quand l'option sera autorisée, la route exige une confirmation explicite du montant et de la devise, contrôle le compte et le budget réels avant de modifier le statut et interdit absolument l'activation d'une campagne sandbox. Aucune augmentation automatique des budgets.
- Insights réels : impressions, portée, clics et clics lien séparés, CTR, CPC, CPM, dépenses, achats attribués, ROAS; les métriques absentes restent nulles. Les achats attribués ne représentent pas l'ensemble des conversions. Filtres 7/30/90 jours et historique, canal et recherche campagne/produit. L'interface conserve le compte et le statut Meta, et affiche au plus dix campagnes avec rafraîchissement périodique.
- Jetons chiffrés dans le stockage existant; OAuth state à usage unique, reconnexion pour les permissions refusées. Suppression locale de la connexion; la révocation globale de l'application Meta se fait dans les intégrations professionnelles Meta, afin de ne pas révoquer par erreur les autres boutiques d'un même profil.
- Les fonctionnalités existantes de catalogue, assistant, export et facturation restent en place. Les 40 nouveaux libellés sont traduits dans les huit langues de l'interface (FR, EN, IT, DE, PT, RU, ZH, ZHT). La synchronisation utilise des requêtes Insights. Les callbacks signés de révocation et de suppression sont implémentés, mais leurs URL restent à configurer et à tester en revue Meta. La validation juridique et les traductions des messages bruts de Meta restent à vérifier.

## Conditions de mise en service

1. Vérifier la version Graph configurée et les accès avancés Meta, revue de l'application et droits sur les actifs. Ne pas élargir les permissions sans validation. Vérifier la documentation de `connected_instagram_accounts` pour la version déployée.
2. En environnement de développement isolé et sans dépenses, tester OAuth officiel, lister les actifs, sélectionner Facebook puis Instagram; vérifier l'image, pays, devise, budget, date et données de ciblage. Tester la création d'une campagne **PAUSED**, d'un ensemble **PAUSED** et d'une annonce **PAUSED** via Meta Sandbox; vérifier les identifiants dans le gestionnaire. Ne pas utiliser un compte de production pour des écritures de test.
3. Vérifier permissions refusées, jeton expiré/révoqué, séparation de deux boutiques, export JSON, langues, parcours d'accès gratuit et les six offres sans achat réel. Tester les résultats Insights avec le compte autorisé; un bac à sable ne fournit pas de mesure de diffusion réelle.
4. Mettre à jour la documentation, les captures, la vidéo de démonstration et la fiche Shopify de manière fidèle; demander l'accord Shopify si nécessaire avant d'exposer des fonctionnalités que la version approuvée masquait. Conserver `SHOPIFY_EXPORT_ONLY` et les gardes de revue existantes jusqu'à validation. Ne pas ouvrir la distribution publique sur ce seul résultat de tests automatisés.
5. Déployer l'application Ads seule après validation du parcours réel et des exigences de distribution. Laisser `META_ACTIVATION_ENABLED=0` tant que non approuvé. Ne jamais activer une campagne réelle comme test.

## Vérification locale

`python -m unittest discover -s tests -p test_meta_ads.py -v` utilise des réponses Graph simulées, aucune requête Meta réelle. Les tests de navigateur en local utilisent des fixtures également; ils ne constituent pas une certification Meta ou Shopify.

Références : https://developers.facebook.com/docs/marketing-api/reference/ad-creative-object-story-spec/ ; https://developers.facebook.com/docs/marketing-api/reference/ad-account/ ; https://developers.facebook.com/docs/marketing-api/insights/.

## Constat du 2 janvier 2027 (lecture des portails, aucune modification)

- Application Meta DiffuseoAds : en ligne, cas d'utilisation Marketing API présent. Les quatre autorisations ads_management, ads_read, pages_read_engagement et pages_show_list sont indiquées « Prête pour le test »; Marketing API Access Tier est indiqué « Accès limité ». Ce statut n'établit pas l'accès avancé nécessaire à l'ouverture aux marchands tiers.
- Boutique de développement Shopify diffuseo-ads-test : la version déployée affiche uniquement Google Search et TikTok en export manuel. Le catalogue et le forfait Starter de test sont accessibles. Cette version ne permet donc pas de tester le nouveau parcours Meta. Aucun changement de configuration n'a été appliqué.
- Les 17 tests unitaires avec Graph simulé réussissent. Deux essais navigateur locaux avec fixtures (mode Meta et mode export public) réussissent sans erreur JavaScript. Aucune campagne réelle n'a été créée ni activée.


## Reprise du 2 janvier 2027 : résultats réels, lecture seule et correctifs

### Portail et Graph API Explorer (application DiffuseoAds, version affichée v27.0)

- La vérification d'entreprise soumise est **en cours d'examen** ; Meta indique environ deux jours ouvrés. Ne pas modifier le portefeuille lié ni recommencer la demande. Le brouillon App Review n'est pas envoyé. La catégorie Entreprises et Pages a été choisie dans le formulaire, mais l'absence d'une icône obligatoire empêche de passer à l'étape suivante; sa sauvegarde définitive n'est pas confirmée.
- GET `me/permissions?fields=permission,status` a retourné `granted` pour `ads_management`, `ads_read`, `pages_show_list`, `pages_read_engagement`, ainsi que `business_management` et `public_profile` pour ce jeton déjà autorisé. Ce n'est pas l'approbation avancée pour les marchands externes.
- GET `me/adaccounts?fields=id,name,currency,account_status&limit=100` a retourné cinq comptes; un actif dans la liste, mais pas identifié comme compte Diffuséo Ads isolé. Les autres ont `account_status=3`. Aucun compte de production n'a été utilisé pour créer une campagne.
- GET `me/accounts?fields=id,name&limit=100` a retourné la Page Diffuseoads. GET sur cette Page avec `instagram_business_account{id,username}` n'a renvoyé que son ID et son nom. Ce n'est pas une confirmation de liaison Instagram; le test de `connected_instagram_accounts` reste à faire sur un compte adéquat.
- Le portail Test signale `ads_management`, `ads_read`, `pages_read_engagement` terminés; `pages_show_list` a des appels de test enregistrés. Pour **Marketing API Access Tier**, le portail affiche 0/500 appels admissibles et exige un taux de réussite de 85 %. Les résultats peuvent mettre jusqu'à 24 h à apparaître. Ne pas gonfler artificiellement les compteurs. Le niveau d'accès reste limité.
- La branche conserve la version Graph configurable (`META_VERSION`); le test Explorer a été effectué sur v27.0, et non le défaut de la branche v24.0. Vérifier la compatibilité effective en staging avant toute mise à jour de la configuration de production.

### Vidéo MP4 (hors production)

- `META_VIDEO_ENABLED=0` par défaut. Téléversement explicite d'un MP4 de 8 Mio maximum vers l'edge officiel `advideos`, via multipart authentifié; pas d'URL arbitraire, pas de suivi de redirection, ni de jeton côté navigateur. La vidéo elle-même n'est pas conservée en local. L'identifiant de téléversement est lié à une boutique, identité et compte publicitaire (24 h). Une miniature image est obligatoire. Le bouton de vérification interroge le statut Meta, et seule la réponse `ready` permet de préparer une création `video_data`. Tous les objets de campagne restent PAUSED. Aucun accès sandbox vidéo tant que non validé. Références : https://developers.facebook.com/docs/marketing-api/reference/ad-account/advideos/ ; https://developers.facebook.com/docs/marketing-api/reference/ad-creative-video-data/ ; https://developers.facebook.com/docs/graph-api/reference/video-status/ .

### Confidentialité Meta

- Le nouvel OAuth vérifie l'identité `me?fields=id` et stocke une empreinte HMAC dérivée de la clé persistante de stockage (pas d'ID brut). Les anciennes connexions sans propriétaire vérifiable doivent être reconnectées. L'isolation du compte, le chiffrement des jetons et la séparation Shopify/Meta restent en place. Conserver la clé de stockage; une rotation de celle-ci nécessite une migration coordonnée.
- `POST /meta/deauthorize` : désautorisation authentifiée HMAC-SHA256 (`signed_request`), timestamp contrôlé, suppression locale de la connexion Meta associée, sans toucher les autres régies. `POST /meta/data-deletion` : effacement local des connexions, campagnes et références vidéo correspondant exactement à l'identité signée, reçu opaque idempotent et `GET /meta/deletion-status?code=...`; aucune modification du paiement, des campagnes du marchand dans Ads Manager ou de Shopify. Les données historiques non attribuées ne permettent pas de déclarer l'effacement complet (`manual_review`); vérifier et traiter celles-ci avant exposition publique. Le statut doit être intégré au processus de support et de conservation réglementaire avant production. Les callbacks ne représentent pas des abonnements Webhooks de statistiques; les métriques continuent d'être interrogées via Insights. Aucun webhook n'est déclaré dans le portail à ce stade.
- Test de signatures altérées, dates anciennes, rejouabilité, séparation de deux identités/boutiques, absence de suppression d'autres régies, accès des connexions historiques. Test local du parcours vidéo (désactivation, téléchargement, traitement, vérification, création en pause, rejet des IDs non autorisés). Les tests automatiques utilisent uniquement des réponses simulées.

### Contrôles de non-régression

- `python -m unittest discover -s tests -v` : 28 tests réussis, y compris les régressions OAuth des quatre autres régies. Aucune requête réelle depuis le runner.
- `CHROMIUM_PATH=/path/to/chromium python tests/browser_meta_smoke.py` : 3 parcours navigateur locaux avec toutes les requêtes interceptées (vidéo autorisée, vidéo masquée, mode export public). Syntaxe JS validée par `node --check`.
- Aucun déploiement, aucune publicité activée, aucun abonnement acheté, aucun changement de prix. Avant de soumettre Meta/Shopify : compléter icône et dossier de conformité (vidéo réelle, droits, politique et traitement des données), disposer d'un compte de test dédié et actif avec Instagram associé, valider une campagne PAUSED et les résultats réels, puis soumettre. Le droit d'activation publique dépend de Meta et des exigences de Shopify.

- Le seul changement de `connectors.py` par rapport à la première version de la branche est de huit lignes Meta-gated; les callbacks et l’accès aux jetons Google, TikTok, Microsoft et Pinterest sont vérifiés par des tests de non-régression. Les traitements supplémentaires sont isolés dans `meta_privacy.py`.
