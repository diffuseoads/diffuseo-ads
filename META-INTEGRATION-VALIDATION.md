# Facebook Ads et Instagram Ads : validation progressive

## Périmètre

Cette branche améliore uniquement Diffuséo Ads. Aucune modification du plan de facturation, des applications indépendantes, des services Render, des réglages Shopify en production, ou du mode export validé. OAuth Meta est partagé entre Facebook et Instagram; les placements sont distincts et les quotas de régies restent inchangés.

## Fonctionnement et limites

- Les comptes publicitaires et Pages proviennent de Graph API. La création exige les quatre permissions déjà demandées (`ads_read`, `ads_management`, `pages_show_list`, `pages_read_engagement`) et une Page accessible; Instagram requiert en plus une identité effectivement retournée par `/{ad-account}/connected_instagram_accounts`. Les refus ne sont pas transformés en succès et Facebook reste utilisable même si Instagram est indisponible.
- La campagne, l'ensemble et l'annonce sont créés **en pause**. L'annonce Instagram reçoit explicitement `instagram_user_id` dans `object_story_spec`. Seul l'objectif trafic et les créations image JPEG/PNG sont actuellement pris en charge en publication directe; les autres objectifs et les vidéos restent dans le parcours de préparation/export, sans prétendre être diffusés.
- Le budget quotidien est saisi explicitement dans la devise du compte Meta, sans conversion. La date de début facultative n'active pas la campagne. Seules les publicités hors catégories spéciales sont prises en charge. La validation DSA existante est conservée.
- `META_ACTIVATION_ENABLED=0` par défaut. Quand l'option sera autorisée, la route exige une confirmation explicite du montant et de la devise, contrôle le compte et le budget réels avant de modifier le statut et interdit absolument l'activation d'une campagne sandbox. Aucune augmentation automatique des budgets.
- Insights réels : impressions, portée, clics et clics lien séparés, CTR, CPC, CPM, dépenses, achats attribués, ROAS; les métriques absentes restent nulles. Les achats attribués ne représentent pas l'ensemble des conversions. Filtres 7/30/90 jours et historique, canal et recherche campagne/produit. L'interface conserve le compte et le statut Meta, et affiche au plus dix campagnes avec rafraîchissement périodique.
- Jetons chiffrés dans le stockage existant; OAuth state à usage unique, reconnexion pour les permissions refusées. Suppression locale de la connexion; la révocation globale de l'application Meta se fait dans les intégrations professionnelles Meta, afin de ne pas révoquer par erreur les autres boutiques d'un même profil.
- Les fonctionnalités existantes de catalogue, assistant, export et facturation restent en place. Les nouveaux libellés sont fournis FR/EN; compléter les traductions restantes avant diffusion mondiale. Aucun nouveau webhook Meta n'est activé; la synchronisation utilise des requêtes Insights. Les callbacks de suppression Meta et la conformité aux exigences du portail doivent être validés en revue.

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
