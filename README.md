# Diffuséo Ads

Application Shopify publique (multi-boutiques) qui prépare des campagnes publicitaires à partir des produits de la boutique, génère annonces et vidéos, suit l'audience et connecte les comptes publicitaires du marchand.

Production : https://app.diffuseoads.com (hébergée sur Render, déploiement automatique à chaque push sur `main`).

## Fonctions

- Création de campagnes : produit du catalogue Shopify, pays cibles, budget, aperçu des annonces, vidéo avec voix off.
- Comptes publicitaires : Meta (Facebook, Instagram) et Microsoft Ads en connexion directe en un clic ; Google Ads, TikTok Ads et Pinterest Ads dès que leurs identifiants développeur sont configurés (sinon export manuel). Chaque canal peut être connecté, déconnecté, retiré et ajouté de nouveau.
- Audience : provenance, pays, villes, pages, paniers abandonnés, achats, alertes de baisse (pixel Shopify avec consentement).
- Langues : français, anglais, italien, allemand, portugais, russe, chinois simplifié et traditionnel.
- Pages publiques : `/privacy`, `/support`, `/about`, `/pricing` (paramètre `?lang=fr|en|zh|zht`).

## Forfaits

Facturation par l'API Billing de Shopify, pour les forfaits payants. Une boutique peut activer trois jours d’accès gratuit une seule fois, sans créer d’abonnement. Après expiration, seul l’écran Forfait reste accessible sans abonnement actif.

| Forfait | Prix mensuel | Contenu |
| --- | --- | --- |
| Starter | 19 $ | Audience 30 jours, alertes de baisse, 2 régies |
| Pro | 49 $ | Audience 90 jours, 5 régies, vidéos avec voix off |
| Business | 99 $ | Tout Pro, export CSV, support prioritaire sous 24 h |

Paiement annuel : −17 %. Le budget publicitaire est payé directement à chaque régie.

## Démarrage local

```
pip install -r requirements.txt
python server.py
```

Puis http://127.0.0.1:8765/ (mode démonstration, boutique « local »). Tests : `python -m unittest discover -s tests`.

## Configuration

Copiez `.env.example` vers `.env` (local) ou saisissez les mêmes variables chez l'hébergeur. Les secrets ne sont jamais écrits dans le dépôt. URL de retour à enregistrer chez chaque régie : `APP_URL/meta/callback` et `APP_URL/connect/<google|tiktok|microsoft|pinterest>/callback`.

Contrôles : `python diagnostic_connexions.py` (connexions) et `python verifier_soumission.py` (préparation de la soumission Shopify).

## Documents

- `DEPLOIEMENT-SHOPIFY.md` : déploiement et configuration Shopify.
- `DOSSIER-SHOPIFY.md` et `REVUE-SHOPIFY.md` : dossier de soumission et points de revue.
- `fiche-app-store/` : visuels et textes de la fiche App Store.

## Assistant IA

Le module `ai.py` ajoute un assistant marketing : ciblage intelligent, rédaction des annonces par canal (avec limites de caractères), optimisation du budget d'après les résultats réels, analyse des résultats de la boutique, plan de campagne en un clic et assistant en langage naturel.

- Sans configuration, un moteur local à règles répond (aucun envoi de données à un tiers).
- Pour activer un modèle de langage, définir sur Render : `AI_API_KEY` (obligatoire), `AI_BASE_URL` (API compatible OpenAI, HTTPS, défaut `https://api.openai.com/v1`) et `AI_MODEL` (défaut `gpt-4o-mini`). Si l'appel échoue, le moteur local prend le relais.
- Quotas mensuels par boutique : Starter 30, Pro 300, Business 1 500 requêtes, et 12 requêtes par minute au maximum.
- L'IA propose, le marchand valide : aucune campagne n'est lancée, activée ni dépensée par ce module. Sur Meta, la campagne reste créée en pause.
- Routes : `GET /api/ai/status`, `GET /api/ai/insights`, `POST /api/ai/targeting|copy|budget|autopilot|chat` (authentifiées et réservées aux boutiques abonnées).

### Titres, description et vidéo virale depuis un lien produit

Le bouton « Titres, description et vidéo virale » de l’assistant IA lit la fiche à partir du lien du produit (ou du produit choisi), puis propose 5 titres, une description, un scénario de vidéo verticale (accroche, bénéfices, appel à l’action), une voix off et une légende avec hashtags. « Créer la vidéo virale » remplit la voix off et incruste les textes du scénario dans le clip généré dans le navigateur à partir des photos du produit. Route : POST /api/ai/viral (abonnés, comptée dans le quota IA). Sans clé AI_API_KEY, un moteur local à règles est utilisé. Les bénéfices viennent uniquement de la fiche produit.

### Forfaits spécialisés Shopify (activation contrôlée)

Les forfaits existants restent en USD, avec leurs droits et leurs remises inchangés. Deux forfaits indépendants, non cumulables avec un autre abonnement à l’app, peuvent être ouverts avec `ADS_SPECIALIST_PLANS=1` sur le service Diffuséo Ads uniquement :

| Forfait | Mensuel | Annuel (−17 %) | Accès |
| --- | ---: | ---: | --- |
| Diffuséo Analytics Pro | 14,99 € | 149,30 € | Audience 90 jours, paniers abandonnés, conversions, alertes et CSV ; sans création/publication d’annonces |
| Diffuséo Creative IA | 19,99 € | 199,10 € | Assistant local (150 requêtes/mois), textes, ciblage, recommandations de budget, vidéos avec voix off et export JSON ; sans publication ni tableau d’audience |

Le moteur Creative IA reste local (règles existantes) même si une clé IA est configurée pour les anciens forfaits. Aucun abonnement Stripe/SaaS autonome ni autre application n’est modifié. Les offres EUR s’adressent uniquement aux boutiques dont la devise de facturation Shopify est EUR : la devise est contrôlée par `shopBillingPreferences` avant toute demande de souscription. La confirmation Shopify est obligatoire. Le drapeau est désactivé par défaut ; le désactiver masque les nouvelles souscriptions mais ne retire pas les droits des abonnés déjà actifs. Avant ouverture commerciale : tester sur une boutique de développement EUR en mode `SHOPIFY_BILLING_TEST=1`, vérifier approbation/callback/webhook, accès et résiliation, puis valider la fiche tarifaire Shopify et la procédure de revue en cours. Aucun prélèvement réel pendant ces tests.

#### Pilote Shopify sans prélèvement

Laisser `ADS_SPECIALIST_PLANS=0` et renseigner `ADS_SPECIALIST_TEST_SHOP` avec le domaine `myshopify.com` exact de la boutique de développement autorisée. Les nouveaux forfaits ne sont alors présentés qu’à cette boutique authentifiée, pas au catalogue public ni aux autres boutiques. Le serveur vérifie `partnerDevelopment` avant toute création de souscription du pilote et impose `test: true`, y compris si le marchand revient à Starter, Pro ou Business. Le contrôle EUR reste requis pour les deux offres spécialisées. Ne pas ouvrir le pilote sur une boutique de production. Une fois les deux validations test réussies et l’ancien forfait restauré, confirmer la conformité de la fiche tarifaire avant d’ouvrir `ADS_SPECIALIST_PLANS=1`.
