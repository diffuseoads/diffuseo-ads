# Diffuséo Ads — dossier de préparation à la revue Shopify

## État

La v58 est déployable : application multi-boutiques, jetons hors ligne expirants chiffrés, webhooks de désinstallation et de confidentialité, connexion automatique des cinq régies, statistiques d’audience via pixel web et extension de thème. `npm run deploy` valide le serveur et génère `shopify.app.toml` avant de lancer Shopify CLI. La v58 publie réellement les campagnes Facebook et Instagram (création en pause, activation, pause, résultats Meta). Les connecteurs doivent encore être validés avec les applications développeur réelles.

## Description de travail

Diffuséo Ads prépare des brouillons publicitaires à partir d’un produit du catalogue Shopify. Le marchand peut consulter et adapter son annonce, définir les zones de ciblage et un budget quotidien. Pour Facebook et Instagram, il crée la campagne en pause sur le compte Meta du marchand, l’active ou la met en pause à sa demande et affiche les résultats réels transmis par Meta. Les autres régies sont préparées pour export.

Ne promettre dans la fiche de publication que les fonctions réellement disponibles dans la version déployée. Si le produit commercial doit publier des annonces, attendre la validation de ce parcours avant de soumettre.

## Parcours de vérification sur PAWZOU Test

1. Ouvrir Diffuséo Ads dans l’admin de la boutique de développement.
2. Choisir un produit publié, puis cliquer sur Utiliser ce produit. Vérifier titre, description et médias.
3. Ajouter deux pays, sélectionner Facebook et Instagram, vérifier le budget total et l’aperçu.
4. Choisir l’objectif Visites du site et la Page Facebook, indiquer le bénéficiaire, cliquer sur Créer la campagne Meta en pause. Vérifier la campagne en pause dans le Gestionnaire de publicités, cliquer sur Activer puis Mettre en pause, et vérifier les résultats affichés.
5. Lancer `shopify app webhook trigger` pour les trois sujets de confidentialité et app/uninstalled. Vérifier le rejet 401 d’une signature invalide et la suppression des données après désinstallation.
7. Dans Comptes publicitaires, cliquer sur Tout connecter, autoriser chaque régie et vérifier la sélection des comptes.
8. Ouvrir Audience : vérifier l’installation automatique du pixel, activer l’intégration de thème, visiter la boutique (collection, produit, J’aime, ajout au panier, commande test) puis contrôler provenance, pays, ville, pages et panier.
6. Vérifier en navigation privée que l’écran Shopify peut charger le catalogue. Vérifier que la page de confirmation de la facturation Shopify s’ouvre bien depuis l’écran intégré.

## Nom de l’application

- Nom (Dev Dashboard, `shopify.app.toml` et fiche App Store) : **Diffuséo Ads** (12 caractères, limite Shopify : 30 ; menu de l’admin : 20).
- Sous-titre suggéré pour la fiche : « Multichannel advertising for Facebook, Instagram, Google, TikTok and more ».
- Identifiant technique sans accent : `diffuseo-ads`.
- Avant la soumission : vérifier les marques « Diffuséo » / « Diffuseo » à l’INPI et à l’EUIPO (classes 35 et 42) et réserver un nom de domaine.

## Conditions avant soumission publique

- Fait en v51 : serveur HTTPS déployable, installation gérée par Shopify, données isolées par boutique. Reste à tester deux installations réelles et la désinstallation.
- Audience : déclarer dans le Partner Dashboard l’usage des scopes write_pixels et read_customer_events (statistiques anonymes, finalité analytics) et le mentionner dans la politique de confidentialité, avec la durée de conservation et l’attribution DB-IP. Le pixel n’envoie ni nom, ni e-mail, ni adresse IP.
- Traiter les demandes de confidentialité selon les données que la version publique conserve. La version locale ne stocke pas de données clients Shopify.
- Meta : obtenir la revue d’application Meta (accès avancé ads_management, pages_show_list, pages_read_engagement) et faire un test réel sur un compte publicitaire. Connecter et vérifier au moins un parcours publicitaire réel si cette fonction est annoncée. Tester la création en pause, l’activation et la remontée de mesures. Prévoir un compte de test accessible à la revue.
- Facturation : Billing API Shopify intégrée (Gratuit, Starter 19 $, Pro 49 $, Business 99 $, essai 7 jours, −17 % en annuel). Saisir les mêmes forfaits dans la fiche Partner Dashboard. Le budget publicitaire est payé directement aux régies.
- Fournir la politique de confidentialité applicable au produit déployé, une adresse de support, les captures finales, une vidéo de démonstration en anglais ou sous-titrée en anglais et les instructions de revue. Ne pas remettre les secrets de production.

Sources
- https://shopify.dev/docs/apps/build/marketing-analytics/build-web-pixels
- https://shopify.dev/docs/api/web-pixels-api
- https://shopify.dev/docs/apps/launch/shopify-app-store/app-store-requirements
- https://shopify.dev/docs/apps/build/compliance/privacy-law-compliance
- https://shopify.dev/docs/apps/launch/billing
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/ad-campaign/
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/audiences/reference/targeting-expansion/advantage-audience/
