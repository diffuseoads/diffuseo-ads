# Dossier de vérification OAuth Google - Diffuséo Ads

Projet Google Cloud: My First Project (focus-cache-456210-a6). Client OAuth: Diffuseo Ads Web.

## Informations à reprendre dans Google Auth Platform
- Nom: Diffuséo Ads
- Page d'accueil: https://app.diffuseoads.com/about
- Confidentialité: https://app.diffuseoads.com/privacy (section "Google Ads data" avec la mention Limited Use)
- Domaine autorisé: diffuseoads.com (à vérifier dans Google Search Console)
- E-mail développeur et assistance: diffuseoads@yahoo.com
- Retour OAuth: https://app.diffuseoads.com/connect/google/callback

## Permission demandée (Accès aux données)
https://www.googleapis.com/auth/adwords (sensible)

### Justification (à coller dans le formulaire, en anglais)
Diffuséo Ads is a Shopify app that lets a merchant create and manage ad campaigns on several ad platforms from one dashboard. The merchant connects their own Google Ads account. We use the adwords scope to: (1) list the Google Ads accounts the merchant can access, so they pick one; (2) create and edit Search campaigns, ad groups, ads and budgets, only after the merchant reviews and approves them in the app; (3) read aggregated performance (cost, impressions, clicks, conversions) to show results. No narrower scope allows campaign creation and reporting through the Google Ads API. We never sell Google user data, never use it for ads targeting, and never share it with third parties. Tokens are encrypted server-side and deleted on disconnect or uninstall. Our use follows the Google API Services User Data Policy, including Limited Use.

## Vidéo de démonstration (YouTube, non répertoriée)
Durée 2 à 4 minutes, en anglais ou avec sous-titres, avec l'ID client visible dans l'URL de l'écran de consentement. Séquence:
1. Ouvrir l'application dans Shopify Admin (boutique de test), page Canaux.
2. Cliquer sur Connecter Google. Montrer l'écran de consentement Google en entier (nom, ID client dans l'URL, permission demandée).
3. Accepter. Montrer le retour dans l'application et la liste des comptes Google Ads.
4. Choisir un compte, préparer une campagne, montrer l'écran d'approbation du marchand, puis les résultats agrégés.
5. Montrer la déconnexion du canal et la page de confidentialité.

## Checklist avant "Publier l'application"
- [ ] Domaine diffuseoads.com ajouté et vérifié dans Google Search Console (enregistrement DNS TXT chez le registraire).
- [ ] Page d'accueil et confidentialité publiques, sans connexion (vérifié: HTTP 200).
- [ ] Permission adwords ajoutée dans Accès aux données, avec la justification ci-dessus.
- [ ] Vidéo de démonstration publiée, lien ajouté au formulaire.
- [ ] Mode test -> En production, puis Envoyer pour vérification (Centre de validation).
- [ ] Niveau d'accès API: demande Explorateur déposée le 30/11/2026. Pour Basic: vérification de la marque, puis demande dans Google Ads API Overview.
- [ ] Un compte Google Ads de test pour les relecteurs (e-mail et accès indiqués dans le formulaire, sans mot de passe dans le chat).

## Délais
La vérification d'une permission sensible prend en général de quelques jours à plusieurs semaines. Google peut demander des précisions par e-mail à diffuseoads@yahoo.com.
