# Diffuséo Ads — état de préparation à l'examen Shopify (1er décembre 2026)

## Périmètre constaté dans le dépôt
- Application Shopify embarquée avec App Bridge et vérification serveur des ID tokens Shopify.
- Contrôle de signature des webhooks de confidentialité et de désinstallation.
- Abonnements Shopify Billing : Starter 19 USD/mois, Pro 49 USD/mois, Business 99 USD/mois ; paiement annuel prévu, confirmation Shopify.
- Liens vers les régies publicitaires et outils de génération ; il ne faut pas revendiquer des connexions automatiques sans test OAuth réel.
- Visuels dans `fiche-app-store/` : icône annoncée 1200×1200 et quatre captures de démonstration ; **leur conformité finale à la version déployée reste à vérifier**.

## Corrections de la livraison
- Déploiement Shopify depuis **la racine actuelle** du dépôt, et non une archive v58 héritée.
- URL publique Shopify, de redirection et des webhooks alignée sur `https://app.diffuseoads.com`.
- Tests Python et vérification des webhooks avant chaque déploiement CLI.
- Publication de configuration/extension (Shopify CLI) **différente** de l'envoi à l'App Store Review.

## Étapes bloquantes avant de demander une revue
1. Dans le [Dev Dashboard](https://dev.shopify.com/dashboard), confirmer que Diffuséo Ads a le même **Client ID** que `SHOPIFY_API_KEY` sur Render et GitHub, et le même secret que `SHOPIFY_API_SECRET` sur Render. Ne jamais publier le secret dans GitHub.
2. Confirmer l'application installée dans deux boutiques de développement, ouverture dans Shopify Admin, génération App Bridge `idToken`, chargement du catalogue, audience et forfait, y compris fenêtre privée. La capture précédente montrait « Signature Shopify invalide » ; le correctif doit être validé **en situation réelle**, pas seulement en test automatisé.
3. Vérifier un achat et une résiliation **de test** via la page de confirmation Shopify. S'assurer que `SHOPIFY_BILLING_TEST=1` n'est pas activé dans la production destinée aux vrais marchands.
4. Activer/consentir l'app pixel puis valider le respect du consentement et des données protégées. Confirmer les scopes réellement nécessaires (`read_products`, `write_pixels`, `read_customer_events`).
5. Soumettre les contrôles automatiques d'App Store Review dans le Dev Dashboard. Vérifier la liste de conformité et les permissions, les contacts de support et d'urgence, et les indications d'installation, d'abonnement, de désinstallation et d'export des données.
6. Préparer la fiche réelle : icône, captures **correspondant à la version actuelle**, descriptions en anglais, tarification exacte, politique de confidentialité, instructions pour les examinateurs et accès de démonstration **sans secrets de production**.
7. Si la publicité Meta ou des régies externes est présentée comme une fonction activée, vérifier de bout en bout leur OAuth, permissions, campagne test en pause et attribution. Sinon, présenter honnêtement ces fonctions comme préparation et export, sans promettre une publication automatique.
8. Confirmer l'éligibilité Shopify au dépôt : compte Partner, vérification d'identité si demandée et éventuelle limitation de soumission.

## Soumission effective
Une fois toutes les vérifications effectuées :
[Dev Dashboard Shopify](https://dev.shopify.com/dashboard) → application Diffuséo Ads → App Store review → tests automatiques → **Submit your app**.

**Une publication GitHub, Render ou Shopify CLI n'est pas une soumission à l'App Store**. L'envoi n'est confirmé que par l'état « Submitted » dans Shopify ou la confirmation e-mail correspondante.

## Références Shopify à consulter
- https://shopify.dev/docs/apps/launch/app-store-review/submit-app-for-review
- https://shopify.dev/docs/apps/launch/app-store-review/pass-app-review
- https://shopify.dev/docs/apps/launch/shopify-app-store/app-store-requirements
- https://shopify.dev/docs/apps/launch/deployment/deploy-app-versions
