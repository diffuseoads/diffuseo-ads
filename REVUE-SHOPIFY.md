# Revue avant publication Shopify

## Comparaison fonctionnelle

| Produit | Ce que l’éditeur annonce | Écart à combler dans Diffuséo Ads |
| --- | --- | --- |
| Easy Ads for Facebook Ads | Création publicitaire Meta depuis le catalogue, synchronisation du catalogue et optimisation | Installation et catalogue Shopify autorisé, création Meta en pause, activation et suivi |
| Adwisely | Campagnes Google et Meta depuis le catalogue, attribution des ventes aux commandes Shopify | Mesures par API, suivi de conversion et rapprochement |
| Campaign Autopilot de Shopify | Recommandations et actions publicitaires depuis l’admin | Parcours intégré dans Shopify, autorisation et règles de dépense |

Sources officielles
- https://apps.shopify.com/easy-ads-for-facebook
- https://apps.shopify.com/adwisely
- https://help.shopify.com/en/manual/promoting-marketing/autopilot

## Critères de soumission

1. Créer l’application publique avec Shopify CLI et la tester sur une boutique de développement. Utiliser App Bridge et les jetons de session. Autoriser les actions côté serveur selon l’utilisateur et isoler chaque boutique. Le sélecteur de rôle actuel est une simulation.
2. Connecter le catalogue avec les accès minimaux. Ajouter les webhooks obligatoires de confidentialité, vérifier leur signature, puis traiter les demandes conformément aux données stockées. Tester installation, désinstallation et suppression des données.
3. Tester d’abord Meta pour Facebook et Instagram avec un compte autorisé et un scénario complet : créer une campagne en pause, vérifier la destination, le budget et la validation, activer, mettre en pause et remonter les rapports. Exposer des états distincts pour les refus et les lancements partiels.
4. Configurer les événements de conversion et leur attribution aux commandes. Les paramètres UTM servent à identifier la source d’une visite. Ils ne suffisent pas à rapprocher ou dédupliquer des ventes. Remplacer les compteurs simulés par des données sourcées. Distinguer métriques indisponibles et valeurs nulles.
5. Facturation de l’abonnement par la Billing API Shopify (3 forfaits payants, avec un accès de base gratuit de trois jours sans abonnement automatique, −17 % en annuel). Stripe et PayPal retirés. Le budget média est payé directement aux régies.
6. Fournir à Shopify un accès de revue, les instructions d’essai et une fiche fidèle aux intégrations livrées. Réaliser les tests dans l’admin intégré, en navigation privée, sur mobile et avec une deuxième boutique de développement.

Références Shopify
- https://shopify.dev/docs/apps/launch/shopify-app-store/app-store-requirements
- https://shopify.dev/docs/apps/build/compliance/privacy-law-compliance
- https://shopify.dev/docs/apps/launch/billing

La v42 est un prototype local. Le code fourni ne comprend pas d’installation Shopify ni de publication ou d’encaissement réel.
